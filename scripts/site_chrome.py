#!/usr/bin/env python3
"""The parts every page lupp.us writes shares: masthead, footer line, stylesheet.

    python3 scripts/site_chrome.py DIST

site/_masthead.html and site/_footer.html are partials, never served. A hand
page carries `<!-- masthead -->` and `<!-- footer -->` where they go; this
script, run by build.sh on dist/ while it holds the static site alone, puts the
partials there, writes dist/style.css (site/style.css with site/shared.css put
in at its include line) and gives every reference to /style.css the content
hash of what it now serves, as /std/ does for its own stylesheet. The std and
changelog renderers emit the same parts through masthead(), footer() and
style_href(), so there is one source for each.

The masthead marks one entry as the current page: the wordmark on /, std on
every page under /std/, changelog on every page under /changelog/, and on any
other page the entry for its own directory. /404.html is served at any path,
so it marks nothing. scripts/check-masthead.py holds the result.
"""
import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / 'site'
MASTHEAD_MARK = '<!-- masthead -->'
FOOTER_MARK = '<!-- footer -->'
CURRENT = ' aria-current="page"'
STYLE_INCLUDE = '/* shared: include site/shared.css */\n'
SHARED_BEGIN = '/* shared: begin */'
SHARED_END = '/* shared: end */'
BARE_STYLE = 'href="/style.css"'
# Pages the site serves but does not write: the book (mdBook's markup, in the
# book's own theme) and /docs/api/ (the compiler's `wolf doc` sample output,
# copied verbatim with its own stylesheet). Neither wears the masthead.
NOT_OURS = ('book/', 'docs/api/')


def partial(name):
    """A partial's text, without its final newline."""
    return (SITE / name).read_text().rstrip('\n')


def current_href(rel):
    """The href the masthead marks on the page at dist-relative path REL, or None.

    A page marks the entry for its top-level section when the masthead has one:
    /std/net/ marks nothing, since std is reached through Docs, not the
    masthead; /install/wolf/ marks Install."""
    parts = rel.split('/')
    if len(parts) == 1:
        return '/' if parts[0] == 'index.html' else None
    href = '/' + parts[0] + '/'
    return href if 'href="%s"' % href in partial('_masthead.html') else None


def masthead(current):
    """The masthead partial with CURRENT's entry marked (unmarked for None)."""
    text = partial('_masthead.html')
    if current is None:
        return text
    anchor = 'href="%s"' % current
    if text.count(anchor) != 1:
        raise ValueError('the masthead has %d entries for %s, needs 1' % (text.count(anchor), current))
    return text.replace(anchor, anchor + CURRENT, 1)


def footer():
    return partial('_footer.html')


def stylesheet():
    """dist/style.css: site/style.css with site/shared.css at its include line."""
    css = (SITE / 'style.css').read_text()
    if css.count(STYLE_INCLUDE) != 1:
        raise ValueError('site/style.css needs exactly one include line for site/shared.css')
    return css.replace(STYLE_INCLUDE, (SITE / 'shared.css').read_text(), 1)


def content_hash(text):
    return hashlib.sha256(text.encode()).hexdigest()[:12]


def style_href(css=None):
    return '/style.css?v=' + content_hash(stylesheet() if css is None else css)


def shared_block(css):
    """The shared block, markers included, or None when it is not there once."""
    if css.count(SHARED_BEGIN) != 1 or css.count(SHARED_END) != 1:
        return None
    start = css.index(SHARED_BEGIN)
    end = css.index(SHARED_END) + len(SHARED_END)
    return css[start:end] if start < end else None


def pages(dist):
    """Every HTML page under DIST the site writes, as (path, dist-relative posix path)."""
    out = []
    for page in sorted(dist.rglob('*.html')):
        rel = page.relative_to(dist).as_posix()
        if not rel.startswith(NOT_OURS):
            out.append((page, rel))
    return out


def stamp(dist, out=print):
    css = stylesheet()
    (dist / 'style.css').write_text(css)
    (dist / 'style.css').chmod(0o644)
    href = 'href="%s"' % style_href(css)
    counts = {'masthead': 0, 'footer': 0, 'style': 0}
    for page, rel in pages(dist):
        text = page.read_text()
        new = text
        for mark, part, key in ((MASTHEAD_MARK, None, 'masthead'), (FOOTER_MARK, footer(), 'footer')):
            n = new.count(mark)
            if n > 1:
                raise ValueError('%s carries %d %s marks, needs at most 1' % (rel, n, key))
            if n == 1:
                new = new.replace(mark, masthead(current_href(rel)) if part is None else part, 1)
                counts[key] += 1
        if BARE_STYLE in new:
            new = new.replace(BARE_STYLE, href)
            counts['style'] += 1
        if new != text:
            page.write_text(new)
            page.chmod(0o644)
    out('  chrome: masthead on %(masthead)d pages, footer line on %(footer)d, '
        'stylesheet hashed on %(style)d' % counts + ' (%s)' % href[6:-1])
    return counts


if __name__ == '__main__':
    if len(sys.argv) != 2:
        sys.exit('usage: site_chrome.py DIST')
    stamp(Path(sys.argv[1]))
