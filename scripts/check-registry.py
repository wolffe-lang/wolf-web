#!/usr/bin/env python3
"""registry-schema: hold data/projects.json to its schema and the site's rules, offline.

    python3 scripts/check-registry.py --offline [--index DIST/projects/index.json]

The registry is the one reviewed file the project pages, /projects/ and
/projects/index.json are rendered from. Offline, with nothing fetched, this
holds:

- the schema (data/projects.schema.json): every field present and typed, the
  state words from the site's closed vocabulary, nothing unknown;
- the rules a schema cannot say: repositories and names unique, across the
  entries and the listed repositories; every See also names another entry
  with a page; a Released or Preview status carries its version and release
  page and an Unreleased one carries neither; install lines only for a
  channel that installs today; one row per channel; an entry marked
  model_written, and only such an entry, says in its lede that it was
  written by a language model trained to write wolf, under human review;
- the prose rule the site holds everywhere: a lede, an about paragraph or a
  note (a listed repository's included) carries no version and no count
  (numerals and number words from five up); versions live in the status
  alone, and counts on the project's own pages, linked;
- the compiler's and the interpreter's entries carry the versions the site's
  pins carry, when the pinned checkouts are present;
- the public-text rules over every line of the file, the literal half from
  PUBLIC_TEXT_DENY as the site's row reads it.

With --index, the served /projects/index.json is validated against the same
schema too.

    python3 scripts/check-registry.py --live

is the nightly's half, the one that needs the network. It reads GitHub's API
(with the run's token when GITHUB_TOKEN is set, for the rate limit; read
only), the AUR's RPC and pkg.lupp.us's signed metadata, and holds:

- every public repository of the organization has an entry, with a page or
  listed, and the registry names no repository that is not public (counted,
  never named);
- a Released or Preview entry's tag is published, not as a draft, with the
  prerelease flag its state says; an Available release archive's release
  carries assets; an Unreleased entry has no published release but link
  bundles;
- the tap's Formula/ is exactly the entries Available on Homebrew;
- each AUR package an Available AUR channel names answers the AUR's RPC and
  points at its project, and each name an AUR row calls a different program
  is there and is another project's;
- each entry whose PAX state is Package is in the signed targets list
  (timestamp, then snapshot, then targets: a listing, not a trust decision);
- each entry's `readme` commit is compared with the newest to touch its
  README.md. A move is pending review, not a failed fact check. It stays
  pending until a reviewed registry change records that commit.

A read that does not come back after three tries is NOT MEASURED, and a run
with anything not measured is never green. With `--github-output FILE`, a
complete observation appends the batched README comparison links as job
outputs. An incomplete read must not replace or clear the previous digest.

Prints `FAIL registry-schema <where>: <why>` (offline) or `FAIL`,
`NOT MEASURED`, and `PENDING` records (live), and a summary line. Exit
status, offline: 1 on any finding, 0 otherwise; live: 1 on hard drift,
else 3 if anything was not measured, else 0 even with pending reviews.
"""
import importlib.util
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / 'data/projects.json'
SCHEMA = ROOT / 'data/projects.schema.json'

_spec = importlib.util.spec_from_file_location('public_text', ROOT / 'scripts/check-public-text.py')
public_text = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(public_text)

TYPES = {'object': dict, 'array': list, 'string': str, 'boolean': bool}
MODEL_WRITTEN = 'written by a language model trained to write wolf, under human review'
VERSION = re.compile(r'(?<![\w.])v?\d+\.\d+(?:\.\d+)?(?![\w.])')
NUMBER_WORDS = re.compile(r'\b(five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|'
                          r'seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|'
                          r'hundred|thousand|million|dozen)\b', re.I)
NUMERAL = re.compile(r'\d')


