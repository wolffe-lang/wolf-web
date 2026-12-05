#!/usr/bin/env bash
# ------------------------------------------------------------------
# Deploy lupp.us.
#
# Builds the site into dist/, copies it to a timestamped release
# directory, flips the `current` symlink, restores SELinux labels and
# reloads nginx. Same shape as the other projects on this box.
#
# Run from the repo root:  ./scripts/deploy.sh
# ------------------------------------------------------------------
set -euo pipefail

DOMAIN=lupp.us
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# DEPLOY_WEBROOT and DEPLOY_DRY_RUN=1 exist for a rehearsal on a CI runner:
# the release is staged under another webroot and nothing is flipped, pruned
# or probed. The host never sets either.
WEBROOT=${DEPLOY_WEBROOT:-/var/www/$DOMAIN}
STAMP=$(date +%Y-%m-%d-%H%M%S)

cd "$ROOT"

# The build CI checked, when the deploy job sends it (wolf-web#84). The key's
# forced command sees the client's command line only as SSH_ORIGINAL_COMMAND,
# `deploy sha256=<digest> commit=<sha>`, and the tarball arrives on stdin,
# both carried through ci-deploy.sh's exec. The site then serves exactly what
# CI checked, not a build of this machine's own. Without a digest (a deploy by
# hand) the site is built here, as before.
ARTIFACT_SHA=$(sed -n 's/.*sha256=\([0-9a-f]\{64\}\).*/\1/p' <<<"${SSH_ORIGINAL_COMMAND:-}")
ARTIFACT_COMMIT=$(sed -n 's/.*commit=\([0-9a-f]\{40\}\).*/\1/p' <<<"${SSH_ORIGINAL_COMMAND:-}")
if [[ -n "$ARTIFACT_SHA" ]]; then
  incoming=$(mktemp -d)
  trap 'rm -rf "$incoming"' EXIT
  cat > "$incoming/site.tar.gz"
  if command -v sha256sum >/dev/null; then
    have=$(sha256sum "$incoming/site.tar.gz" | cut -c1-64)
  else
    have=$(shasum -a 256 "$incoming/site.tar.gz" | cut -c1-64)
  fi
  if [[ "$have" != "$ARTIFACT_SHA" ]]; then
    echo "the build arrived with sha256 $have, not $ARTIFACT_SHA; refusing to deploy it" >&2
    exit 1
  fi
  if [[ -n "$ARTIFACT_COMMIT" && "$(git rev-parse HEAD)" != "$ARTIFACT_COMMIT" ]]; then
    echo "the build is of $ARTIFACT_COMMIT and trunk here is $(git rev-parse HEAD); refusing," >&2
    echo "the next deploy carries trunk's own build" >&2
    exit 1
  fi
  rm -rf dist
  mkdir dist
  tar -xzf "$incoming/site.tar.gz" -C dist
  echo "▶ Using the build CI checked (sha256 ${ARTIFACT_SHA:0:12}, commit ${ARTIFACT_COMMIT:0:7}); not building here"
elif [[ "${SKIP_BUILD:-0}" != "1" ]]; then
  echo "▶ Build"
  ./scripts/build.sh
else
  echo "▶ Skipping build (SKIP_BUILD=1); using dist/ as it stands"
fi

test -f dist/index.html || { echo "dist/index.html missing — build failed?" >&2; exit 1; }

# build.sh degrades rather than dies when the wasm toolchain is absent,
# which is right for a developer's laptop and wrong for a deploy: the
# playground is the reason most visitors are here, and a version.json
# health check cannot see that it is missing. 200 KiB is well under any
# real build and well over a stub.
wasm=dist/play/lupin.wasm
if [[ ! -f "$wasm" ]] || [[ $(wc -c < "$wasm") -lt 200000 ]]; then
  echo "$wasm missing or implausibly small — refusing to deploy a dead playground." >&2
  echo "Set DEPLOY_WITHOUT_WASM=1 to ship the site anyway." >&2
  test "${DEPLOY_WITHOUT_WASM:-0}" = "1" || exit 1
  echo "note: shipping without a working playground, as asked" >&2
fi

