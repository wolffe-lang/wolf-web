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

Exit status: 1 on any finding, 2 on a malformed list, 0 otherwise.
"""
import os
import re
import sys
from pathlib import Path

TEXT = {'.html', '.css', '.js', '.mjs', '.md', '.txt', '.json', '.ebnf', '.svg', '.xml'}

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


def main(argv):
    if len(argv) != 2:
        print('usage: check-public-text.py DIST', file=sys.stderr)
        return 2
    dist = Path(argv[1])
    rules = list(GENERAL)
    listed = os.environ.get('PUBLIC_TEXT_DENY')
    if listed is None or not listed.strip():
        print('SKIP public-text-deny reason=no-list')
    else:
        literal = deny_rules(listed)
        rules += literal
        print('public text: %d literal rules from PUBLIC_TEXT_DENY' % len(literal))
    files = sorted(p for p in dist.rglob('*') if p.is_file() and p.suffix in TEXT)
    findings = 0
    for path in files:
        for number, kind in scan(path, rules):
            print('::error::public text: %s:%d rule=%s' % (path.relative_to(dist), number, kind))
            findings += 1
    print('public text: %d served files read, %d findings' % (len(files), findings))
    return 1 if findings else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