def validate(value, schema, where):
    """(where, why) for every way VALUE breaks SCHEMA (the subset the registry's schema uses)."""
    out = []
    kind = schema.get('type')
    if kind and not isinstance(value, TYPES[kind]):
        return [(where, 'is not %s %s' % ('an' if kind[0] in 'aeio' else 'a', kind))]
    if 'enum' in schema and value not in schema['enum']:
        out.append((where, '%r is not one of %s' % (
            value, ', '.join(x if isinstance(x, str) else json.dumps(x) for x in schema['enum']))))
    if isinstance(value, str):
        if 'pattern' in schema and not re.search(schema['pattern'], value):
            out.append((where, 'does not match %s' % schema['pattern']))
        if len(value) < schema.get('minLength', 0):
            out.append((where, 'is shorter than %d characters' % schema['minLength']))
    if isinstance(value, list):
        if len(value) < schema.get('minItems', 0):
            out.append((where, 'has fewer than %d items' % schema['minItems']))
        if 'maxItems' in schema and len(value) > schema['maxItems']:
            out.append((where, 'has more than %d items' % schema['maxItems']))
        for i, item in enumerate(value):
            out += validate(item, schema.get('items', {}), '%s[%d]' % (where, i))
    if isinstance(value, dict):
        props = schema.get('properties', {})
        for key in schema.get('required', []):
            if key not in value:
                out.append((where, 'lacks %s' % key))
        for key, item in value.items():
            if key in props:
                out += validate(item, props[key], '%s.%s' % (where, key))
            elif schema.get('additionalProperties') is False:
                out.append((where, 'has an unknown field %s' % key))
    return out


def prose(text):
    """The words a reader reads: code spans and link targets removed."""
    text = re.sub(r'`[^`]*`', '', text)
    return re.sub(r'\]\([^)]*\)', ']', text)


def pinned_versions():
    """{repo: version} for the compiler and the interpreter, from the pinned checkouts, when present."""
    out = {}
    changelog = ROOT / 'upstream/wolf-lang/CHANGELOG.md'
    cargo = ROOT / 'upstream/wolf-interp/Cargo.toml'
    if changelog.is_file():
        m = re.search(r'^## ([0-9][0-9.]*) ', changelog.read_text(), re.M)
        if m:
            out['wolf-lang'] = m.group(1)
    if cargo.is_file():
        m = re.search(r'^version\s*=\s*"([^"]+)"', cargo.read_text(), re.M)
        if m:
            out['wolf-interp'] = m.group(1)
    return out


def prose_findings(at, field, text):
    words = prose(text)
    out = []
    if VERSION.search(words):
        out.append((at, '%s writes a version; versions live in the status' % field))
    if NUMERAL.search(words) or NUMBER_WORDS.search(words):
        out.append((at, '%s writes a count; counts belong to the project\'s own pages, linked' % field))
    return out


def rules(entries, listed=()):
    out = []
    repos = [e.get('repo') for e in entries] + [x.get('repo') for x in listed]
    names = [e.get('name') for e in entries] + [x.get('name') for x in listed]
    for label, seen in (('repository', repos), ('name', names)):
        for item in sorted({x for x in seen if seen.count(x) > 1}):
            out.append(('entries', 'the %s %s has more than one entry' % (label, item)))
    known = {e.get('repo') for e in entries}
    unpaged = {x.get('repo') for x in listed}
    for i, x in enumerate(listed):
        out += prose_findings('listed[%d] (%s)' % (i, x.get('repo')), 'note', x.get('note', ''))
    for i, e in enumerate(entries):
        at = 'entries[%d] (%s)' % (i, e.get('repo'))
        for target in e.get('see_also', []):
            if target == e.get('repo'):
                out.append((at, 'See also names the entry itself'))
            elif target in unpaged:
                out.append((at, 'See also names %s, which is listed without a page' % target))
            elif target not in known:
                out.append((at, 'See also names %s, which has no entry' % target))
        says = MODEL_WRITTEN in e.get('lede', '')
        if e.get('model_written') is True and not says:
            out.append((at, 'a model-written entry\'s lede says it was ' + MODEL_WRITTEN))
        elif says and e.get('model_written') is not True:
            out.append((at, 'the lede says a language model wrote it; the entry is not marked model_written'))
        status = e.get('status', {})
        state = status.get('state')
        if state in ('Released', 'Preview') and not ('version' in status and 'url' in status):
            out.append((at, 'a %s status needs its version and release page' % state))
        if state == 'Unreleased' and ('version' in status or 'url' in status):
            out.append((at, 'an Unreleased status names no version and no release page'))
        if 'version' in status and 'url' in status and not status['url'].endswith('/v' + status['version']):
            out.append((at, 'the status version and its release page disagree'))
        wheres = [c.get('where') for c in e.get('channels', [])]
        for w in sorted({x for x in wheres if wheres.count(x) > 1}):
            out.append((at, 'the channel %s has more than one row' % w))
        for c in e.get('channels', []):
            if 'lines' in c and c.get('state') != 'Available':
                out.append((at, 'the %s channel is %s; install lines are only for a channel that installs today'
                            % (c.get('where'), c.get('state'))))
        texts = [('lede', e.get('lede', ''))] + [('about[%d]' % j, p) for j, p in enumerate(e.get('about', []))]
        texts += [('status.note', status.get('note', '')), ('pax.note', e.get('pax', {}).get('note', ''))]
        texts += [('channels[%d].how' % j, c.get('how', '')) for j, c in enumerate(e.get('channels', []))]
        for field, text in texts:
            out += prose_findings(at, field, text)
    pins = pinned_versions()
    for e in entries:
        repo = e.get('repo')
        if repo in pins and e.get('status', {}).get('version') != pins[repo]:
            out.append(('entries (%s)' % repo, 'the status says %s; the site pins %s'
                        % (e.get('status', {}).get('version'), pins[repo])))
    return out, sorted(pins)