# The webroot belongs to this user and carries httpd_sys_content_t, which
# new files inherit, and nginx resolves `current` per request. So a
# content deploy needs no root at all: no chown, no restorecon, no
# reload. Only an nginx CONFIG change needs sudo, and that is not this
# script's job.
test -w "$WEBROOT/releases" || {
  echo "$WEBROOT/releases is not writable by $(id -un)." >&2
  echo "One-time fix:  sudo chown -R $(id -un) $WEBROOT" >&2
  exit 1
}

echo "▶ Stage release $STAMP"
mkdir -p "$WEBROOT/releases/$STAMP"
rsync -a --delete dist/ "$WEBROOT/releases/$STAMP/"

if [[ "${DEPLOY_DRY_RUN:-0}" == "1" ]]; then
  echo "▶ Dry run: staged at $WEBROOT/releases/$STAMP; nothing flipped, pruned or probed"
  exit 0
fi

echo "▶ Flip 'current'"
ln -nfs "$WEBROOT/releases/$STAMP" "$WEBROOT/current"

# Keep the last five releases; older ones are just disk.
echo "▶ Prune old releases (keeping 5)"
(cd "$WEBROOT/releases" && ls -1dt */ | tail -n +6 | xargs -r rm -rf)

echo "▶ Verify what is being served"

# Probe by name against this box, following the port-80 redirect, so the
# certificate is validated too. Port 80 answers 301 once TLS is on — the
# old probe read that as a dead site and rolled back good releases.
code=$(curl -sS -o /dev/null -w '%{http_code}' -L \
  --resolve "$DOMAIN:80:127.0.0.1" --resolve "$DOMAIN:443:127.0.0.1" \
  "http://$DOMAIN/" || echo 000)

# A fresh box has no certificate yet, so the redirect target does not
# answer. Plain HTTP serving the site directly is a legitimate state
# there, and only there.
if [[ "$code" != "200" ]]; then
  code=$(curl -sS -o /dev/null -w '%{http_code}' -H "Host: $DOMAIN" http://127.0.0.1/ || echo 000)
fi

# And it must be THIS release: a symlink that did not take, or an nginx
# still holding an old root, answers 200 all day with last week's site.
live=$(curl -sS -L --resolve "$DOMAIN:80:127.0.0.1" --resolve "$DOMAIN:443:127.0.0.1" \
  "http://$DOMAIN/version.json" 2>/dev/null \
  || curl -sS -H "Host: $DOMAIN" http://127.0.0.1/version.json 2>/dev/null || true)

# The book's PDF, when this dist ships one, must come back as a PDF: a
# 404 (path drift between dist and the webroot) or an error page dressed
# in a 200 would turn the reading page's download link into an ambush.
pdf_state=ok
if [[ -f dist/book/wolf-book.pdf ]]; then
  pdf_state=$(curl -sS -o /dev/null -w '%{http_code} %{content_type}' -L \
    --resolve "$DOMAIN:80:127.0.0.1" --resolve "$DOMAIN:443:127.0.0.1" \
    "http://$DOMAIN/book/wolf-book.pdf" 2>/dev/null \
    || curl -sS -o /dev/null -w '%{http_code} %{content_type}' \
      -H "Host: $DOMAIN" http://127.0.0.1/book/wolf-book.pdf 2>/dev/null \
    || echo 000)
  [[ "$pdf_state" == "200 application/pdf" ]] && pdf_state=ok
fi

if [[ "$code" != "200" || "$live" != "$(cat dist/version.json)" || "$pdf_state" != "ok" ]]; then
  if [[ "$code" != "200" ]]; then
    echo "the site answers $code, not 200 — rolling 'current' back" >&2
  elif [[ "$live" != "$(cat dist/version.json)" ]]; then
    echo "the site answers 200 but not with $STAMP's version.json — rolling back" >&2
  else
    echo "the book PDF answers '$pdf_state', not 200 application/pdf — rolling back" >&2
  fi
  prev=$(cd "$WEBROOT/releases" && ls -1dt */ | sed -n 2p | tr -d /)
  test -n "$prev" && ln -nfs "$WEBROOT/releases/$prev" "$WEBROOT/current"
  exit 1
fi

echo "✓ Deployed $STAMP to https://$DOMAIN"
