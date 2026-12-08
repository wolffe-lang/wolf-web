#!/usr/bin/env python3
"""masthead-identical: every page the site writes wears the same masthead.

    python3 scripts/check-masthead.py DIST

For every HTML page under DIST but the book and /docs/api/ (pages the site
serves and does not write; see site_chrome.NOT_OURS), holds three things:

- the page carries exactly one `<header class="masthead">`, and it is
  site/_masthead.html byte for byte once its single `aria-current="page"` is
  removed; that one mark sits on the entry the page's path maps to (the
  wordmark on /, the entry for its top-level section when the masthead has
  one), and the page carries no other aria-current. A page whose section has
  no entry (/std/, /spec/, /reading/, /changelog/, /about/, reached through
  Docs) marks nothing, and so does /404.html, which is served at any path;
- the page carries the shared footer line, site/_footer.html, exactly once;
- the page's one stylesheet reference is /style.css with the content hash of
  the served DIST/style.css, and that file holds site/shared.css's block byte
  for byte.

Prints `FAIL masthead-identical <page>: <why>` per finding and a summary line.
Exit status 1 on any finding, 0 otherwise.
"""
import hashlib
import importlib.util
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('site_chrome', ROOT / 'scripts/site_chrome.py')
chrome = importlib.util.module_from_spec(spec)
spec.loader.exec_module(chrome)

BLOCK = re.compile(r'<header class="masthead">.*?</header>', re.S)
STYLE_LINK = re.compile(r'<link rel="stylesheet" href="(/style\.css[^"]*)"')


def first_difference(a, b):
    for number, (x, y) in enumerate(zip(a.split('\n'), b.split('\n')), 1):
        if x != y:
            return number
    return min(a.count('\n'), b.count('\n')) + 2


def check(dist, out=print):
    dist = Path(dist)
    findings = []

    def fail(rel, why):
        findings.append(rel)
        out('FAIL masthead-identical %s: %s' % (rel, why))

    partial = chrome.partial('_masthead.html')
    footer = chrome.footer()
    served = dist / 'style.css'
    css = served.read_text() if served.is_file() else ''
    want_href = '/style.css?v=' + hashlib.sha256(css.encode()).hexdigest()[:12]
    shared = (chrome.SITE / 'shared.css').read_text().rstrip('\n')
    if not css:
        fail('style.css', 'the build serves no /style.css')
    elif chrome.shared_block(css) != chrome.shared_block(shared) or chrome.shared_block(shared) is None:
        fail('style.css', 'the served stylesheet does not hold site/shared.css\'s block byte for byte')

    pages = chrome.pages(dist)
    for page, rel in pages:
        text = page.read_text()
        blocks = BLOCK.findall(text)
        if len(blocks) != 1:
            fail(rel, 'carries %d masthead blocks, needs 1' % len(blocks))
        else:
            block = blocks[0]
            current = chrome.current_href(rel)
            marks = block.count(chrome.CURRENT)
            elsewhere = text.count('aria-current=') - marks
            if current is None:
                if marks:
                    fail(rel, 'marks %d masthead entries; this page marks none' % marks)
                elif block != partial:
                    fail(rel, 'differs from site/_masthead.html at its line %d' % first_difference(block, partial))
            elif marks != 1:
                fail(rel, 'marks %d masthead entries, needs exactly 1' % marks)
            elif block.replace(chrome.CURRENT, '', 1) != partial:
                fail(rel, 'differs from site/_masthead.html at its line %d' % first_difference(
                    block.replace(chrome.CURRENT, '', 1), partial))
            else:
                try:
                    want = chrome.masthead(current)
                except ValueError as err:
                    fail(rel, str(err))
                else:
                    if block != want:
                        fail(rel, 'marks the wrong entry; this page marks %s' % current)
            if elsewhere:
                fail(rel, 'carries %d aria-current outside the masthead' % elsewhere)
        if text.count(footer) != 1:
            fail(rel, 'carries the shared footer line %d times, needs 1' % text.count(footer))
        links = STYLE_LINK.findall(text)
        if links != [want_href]:
            fail(rel, 'links %s, needs exactly %s' % (', '.join(links) or 'no stylesheet', want_href))

    out('masthead-identical: %d pages outside /book/ and /docs/api/, %d finding(s)' % (len(pages), len(findings)))
    return 1 if findings else 0


if __name__ == '__main__':
    if len(sys.argv) != 2:
        sys.exit('usage: check-masthead.py DIST')
    sys.exit(check(sys.argv[1]))