def public_text_findings(path):
    found = []
    for line, kind in public_text.scan(path, public_text.GENERAL):
        found.append(('%s:%d' % (path.relative_to(ROOT), line), 'rule=%s' % kind))
    deny = os.environ.get('PUBLIC_TEXT_DENY')
    if deny is None:
        print('SKIP registry-public-text-deny reason=no-list')
    else:
        for line, kind in public_text.scan(path, public_text.deny_rules(deny)):
            found.append(('%s:%d' % (path.relative_to(ROOT), line), 'rule=%s' % kind))
    return found


def check(index=None, out=print):
    for path in (SCHEMA, REGISTRY):
        try:
            json.loads(path.read_text())
        except (OSError, ValueError) as err:
            out('FAIL registry-schema %s: cannot be read as JSON: %s' % (path.relative_to(ROOT), err))
            return 1
    schema = json.loads(SCHEMA.read_text())
    data = json.loads(REGISTRY.read_text())
    findings = validate(data, schema, 'registry')
    entries = data.get('entries', []) if isinstance(data, dict) else []
    listed = data.get('listed', []) if isinstance(data, dict) else []
    more, pinned = rules(entries if isinstance(entries, list) else [], listed if isinstance(listed, list) else [])
    findings += more + public_text_findings(REGISTRY)
    if index is not None:
        try:
            served = json.loads(Path(index).read_text())
        except (OSError, ValueError) as err:
            findings.append((str(index), 'cannot be read as JSON: %s' % err))
        else:
            findings += [('index.json ' + w, why) for w, why in validate(served, schema, 'served')]
    for where, why in findings:
        out('FAIL registry-schema %s: %s' % (where, why))
    out('registry-schema: %d entries and %d listed, %d finding(s)%s%s' % (
        len(entries), len(listed), len(findings),
        '; versions held to the pins for %s' % ', '.join(pinned) if pinned else '; no pinned checkout here',
        '; served index validated' if index is not None else ''))
    return 1 if findings else 0


ORG = 'wolffe-lang'
GITHUB = os.environ.get('REGISTRY_LIVE_GITHUB', 'https://api.github.com')
AUR = os.environ.get('REGISTRY_LIVE_AUR', 'https://aur.archlinux.org')
PKG = os.environ.get('REGISTRY_LIVE_PKG', 'https://pkg.lupp.us')
AUR_LINE = re.compile(r'aur\.archlinux\.org/(?:packages/)?([a-z0-9][a-z0-9@._+-]*?)(?:\.git)?/?$')
DIFFERENT = re.compile(r"The AUR's `([^`]+)` is a different program")
# The repository this registry lives in: its README changes in the same reviewed pull requests as the entry beside it,
# and a commit cannot name itself, so the nightly does not chase that one README (the copy check still reads it).
SELF = 'wolf-web'


class NotMeasured(Exception):
    """A read that never came back: the URL and why."""


def http_fetch(url, tries=3):
    """The JSON at URL; None for a 404, which is an answer; NotMeasured when no answer came back."""
    import time
    import urllib.error
    import urllib.request
    headers = {'User-Agent': 'wolf-web-registry-check', 'Accept': 'application/json'}
    if url.startswith(GITHUB) and os.environ.get('GITHUB_TOKEN'):
        headers['Authorization'] = 'Bearer ' + os.environ['GITHUB_TOKEN']
    why = 'no answer'
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=30) as response:
                return json.loads(response.read().decode('utf-8'))
        except urllib.error.HTTPError as err:
            if err.code == 404:
                return None
            why = 'HTTP %d' % err.code
        except (OSError, ValueError) as err:
            why = str(getattr(err, 'reason', err)) or type(err).__name__
        if attempt + 1 < tries:
            time.sleep(2 * (attempt + 1))
    raise NotMeasured(url, why)


SHA = re.compile(r'[0-9a-f]{40}')
REPO_NAME = re.compile(r'[a-z0-9][a-z0-9-]*')


