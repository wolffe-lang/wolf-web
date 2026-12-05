#!/usr/bin/env python3
"""Hold every tracked file to the public-text rules.

    python3 scripts/check-tracked-text.py [--fixtures FILE] [ROOT]

The served-text check reads what the site serves. This one reads what the
repository holds: every file `git ls-files` names under ROOT (by default the
checkout this script is in), `.github/` and every suffix included. Each file
is held to the rules of scripts/check-public-text.py: the general rules
always, and the literal rules (word, lane) when PUBLIC_TEXT_DENY is set. The
rules run over a file's whole text, so a phrase wrapped across two lines is
found too, at the line where it starts.
Without it the literal half prints `SKIP tracked-text-deny reason=no-list`,
which is not a pass, and the general half still runs.

Submodules are other repositories and are not read here. A file holding a
NUL byte or text that is not UTF-8 is binary and is not read. Both are
counted in the summary line.

A finding is printed as

    ::error::tracked text: PATH:LINE rule=KIND

naming the file, the line and the kind of rule, never the text that matched.
A tracked path is public text too, so each path is held to the same rules,
submodules' and binary files' included. A hit in a path is printed with the
matched part of the path replaced by its rule kind in brackets,

    ::error::tracked text: notes/[KIND]-plan.txt rule=KIND (in the path)

so the text still does not travel, and no fixture holds it.

Some files hold a hit on purpose: the rules' own definitions, and tests that
feed a check a hit to watch it fail. FILE (by default
scripts/tracked-text-fixtures.txt) names them, one line per file and kind:

    PATH KIND COUNT REASON

The count is exact: a fixture file that gains a hit, or loses one, fails
until its line says so. A line for a path the repository no longer tracks is
stale. Lines of the literal kinds are held only when PUBLIC_TEXT_DENY is set.

Exit status: 1 on any finding, 2 on a malformed list or fixtures file, 0
otherwise.
"""
import bisect
import importlib.util
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location('public_text', HERE / 'check-public-text.py')
public_text = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(public_text)

KINDS = public_text.KINDS
LITERAL = public_text.LITERAL


def read_fixtures(path, out=print):
    """{(path, kind): count} and the reasons, or exit 2 naming a bad line."""
    counts = {}
    if not path.is_file():
        return counts
    for number, raw in enumerate(path.read_text().splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith('#'):
            continue
        parts = line.split(None, 3)
        if (len(parts) < 4 or parts[1] not in KINDS or not parts[2].isdigit()
                or int(parts[2]) < 1 or (parts[0], parts[1]) in counts):
            out('::error::tracked-text fixtures line %d is not PATH KIND COUNT REASON, '
                  'with a known kind, a count of one or more and no repeat' % number)
            sys.exit(2)
        counts[(parts[0], parts[1])] = int(parts[2])
    return counts


def tracked(root):
    """(path, mode) for every entry git's index names under ROOT."""
    out = subprocess.run(['git', '-C', str(root), 'ls-files', '-s', '-z'],
                         check=True, capture_output=True).stdout
    entries = []
    for record in out.split(b'\0'):
        if not record:
            continue
        meta, _, name = record.partition(b'\t')
        entries.append((name.decode('utf-8', 'surrogateescape'), meta.split()[0].decode()))
    return entries


def text_of(root, path, mode):
    """The file's text, or None when it is binary."""
    full = root / path
    if mode == '120000':
        data = os.readlink(full).encode('utf-8', 'surrogateescape')
    else:
        data = full.read_bytes()
    if b'\0' in data:
        return None
    try:
        return data.decode('utf-8')
    except UnicodeDecodeError:
        return None


def scan(text, rules):
    """Sorted (line, kind) pairs, one per line and kind. The rules run over the
    whole text, so a phrase wrapped across two lines is found too, at the line
    where it starts."""
    starts = [0]
    for i, ch in enumerate(text):
        if ch == '\n':
            starts.append(i + 1)
    found = set()
    for kind, pattern in rules:
        for match in pattern.finditer(text):
            at = match.start()
            if text[at:at + 1] == '\n':
                at += 1
            found.add((bisect.bisect_right(starts, at), kind))
    return sorted(found)


def check(root, fixtures_path, environ, out=print):
    rules = list(public_text.GENERAL)
    listed = environ.get('PUBLIC_TEXT_DENY')
    literal_on = listed is not None and bool(listed.strip())
    if not literal_on:
        out('SKIP tracked-text-deny reason=no-list')
    else:
        rules += public_text.deny_rules(listed)
    fixtures = read_fixtures(fixtures_path, out)
    entries = tracked(root)
    names = {p for p, _ in entries}
    bad = 0
    for (path, kind) in sorted(fixtures):
        if path not in names:
            out('::error::tracked-text fixtures: %s %s is stale; the repository no longer tracks %s'
                % (path, kind, path))
            bad += 1
    read = binary = modules = findings = held = 0
    for path, mode in sorted(entries):
        named = [(kind, pattern) for kind, pattern in rules
                 if pattern.search(path) and not (kind in LITERAL and not literal_on)]
        if named:
            masked = path
            for kind, pattern in rules:
                masked = pattern.sub('[%s]' % kind, masked)
            for kind, _ in named:
                out('::error::tracked text: %s rule=%s (in the path)' % (masked, kind))
            bad += len(named)
            findings += len(named)
        if mode == '160000':
            modules += 1
            continue
        text = text_of(root, path, mode)
        if text is None:
            binary += 1
            continue
        read += 1
        found = scan(text, rules)
        findings += len(found)
        for kind in sorted({k for _, k in found} | {k for (p, k) in fixtures if p == path}):
            if kind in LITERAL and not literal_on:
                continue
            at = [n for n, k in found if k == kind]
            allowed = fixtures.get((path, kind), 0)
            if allowed == 0:
                for n in at:
                    out('::error::tracked text: %s:%d rule=%s' % (path, n, kind))
                bad += len(at)
            elif len(at) != allowed:
                out('::error::tracked text: %s rule=%s has %d, its fixture line %d'
                    % (path, kind, len(at), allowed))
                bad += 1
            else:
                held += allowed
    out('tracked text: %d files read (%d binary and %d submodules not read), %d findings, '
        '%d held as fixtures, %d failing' % (read, binary, modules, findings, held, bad))
    return 1 if bad else 0


def main(argv):
    args = argv[1:]
    fixtures = HERE / 'tracked-text-fixtures.txt'
    if len(args) >= 2 and args[0] == '--fixtures':
        fixtures, args = Path(args[1]), args[2:]
    if len(args) > 1:
        print('usage: check-tracked-text.py [--fixtures FILE] [ROOT]', file=sys.stderr)
        return 2
    root = Path(args[0]) if args else HERE.parent
    return check(root, fixtures, os.environ)


if __name__ == '__main__':
    sys.exit(main(sys.argv))
