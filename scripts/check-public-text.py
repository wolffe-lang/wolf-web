#!/usr/bin/env python3
"""Hold every served file to the public-text rules.

    python3 scripts/check-public-text.py DIST

Walks DIST (the built site) and reads every text file it serves: pages,
stylesheets, scripts, and the markdown, text and JSON files served as they
are. A finding is printed as

    ::error::public text: PATH:LINE rule=KIND

naming the served file, the line and the kind of rule, and never the text
that matched: the point of the check is that the text does not travel.

Two halves.

  The general rules live here because they reveal nothing: a numbered
  ruling (`ruling #N`, `R-name-N`), the phrase "the maintainer", and the
  markers of a planning path (`sprints/`, `HANDOFF/`, `~/lanes`, `/lanes/`).

  The literal names (hosts, private repositories, lane prefixes) come from
  the PUBLIC_TEXT_DENY environment variable, which CI fills from a
  repository secret and no tracked file holds. One entry per line; blank
  lines and lines starting with # are ignored; matching ignores case.
    word:TEXT    TEXT as a whole word (dots, dashes and slashes literal)
    lane:PREFIX  PREFIX followed directly by two or three digits, as a
                 whole word
  Without the variable the literal half prints `SKIP public-text-deny
  reason=no-list`, which is not a pass, and the general half still runs.
  A malformed entry stops the check; its message names the entry's line
  number in the list, not its text.

With --baseline FILE the check is a ratchet over text this repository does
not write. FILE holds one line per served path and rule kind,

    PATH KIND COUNT

and a path's findings of a kind may number at most its COUNT. A count that
measures lower must be lowered in the same change, so the file only falls,
and a line for a path the site no longer serves is stale. A path this
repository writes (a page from site/, the site's own changelog, or a project
page rendered from data/projects.json) may not have a line, except a path the
file names on a line
`history PATH through DATE`: old text the project chose to keep as it was
written, in the entries whose heading date is DATE or earlier. Findings in a
later entry, or outside any entry, fail however the count stands: new text
is held to the rules in full. Lines of the literal
kinds (word, lane) are held only when PUBLIC_TEXT_DENY is set. Findings on a
path with no line are printed one by one; a path over its count is named
with both numbers.

Exit status: 1 on any finding, 2 on a malformed list or baseline, 0 otherwise.
"""
import os
import re
import sys
from pathlib import Path

TEXT = {'.html', '.css', '.js', '.mjs', '.md', '.txt', '.json', '.ebnf', '.svg', '.xml', '.lu'}

# A whole word: not preceded or followed by a letter, digit or underscore.
B, E = r'(?<![A-Za-z0-9_])', r'(?![A-Za-z0-9_])'

GENERAL = [
    ('ruling-id', re.compile(r'\bruling\s*#\s*\d+|' + B + r'R-[a-z0-9]+-\d+' + E, re.I)),
    ('maintainer', re.compile(r'\bthe\s+maintainer\b', re.I)),
    ('planning-path', re.compile(r'(?:^|[^\w.-])sprints/|\bHANDOFF/|~/lanes\b|/lanes/[a-z]', re.I)),
]


def deny_rules(text):
    """The literal rules from the list's text, or exit 2 naming a bad line."""
    rules = []
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith('#'):
            continue
        kind, sep, value = line.partition(':')
        if not sep or not value.strip() or kind not in ('word', 'lane'):
            print('::error::PUBLIC_TEXT_DENY line %d is not word:TEXT or lane:PREFIX' % number)
            sys.exit(2)
        value = value.strip()
        if kind == 'word':
            rules.append(('word', re.compile(B + re.escape(value) + E, re.I)))
        else:
            if not re.fullmatch(r'[A-Za-z]+', value):
                print('::error::PUBLIC_TEXT_DENY line %d: a lane prefix is letters only' % number)
                sys.exit(2)
            rules.append(('lane', re.compile(B + re.escape(value) + r'\d{2,3}' + E, re.I)))
    return rules


def scan(path, rules):
    """(line, kind) for every rule that matches a line of the file."""
    out = []
    text = path.read_bytes().decode('utf-8', 'replace')
    for number, line in enumerate(text.splitlines(), 1):
        for kind, pattern in rules:
            if pattern.search(line):
                out.append((number, kind))
    return out


ROOT = Path(__file__).resolve().parents[1]
LITERAL = ('word', 'lane')
KINDS = {name for name, _ in GENERAL} | set(LITERAL)


def owned(served):
    """Whether this repository writes the served path's text."""
    return ((ROOT / 'site' / served).is_file() or served.startswith('changelog/site/')
            or served.startswith('projects/'))