def compare_url(repo, old, new):
    return 'https://github.com/%s/%s/compare/%s...%s' % (ORG, repo, old, new)


def github_review_output(path, pending):
    """Append a complete review batch to the Actions step outputs; None is not a clear batch."""
    if pending is None:
        return
    with path.open('a', encoding='utf-8') as f:
        if not pending:
            print('review_state=clear', file=f)
            return
        print('review_body<<README_REVIEW', file=f)
        for repo, old, new in pending:
            print('- `%s`: [review %s to %s](%s)' % (repo, old, new, compare_url(repo, old, new)), file=f)
        print('README_REVIEW\nreview_state=pending', file=f)


def live(registry, fetch, out=print, review=None):
    """Check FETCH (url -> JSON, None for 404, NotMeasured for no answer), reporting a complete batch to REVIEW."""
    entries, listed = registry.get('entries', []), registry.get('listed', [])
    red, gaps, notes, pending = [], [], [], []
    review_valid = True

    def ask(url):
        try:
            return fetch(url), True
        except NotMeasured as err:
            gaps.append(err.args)
            return None, False

    # coverage: every public repository has an entry, and every entry is a public repository
    public, page, whole = set(), 1, True
    while True:
        got, ok = ask('%s/orgs/%s/repos?type=public&per_page=100&page=%d' % (GITHUB, ORG, page))
        if not ok:
            whole = False
            break
        if not got:
            break
        public |= {r['name'] for r in got if not r.get('private') and r.get('visibility', 'public') == 'public'}
        page += 1
    named = {e['repo'] for e in entries} | {x['repo'] for x in listed}
    if whole:
        for repo in sorted(public - named):
            red.append(('coverage', 'the public repository %s has no entry' % repo))
        stray = len(named - public)
        if stray:
            red.append(('coverage', '%d repositor%s in the registry %s not public (not named)'
                        % (stray, 'y' if stray == 1 else 'ies', 'is' if stray == 1 else 'are')))
    for e in entries:
        repo, status = e['repo'], e['status']
        # A known non-public entry is already a coverage failure; do not read or name it here.
        if whole and repo not in public:
            continue
        releases, ok = ask('%s/repos/%s/%s/releases?per_page=100' % (GITHUB, ORG, repo))
        if ok:
            published = [r for r in (releases or []) if not r.get('draft')]
            if status['state'] in ('Released', 'Preview'):
                tag = 'v' + status['version']
                hit = [r for r in published if r.get('tag_name') == tag]
                if not hit:
                    red.append(('%s status' % repo, '%s, but %s is not published' % (status['state'], tag)))
                elif hit[0].get('prerelease') != (status['state'] == 'Preview'):
                    red.append(('%s status' % repo, '%s, but %s is published %s' % (
                        status['state'], tag, 'as a prerelease' if hit[0].get('prerelease') else 'as a release')))
                else:
                    archive = next((c for c in e['channels'] if c['where'] == 'Release archive'), None)
                    if archive and archive['state'] == 'Available' and not hit[0].get('assets'):
                        red.append(('%s Release archive' % repo, 'Available, but %s carries no asset' % tag))
            else:
                for r in published:
                    if not r.get('tag_name', '').startswith('link-bundle-'):
                        red.append(('%s status' % repo, 'Unreleased, but %s is published' % r.get('tag_name')))
        if repo == SELF:
            notes.append('%s: its README is this repository\'s own, so its newest commit is not chased' % repo)
            continue
        readme_url = '%s/repos/%s/%s/commits?path=README.md&per_page=1' % (GITHUB, ORG, repo)
        head, ok = ask(readme_url)
        if ok:
            newest = head[0].get('sha') if isinstance(head, list) and head and isinstance(head[0], dict) else None
            old = e.get('readme')
            if not isinstance(newest, str) or not SHA.fullmatch(newest):
                gaps.append((readme_url, 'no valid README commit returned'))
            elif not isinstance(old, str) or not SHA.fullmatch(old) or not REPO_NAME.fullmatch(repo):
                red.append(('%s readme' % repo, 'invalid recorded README reference'))
                review_valid = False
            elif newest != old and repo in public:
                pending.append((repo, old, newest))
    # the tap
    brew = {e['name']: e['repo'] for e in entries
            for c in e['channels'] if c['where'] == 'Homebrew' and c['state'] == 'Available'}
    formulae, ok = ask('%s/repos/%s/homebrew-wolf/contents/Formula' % (GITHUB, ORG))
    if ok:
        have = {f['name'][:-3] for f in (formulae or []) if f.get('name', '').endswith('.rb')}
        for name in sorted(set(brew) - have):
            red.append(('%s Homebrew' % brew[name], 'Available, but the tap has no %s.rb' % name))
        for name in sorted(have - set(brew)):
            red.append(('tap', 'the tap has %s.rb, and no entry is Available on Homebrew under that name' % name))
    # the AUR
    ours, others = {}, {}
    for e in entries:
        for c in e['channels']:
            if c['where'] != 'AUR':
                continue
            if c['state'] == 'Available':
                for text in c.get('lines', []) + [c.get('url', '')]:
                    m = AUR_LINE.search(text.strip())
                    if m:
                        ours[m.group(1)] = e['repo']
            for name in DIFFERENT.findall(c.get('how', '')):
                others[name] = e['repo']
    if ours or others:
        import urllib.parse
        names = sorted(set(ours) | set(others))
        url = '%s/rpc/v5/info?%s' % (AUR, '&'.join('arg%%5B%%5D=%s' % urllib.parse.quote(n) for n in names))
        got, ok = ask(url)
        if ok:
            found = {r['Name']: r.get('URL') or '' for r in (got or {}).get('results', [])}
            for name, repo in sorted(ours.items()):
                if name not in found:
                    red.append(('%s AUR' % repo, 'no AUR package %s' % name))
                elif found[name].rstrip('/') != 'https://github.com/%s/%s' % (ORG, repo):
                    red.append(('%s AUR' % repo, '%s points at %s, not this project' % (name, found[name])))
            for name, repo in sorted(others.items()):
                if name not in found:
                    red.append(('%s AUR' % repo, 'the AUR\'s %s, called a different program, is not there' % name))
                elif ('github.com/%s/' % ORG) in found[name] + '/':
                    red.append(('%s AUR' % repo, 'the AUR\'s %s, called a different program, is this project\'s' % name))
    # the package repository, only when an entry says Package
    packages = [e for e in entries if e['pax']['state'] == 'Package']
    if packages:
        stamp, ok = ask('%s/pax/metadata/timestamp.json' % PKG)
        snap = targets = None
        if ok and stamp:
            snap, ok = ask('%s/pax/metadata/%d.snapshot.json' % (PKG, stamp['signed']['meta']['snapshot.json']['version']))
        if ok and snap:
            targets, ok = ask('%s/pax/metadata/%d.targets.json' % (PKG, snap['signed']['meta']['targets.json']['version']))
        if ok and targets:
            files = list(targets['signed']['targets'])
            for e in packages:
                if not any(f.startswith(e['name'] + '-') for f in files):
                    red.append(('%s PAX' % e['repo'], 'Package, but the signed targets list names no %s package' % e['name']))
        elif ok:
            red.append(('PAX', 'the signed metadata did not lead to a targets list'))
    for where, why in red:
        out('FAIL registry-live %s: %s' % (where, why))
    for url, why in gaps:
        out('NOT MEASURED registry-live %s: %s' % (url, why))
    pending.sort()
    for repo, old, new in pending:
        out('PENDING registry-live %s readme: %s -> %s; %s' % (repo, old, new, compare_url(repo, old, new)))
    for note in notes:
        out('NOTE registry-live %s' % note)
    # A listing that never came back is no count of 0.
    seen = '%d public repositories' % len(public) if whole else 'the public repositories not read'
    out('registry-live: %s, %d in the registry (%d with a page, %d listed); %d red, %d not measured, %d pending README reviews'
        % (seen, len(named), len(entries), len(listed), len(red), len(gaps), len(pending)))
    if review is not None:
        review(pending if whole and not gaps and review_valid else None)
    return 1 if red else 3 if gaps else 0


def main(argv):
    if '--live' in argv:
        try:
            data = json.loads(REGISTRY.read_text())
        except (OSError, ValueError) as err:
            print('FAIL registry-live %s: cannot be read as JSON: %s' % (REGISTRY.relative_to(ROOT), err))
            return 1
        if '--github-output' in argv:
            i = argv.index('--github-output') + 1
            if i >= len(argv):
                sys.exit('--github-output requires a file')
            path = Path(argv[i])
            return live(data, http_fetch, review=lambda pending: github_review_output(path, pending))
        return live(data, http_fetch)
    if '--offline' not in argv:
        sys.exit('usage: check-registry.py --offline [--index DIST/projects/index.json] | --live [--github-output FILE]')
    index = argv[argv.index('--index') + 1] if '--index' in argv else None
    return check(index)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
