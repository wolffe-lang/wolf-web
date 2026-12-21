# wolf-web

The site at [lupp.us](https://lupp.us): the book, a live interpreter,
the docs and the standard-library reference.

Everything the site serves is generated from pinned submodules, so a
page cannot claim a version of wolf that does not exist. The
interpreter in the playground is `lupin`, the reference interpreter,
compiled to WebAssembly and run in the visitor's browser.

## Layout

    site/          the static source: pages, styles, the playground shell
    data/          projects.json, the registry the project pages render from, and
                   pax/, a pinned copy of paxage's trust anchor that /pax/ prints
    crates/        lupin-wasm, the playground's bridge to the interpreter
    scripts/       build and deploy
    nginx/         the two configs, bootstrap and final
    upstream/      pinned submodules (book, interpreter, compiler, standard library)
    dist/          build output, not tracked

The package site (pkg.lupp.us) is its own build, in paxage, and shares two files
with this one byte for byte: the block of CSS in `site/shared.css` (tokens, type,
the masthead, focus, code, tables) and the masthead partial `site/_masthead.html`.
This repository owns both; the package site vendors them. `scripts/shared-lock.txt`
records their sha256s, and the build's shared-lock row is red when either file
changes without its line moving in the same change. Moving the line is the
reminder: the package site re-vendors the new bytes in a change of its own.

## Build and deploy

    git submodule update --init --recursive
    ./scripts/build.sh          # writes dist/

Unlabelled pull requests run one cheap job; `ci` or `full-matrix` runs the
full build-and-test checks. The nightly runs those checks without deploying.
Every push to `trunk` still deploys automatically through the existing nginx
host. Do not deploy a lane by hand.
`scripts/ci-deploy.sh` and `scripts/deploy.sh` implement that deployment. The
host publishes the build job's own checked `dist/`, sent as a tarball and held
to its digest and commit, and builds nothing itself; `scripts/check-deployed.py`
holds a rehearsed deploy, and then the live site, to that tarball file for file.

The book ships twice from the one pinned checkout: the web edition
under `dist/book/`, and the typst-set `dist/book/wolf-book.pdf` that
the reading page offers for download with its measured size. The PDF
needs `typst` on the machine (on `PATH`, at `$TYPST`, or in
`~/.cargo/bin`); CI installs a pinned release binary. Without it the
build stops (`ALLOW_NO_PDF=1` lets it continue), and the reading page
then omits the download link.

Missing book, PDF, wasm or sample output fails the build unless the
corresponding explicit `ALLOW_NO_*` waiver is set. A waived build records
its missing outputs in `version.json`; it is not a complete release.

## Standard-library reference

`upstream/wolf-std` is pinned alongside the compiler, at the commit the
advertised release ships: the one the compiler's
`crates/wolf_driver/STD-PIN` names. Generation refuses any other std, so the
reference describes the library a reader installs. The std's own `upstream`
gitlink, the compiler it was last tested against, is not consulted: a release
can ship a std tested against an earlier one. Move these pins together at a
site version bump, or on request, never by following a moving branch during
the build.

`scripts/std-reference.py` reads every public declaration and its doc
comments, including member files, inherent methods and nested modules.
It writes `dist/std/reference.json` with signatures, tiers, source paths
and line numbers. It does not compile the library: each page names the
release that ships it, and each module documents its execution posture. The pinned `wolf doc --json` omits inherent methods and unimported
nested modules, and does not provide source positions (wolf-lang#968 tracks
the installed-toolchain std documentation door).

`scripts/render-std.py` consumes that JSON to build `/std/`,
`/std/<module>/`, `/std/index.txt` and `/std/<module>.txt`. Nested module
names use dots, such as `/std/net.unix/` and `/std/x.tls.client.txt`.
Namespace pages link their children. The text edition has a module header
and a qualified name, source signature and first doc sentence per item.
Generated output is never committed.

The contents script and stylesheet are same-origin external files with
content-hashed query strings. On a narrow screen the contents panel closes
with Escape and restores focus; without JavaScript it remains an inline
list. No frontend dependency or CSP relaxation is required.

Reference checks can run without building the book or wasm:

    python3 -m unittest discover -s tests -p '*_test.py' -v
    mkdir -p dist && cp -R site/. dist/
    python3 scripts/std-reference.py
    python3 scripts/render-std.py dist/std/reference.json dist/std
    python3 scripts/check-std.py
    python3 scripts/std-reference.py --check
    python3 scripts/render-std.py dist/std/reference.json dist/std --check
    CHROMIUM=chromium node scripts/check-std-browser.mjs

The browser gate uses an installed Chromium executable, a temporary profile,
and the exact response headers read from `nginx/lupp.us.conf`; it does not
start or alter nginx. It clicks through module pages on phone and desktop
widths and checks the no-script HTTP edition. The complete build also runs
`scripts/check-links.py dist` over the book and site together.

## The playground

`scripts/build-wasm.sh` compiles the pinned interpreter for
`wasm32-unknown-unknown` and publishes one file, `dist/play/lupin.wasm`.
The module imports nothing; the script checks that and refuses to
publish one that does. `site/play/lupin.js` is hand-written glue over a
byte-buffer ABI documented in `crates/lupin-wasm/src/lib.rs`. There is
no wasm-bindgen and no npm, so the toolchain is cargo alone and the
nginx CSP needs only `'self' 'wasm-unsafe-eval'`.

The build needs the wasm target. On a rustup machine the script adds
it. On a distro rust without rustup, install the distribution's wasm
std, or point `WOLF_WASM_SYSROOT` at a sysroot that has one.

### The portability patch

The site once carried `crates/lupin-wasm/wasm-portability.patch`. The
pinned interpreter ran the parser and the evaluator on threads it sized
itself and read a monotonic clock at startup, none of which exists on
`wasm32-unknown-unknown`, and the patch gated all three on the target.
Upstream took the gates in wolf-interp c1ec02e and the patch was
deleted; the interpreter has owned its wasm behaviour since. At the
current pin that covers the interpreter's larger surface too: the net
tier and the process functions decline on wasm the same way tasks,
procs and the time functions do, so the build applies nothing and the
module still imports nothing. `build-wasm.sh` keeps the
staging-and-patch machinery. If a future pin regresses, a patch dropped
into `crates/lupin-wasm/` is picked up again, and one that does not
apply fails the build.

## The samples

`scripts/collect-samples.py` copies conformance-corpus programs into
`dist/play/samples/` verbatim, header comment included. The running
order is a list in that script; the bytes are the corpus's. Programs
whose tiers the browser build declines are left out, and the reasons
are in the script's docstring.

## Updating what the site serves

Move a submodule to an explicit revision and review the staged pin:

    bash scripts/pin.sh wolf-book <sha>
    bash scripts/pin.sh wolf-lang <sha>
    bash scripts/pin.sh wolf-std <sha>
    bash scripts/pin.sh wolf-interp <sha>
    ./scripts/build.sh

Commit the reviewed pins and prose updates in a pull request. The compiler
and library pins must agree before building. CI deploys after merge.

The project pages (`/projects/`, a page per project, and
`/projects/index.json`) are rendered from `data/projects.json`, which is
written for the site and re-read against each project's releases, its tap
formula, its AUR package and its README before a change to it. A public
repository with a README is an entry under `entries`, with a page; one without
is under `listed`, by name and group only, until it has one. An entry marked
`model_written` says in its lede that a language model wrote it, under human
review, and names no model. Each entry records `readme`, the commit of its
project's README.md it was last re-read against, and
`python3 scripts/check-registry-copy.py` fetches each README at that commit and
fails on any run of six words an entry's prose shares with it: the pages are
written for this site, not copied. Hold it to its
schema with `python3 scripts/check-registry.py --offline`; the build renders
it, and `python3 scripts/render-projects.py data/projects.json dist --check`
holds the build to a fresh render.

### At each compiler release

1. Read the release's `crates/wolf_driver/PAIRING` and `STD-PIN`, and move
   only what they name: the compiler, the standard library when its STD-PIN
   moves, the interpreter when a new lupin release pairs with it.
2. Build at the bare pins. The version, count and lag audits go red on the
   compiler's clock and nothing else; re-read each sentence they name,
   rewrite what moved, and re-stamp it.
3. Measure what the tab and a terminal answer: the census and the second walk
   over the corpus's running programs, and each program the release added,
   with the interpreter's and the compiler's release archives.
4. Move the compiler's registry entry (its version and release page), and run
   `python3 scripts/check-registry.py --live`.
5. Windows. Hold /install/wolf/'s Windows section to the release's own
   account of that host. The Windows workflow's step "v0.2.45's file calls
   refuse this host by name" asks `fs_dir_stream_open`,
   `fs_dir_cursor_open`, `fs_open_regular`, `fs_rename_noreplace`,
   `fs_set_times_fd` and `fs_lstat_component` for the `unsupported` row. If
   a release serves one of them on Windows, or declines new calls there,
   change that step, the page's table row and its sentence together, and
   re-record the Windows workflow's digest in `ci/local-gate-baseline.json`.
   Every Windows sentence on the page is asserted by a step of that workflow.
6. Write the CHANGELOG entry.

## The nightly

The scheduled run (`ci.yml`, daily) builds and checks the site as a push
does, without deploying, and reads the world the registry describes:
`python3 scripts/check-registry.py --live` holds each entry against the
published releases, the tap's formulae, the AUR, the package repository's
signed targets list and the newest commit to touch its README. Fact drift,
including a missing public entry or an entry that is not public, exits 1. An
incomplete read exits 3 if there is no hard drift. A changed README, by
itself, shows as `PENDING` with both commits and a comparison link and exits
0. The site's own README is left out of this check, because it changes in the
same reviewed pull requests as its entry.

On a schedule, a complete check opens or updates one `readme-review` issue,
“Project README reviews pending”, with the current list of changes. A
complete check with no pending rows closes it, and a later batch reopens the
same issue. An incomplete check leaves the previous list alone, and manual
runs never write the issue. A pending review
clears when a reviewed registry change records the current README commit.
Read the changes and revise any affected claims before advancing `readme`
and `reread`; passing the independent-wording check does not review a claim.

A failed scheduled check opens one separate issue, “nightly red: CI on
trunk”, labelled `nightly-red`, or comments on the one already open
(`ci/nightly-red.sh`). Close it by hand once a nightly is green again.

## First-time nginx setup

See `nginx/lupp.us.bootstrap.conf` for the command sequence. In short:
install the bootstrap config, run certbot, install the real config.
