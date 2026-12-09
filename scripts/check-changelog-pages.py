#!/usr/bin/env python3
"""The changelogs, a page per release, held from outside the renderer.

  check-changelog-pages.py DIST NAME=SOURCE...

For each NAME=SOURCE (dist/changelog/NAME/, rendered from SOURCE):
- every `## ` heading of SOURCE outside a code fence is the first h2 of
  exactly one release page, DIST/changelog/NAME/<dir>/index.html, and has
  exactly one entry in DIST/changelog/NAME/index.html linking that page;
- every release page answers a heading: none is left over.
And for every file under DIST/changelog/: no file is over 150 KB.

The headings are read here with their own small reader, not the renderer's
splitter, so a release the splitter drops is named: by its source file and
line, never by its text (a heading is upstream prose, and this check's output
is a public log). A file over the limit is named with its size.

Exit status: 1 on any finding, 2 on bad arguments, 0 otherwise.
"""
import html
import re
import sys
from pathlib import Path

LIMIT = 1024 * 1024 + 1
H2 = re.compile(r'<h2 id="[^"]*">(.*?)</h2>', re.S)
ENTRY = re.compile(r'<li id="[^"]*"><a href="/changelog/([^/"]+)/([^/"]+)/">')
TAGS = re.compile(r'<[^>]+>')
MD_LINK = re.compile(r'\[([^\]]+)\]\([^)\s]+\)')


def headings(md):
    """[(line, text)] for each `## ` heading outside a ``` fence."""
    out, fence = [], False
    for n, line in enumerate(md.splitlines(), 1):
        if line.startswith('```'):
            fence = not fence
        elif not fence and line.startswith('## '):
            out.append((n, line[3:].strip()))
    return out


def plain_md(text):
    text = MD_LINK.sub(r'\1', text).replace('**', '').replace('`', '')
    return ' '.join(text.split())


def plain_html(text):
    return ' '.join(html.unescape(TAGS.sub('', text)).split())


def check(dist, pairs):
    """The findings, as lines; [] when every release is a page and every file fits."""
    dist = Path(dist)
    found = []
    for name, source in pairs:
        source = Path(source)
        wanted = headings(source.read_text()) if source.is_file() else []
        root = dist / 'changelog' / name
        pages = {}
        for p in sorted(root.glob('*/index.html')):
            m = H2.search(p.read_text())
            pages[p.parent.name] = plain_html(m.group(1)) if m else None
        index = (root / 'index.html').read_text() if (root / 'index.html').is_file() else ''
        entries = [d for n, d in ENTRY.findall(index) if n == name]
        unused_pages = dict(pages)
        unused_entries = list(entries)
        for line, text in wanted:
            want = plain_md(text)
            where = 'the release heading at %s line %d' % (source.name, line)
            hit = next((d for d, t in unused_pages.items() if t == want), None)
            if hit is None:
                found.append('%s: %s has no page' % (name, where))
            else:
                del unused_pages[hit]
            entry = next((d for d in unused_entries if pages.get(d) == want), None)
            if entry is None:
                found.append('%s: %s has no index entry' % (name, where))
            else:
                unused_entries.remove(entry)
        for d in sorted(unused_pages):
            found.append('%s: changelog/%s/%s/ answers no release heading' % (name, name, d))
        for d in unused_entries:
            found.append('%s: the index links changelog/%s/%s/, which answers no release heading' % (name, name, d))
    for p in sorted((dist / 'changelog').rglob('*')):
        if p.is_file() and p.stat().st_size > LIMIT:
            found.append('size: %s is %d bytes, over %d' % (p.relative_to(dist), p.stat().st_size, LIMIT))
    return found


def main(argv):
    if len(argv) < 3 or not all('=' in a for a in argv[2:]):
        print('usage: check-changelog-pages.py DIST NAME=SOURCE...', file=sys.stderr)
        return 2
    dist = Path(argv[1])
    pairs = [tuple(a.split('=', 1)) for a in argv[2:]]
    found = check(dist, pairs)
    for f in found:
        print('::error::changelog pages: %s' % f)
    files = [p for p in (dist / 'changelog').rglob('*') if p.is_file()]
    largest = max(files, key=lambda p: p.stat().st_size) if files else None
    releases = sum(len(list((dist / 'changelog' / n).glob('*/index.html'))) for n, _ in pairs)
    print('changelog pages: %d changelogs, %d release pages, %d files; the largest %s; %d finding(s)' % (
        len(pairs), releases, len(files),
        '%s at %d bytes' % (largest.relative_to(dist), largest.stat().st_size) if largest else 'none',
        len(found)))
    return 1 if found else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
