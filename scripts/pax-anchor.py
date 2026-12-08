#!/usr/bin/env python3
"""pax-anchor: /pax/ prints the package repository's root key from a pinned copy of paxage's trust anchor.

    python3 scripts/pax-anchor.py --stamp DIST
    python3 scripts/pax-anchor.py --check DIST

data/pax/TRUST-ANCHOR.md is paxage's docs/TRUST-ANCHOR.md, byte for byte, as
data/pax/SOURCE records it: the repository, the commit, the path and the git
blob id of the file at that commit. paxage's copy stays canonical; this site
prints the same identity apart from the repository it authenticates.

--stamp fills /pax/'s placeholders (__PAX_ROOT_SHA256__, __PAX_ROOT_SIZE__,
__PAX_ROOT_EXPIRES__, __PAX_ROOT_THRESHOLD__, __PAX_ROOT_KEYS__) from the
pinned copy, and refuses a copy whose blob id is not the recorded one.

--check is the pax-anchor row. Offline, it holds the pinned copy to the blob
id SOURCE records (an edit of the copy reds), and the served page to the
fingerprint, size, expiry, threshold and every root-role key ID the copy
states, with no placeholder left. That the recorded blob is still paxage's
needs the network and is the nightly's.

Prints `FAIL pax-anchor <where>: <why>` per finding and a summary line.
"""
import hashlib
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COPY = ROOT / 'data/pax/TRUST-ANCHOR.md'
SOURCE = ROOT / 'data/pax/SOURCE'
PAGE = Path('pax') / 'index.html'
MARKS = ('__PAX_ROOT_SHA256__', '__PAX_ROOT_SIZE__', '__PAX_ROOT_EXPIRES__', '__PAX_ROOT_THRESHOLD__',
         '__PAX_ROOT_KEYS__')


def blob_id(data):
    """The id git gives DATA as a blob."""
    return hashlib.sha1(b'blob %d\0' % len(data) + data).hexdigest()


def source():
    fields = {}
    for line in SOURCE.read_text().splitlines():
        if line.strip() and not line.startswith('#'):
            key, _, value = line.partition(' ')
            fields[key] = value.strip()
    return fields


def facts(text):
    """The identity the trust anchor states, or a list of what it lacks."""
    found = {
        'sha256': re.search(r'^SHA-256: `([0-9a-f]{64})`$', text, re.M),
        'size': re.search(r'^- Size: ([0-9,]+) bytes$', text, re.M),
        'expires': re.search(r'^- Expires: `([^`]+)`$', text, re.M),
        'threshold': re.search(r'^- Root threshold: (.+)$', text, re.M),
    }
    missing = [k for k, m in found.items() if not m]
    block = re.search(r'```text\n((?:[0-9a-f]{64}\n)+)```', text)
    if not block:
        missing.append('keys')
    if missing:
        return None, missing
    out = {k: m.group(1) for k, m in found.items()}
    out['keys'] = block.group(1).split()
    return out, []


def pinned(out):
    """The pinned copy's facts, or None after naming what is wrong with it."""
    data = COPY.read_bytes()
    want = source().get('blob')
    if blob_id(data) != want:
        out('FAIL pax-anchor data/pax/TRUST-ANCHOR.md: its blob id is %s, not the %s data/pax/SOURCE records'
            % (blob_id(data)[:12], (want or 'none')[:12]))
        return None
    stated, missing = facts(data.decode('utf-8'))
    if missing:
        out('FAIL pax-anchor data/pax/TRUST-ANCHOR.md: states no %s' % ', '.join(missing))
        return None
    return stated


def values(stated):
    return dict(zip(MARKS, (stated['sha256'], stated['size'], stated['expires'], stated['threshold'],
                            '\n'.join(stated['keys']))))


def stamp(dist, out=print):
    stated = pinned(out)
    if stated is None:
        return 1
    page = Path(dist) / PAGE
    text = page.read_text()
    for mark, value in values(stated).items():
        if text.count(mark) != 1:
            out('FAIL pax-anchor %s: carries %s %d times, needs 1' % (PAGE, mark, text.count(mark)))
            return 1
        text = text.replace(mark, value)
    page.write_text(text)
    page.chmod(0o644)
    out('  pax: the root key stamped from paxage %s' % source().get('commit', '?')[:12])
    return 0


def check(dist, out=print):
    findings = 0
    stated = pinned(out)
    if stated is None:
        findings += 1
    page = Path(dist) / PAGE
    if not page.is_file():
        out('FAIL pax-anchor %s: the build serves no such page' % PAGE)
        findings += 1
    elif stated is not None:
        text = page.read_text()
        for mark in MARKS:
            if mark in text:
                out('FAIL pax-anchor %s: %s was not stamped' % (PAGE, mark))
                findings += 1
        for name, value in (('fingerprint', stated['sha256']), ('size', stated['size']),
                            ('expiry', stated['expires']), ('threshold', stated['threshold'])):
            if value not in text:
                out('FAIL pax-anchor %s: does not state the %s the trust anchor states' % (PAGE, name))
                findings += 1
        for key in stated['keys']:
            if key not in text:
                out('FAIL pax-anchor %s: lacks the root-role key ID %s' % (PAGE, key[:12]))
                findings += 1
    out('pax-anchor: the pinned copy against paxage %s, %d finding(s)' % (source().get('commit', '?')[:12], findings))
    return 1 if findings else 0


def main(argv):
    if len(argv) != 2 or argv[0] not in ('--stamp', '--check'):
        print('usage: pax-anchor.py --stamp DIST | --check DIST', file=sys.stderr)
        return 2
    return stamp(argv[1]) if argv[0] == '--stamp' else check(argv[1])


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
