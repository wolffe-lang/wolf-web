#!/usr/bin/env python3
"""The package site vendors two of this site's files byte for byte: the shared block of CSS
(site/shared.css, as its docs/site-shared.css) and the masthead partial (site/_masthead.html, as its
docs/site-masthead.html). scripts/shared-lock.txt records each file's sha256, so a change to either is
seen here, in the change that makes it, and the lock's line moves with it: that is where the package
site's re-vendoring is asked for.

    check-shared-lock.py [--root DIR]

The lock holds `sha256 HEX PATH` lines; # starts a comment. Red (exit 1) when a listed file's sha256
differs from its line, a listed file is missing, or either vendored file has no line; each finding names
the path and both digests. Exit 2 on a malformed line, naming its line number. Green (exit 0) otherwise.
"""
import hashlib
import re
import sys
from pathlib import Path

LOCK = 'scripts/shared-lock.txt'
VENDORED = {'site/shared.css': 'docs/site-shared.css', 'site/_masthead.html': 'docs/site-masthead.html'}
LINE = re.compile(r'sha256 ([0-9a-f]{64}) (\S+)')


class Malformed(Exception):
    pass


def read(path):
    """[(hex, path)] from the lock at PATH; Malformed naming the first bad line."""
    out = []
    for n, raw in enumerate(Path(path).read_text().splitlines(), 1):
        line = raw.split('#', 1)[0].strip()
        if not line:
            continue
        m = LINE.fullmatch(line)
        if not m:
            raise Malformed('%s line %d is not `sha256 HEX PATH`' % (LOCK, n))
        out.append((m.group(1), m.group(2)))
    return out


def check(root):
    """The findings for the tree at ROOT, as lines; [] when every vendored file matches its line."""
    root = Path(root)
    found = []
    entries = read(root / LOCK)
    listed = {p for _, p in entries}
    for want, rel in entries:
        f = root / rel
        if not f.is_file():
            found.append('%s is listed in %s and missing' % (rel, LOCK))
            continue
        have = hashlib.sha256(f.read_bytes()).hexdigest()
        if have != want:
            found.append('%s is sha256 %s; the lock says %s. Move its line in %s in this change, and re-vendor it in '
                         'the package site as %s.' % (rel, have, want, LOCK, VENDORED.get(rel, rel)))
    for rel in sorted(VENDORED):
        if rel not in listed:
            found.append('%s has no line in %s' % (rel, LOCK))
    return found


def main(argv):
    root = Path(__file__).resolve().parents[1]
    args = argv[1:]
    if args[:1] == ['--root'] and len(args) == 2:
        root = Path(args[1])
    elif args:
        print('usage: check-shared-lock.py [--root DIR]', file=sys.stderr)
        return 2
    try:
        found = check(root)
    except Malformed as err:
        print('::error::shared lock: %s' % err)
        return 2
    for f in found:
        print('::error::shared lock: %s' % f)
    print('shared lock: %d file(s) the package site vendors, %d finding(s)' % (len(VENDORED), len(found)))
    return 1 if found else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
