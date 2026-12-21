#!/usr/bin/env bash
# Maintain a single issue with the current batch from a complete nightly read.
set -euo pipefail
case ${REVIEW_STATE:-} in
  '')
    echo 'registry-readme-review: incomplete read; leaving the issue unchanged'
    exit 0 ;;
  pending)
    if [[ -z ${REVIEW_BODY:-} ]]; then
      echo 'registry-readme-review: pending digest has no listing' >&2
      exit 1
    fi ;;
  clear) ;;
  *) echo 'registry-readme-review: unknown review state' >&2; exit 1 ;;
esac
: "${REPO:?REPO is unset}" "${RUN_URL:?RUN_URL is unset}"
label=readme-review
title='Project README reviews pending'

# One dedicated label and an exact title, without the search index's delay.
# Include the closed issue so a later batch can reuse it.
existing=$(gh issue list --repo "$REPO" --state all --label "$label" --limit 100 \
  --json number,title,state --jq 'map(select(.title == "Project README reviews pending")) | .[] | "\(.number) \(.state)"')
number= state=
if [[ -n $existing ]]; then
  if [[ ! $existing =~ ^([0-9]+)[[:blank:]](OPEN|CLOSED)$ ]]; then
    echo 'registry-readme-review: expected at most one review issue' >&2
    exit 1
  fi
  number=${BASH_REMATCH[1]} state=${BASH_REMATCH[2]}
fi

if [[ $REVIEW_STATE == clear ]]; then
  if [[ $state == OPEN ]]; then
    gh issue edit "$number" --repo "$REPO" --body "No README reviews are pending in this scheduled check: $RUN_URL"
    gh issue close "$number" --repo "$REPO"
    echo "registry-readme-review: closed #$number; no pending reviews"
  else
    echo 'registry-readme-review: no pending reviews'
  fi
  exit 0
fi

body=$(printf '%s\n\n%s\n\n%s\n\n%s' \
  "The [scheduled registry check]($RUN_URL) found README changes that have not been reviewed for the site." \
  "$REVIEW_BODY" \
  'Read each change and update the project entry if its claims moved. Record the README commit in a reviewed change even if the site wording still holds.' \
  'The next complete nightly check replaces this list. Pending reviews alone do not block a merge.')
if [[ -n $number ]]; then
  gh issue edit "$number" --repo "$REPO" --body "$body"
  if [[ $state == CLOSED ]]; then
    gh issue reopen "$number" --repo "$REPO"
    echo "registry-readme-review: reopened #$number"
  else
    echo "registry-readme-review: updated #$number"
  fi
else
  gh label create "$label" --repo "$REPO" --color D4C5F9 --force --description 'Project README changes awaiting review'
  gh issue create --repo "$REPO" --title "$title" --label "$label" --body "$body"
  echo 'registry-readme-review: opened the review issue'
fi
