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
schema too. Checking every public repository has an entry, and that a
release, a tap formula or an AUR package exists as an entry says, needs the
network and is the nightly's.

Prints `FAIL registry-schema <where>: <why>` per finding and a summary line.
Exit status 1 on any finding, 0 otherwise.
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


def main(argv):
    if '--offline' not in argv:
        sys.exit('usage: check-registry.py --offline [--index DIST/projects/index.json]')
    index = argv[argv.index('--index') + 1] if '--index' in argv else None
    return check(index)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