def read_baseline(path):
    """({(path, kind): count}, {history paths}), or exit 2 naming a bad line."""
    counts, history = {}, {}
    for number, raw in enumerate(Path(path).read_text().splitlines(), 1):
        line = raw.split('#', 1)[0].strip()
        if not line:
            continue
        parts = line.split()
        if len(parts) == 4 and parts[0] == 'history' and parts[2] == 'through' \
                and re.fullmatch(r'\d{4}-\d\d-\d\d', parts[3]):
            history[parts[1]] = parts[3]
        elif len(parts) == 3 and parts[1] in KINDS and parts[2].isdigit() and int(parts[2]) > 0:
            if (parts[0], parts[1]) in counts:
                print('::error::public-text baseline line %d repeats %s %s' % (number, parts[0], parts[1]))
                sys.exit(2)
            counts[(parts[0], parts[1])] = int(parts[2])
        else:
            print('::error::public-text baseline line %d is not PATH KIND COUNT or history PATH through DATE' % number)
            sys.exit(2)
    return counts, history


HEADING_DATE = re.compile(r'<h2\b[^>]*>.*?\u2014\s*(\d{4}-\d\d-\d\d)')
_dates = {}


def in_history(path, line, through):
    """Whether a line of a changelog page falls in an entry dated `through` or earlier."""
    if path not in _dates:
        marks, current = [], None
        for text in path.read_bytes().decode('utf-8', 'replace').splitlines():
            if '<h2' in text:
                found = HEADING_DATE.search(text)
                current = found[1] if found else None
            marks.append(current)
        _dates[path] = marks
    date = _dates[path][line - 1]
    return date is not None and date <= through


def main(argv):
    args = argv[1:]
    baseline = None
    if len(args) == 3 and args[0] == '--baseline':
        baseline, args = args[1], args[2:]
    if len(args) != 1:
        print('usage: check-public-text.py [--baseline FILE] DIST', file=sys.stderr)
        return 2
    dist = Path(args[0])
    rules = list(GENERAL)
    listed = os.environ.get('PUBLIC_TEXT_DENY')
    literal_on = listed is not None and bool(listed.strip())
    if not literal_on:
        print('SKIP public-text-deny reason=no-list')
    else:
        literal = deny_rules(listed)
        rules += literal
        print('public text: %d literal rules from PUBLIC_TEXT_DENY' % len(literal))
    counts, history = read_baseline(baseline) if baseline else ({}, {})
    files = sorted(p for p in dist.rglob('*') if p.is_file() and p.suffix in TEXT)
    served = {str(p.relative_to(dist)) for p in files}
    bad = 0
    for path in history:
        if not owned(path):
            print('::error::public-text baseline: history names %s, which this repository does not write' % path)
            bad += 1
    for (path, kind), count in sorted(counts.items()):
        if owned(path) and path not in history:
            print('::error::public-text baseline: %s is written here and may not have a count' % path)
            bad += 1
        if path not in served:
            print('::error::public-text baseline: %s %s is stale; the site no longer serves %s' % (path, kind, path))
            bad += 1
    findings = 0
    for path in files:
        rel = str(path.relative_to(dist))
        found = scan(path, rules)
        findings += len(found)
        if rel in history:
            new = [(n, k) for n, k in found if not in_history(path, n, history[rel])]
            for n, k in new:
                if k in LITERAL and not literal_on:
                    continue
                print('::error::public text: %s:%d rule=%s (an entry after %s)' % (rel, n, k, history[rel]))
                bad += 1
            found = [f for f in found if f not in new]
        for kind in sorted({k for _, k in found} | {k for (p, k) in counts if p == rel}):
            if kind in LITERAL and not literal_on:
                continue
            lines = [n for n, k in found if k == kind]
            allowed = counts.get((rel, kind), 0)
            if allowed == 0:
                for n in lines:
                    print('::error::public text: %s:%d rule=%s' % (rel, n, kind))
                bad += len(lines)
            elif len(lines) > allowed:
                print('::error::public text: %s rule=%s has %d findings, its baseline %d' % (rel, kind, len(lines), allowed))
                bad += 1
            elif len(lines) < allowed:
                print('::error::public text: %s rule=%s fell to %d from its baseline %d; lower the baseline' % (rel, kind, len(lines), allowed))
                bad += 1
    held = sum(v for (p, k), v in counts.items() if literal_on or k not in LITERAL)
    print('public text: %d served files read, %d findings, %d held by the baseline, %d failing' % (
        len(files), findings, held, bad))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
