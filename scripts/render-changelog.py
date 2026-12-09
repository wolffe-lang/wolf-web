#!/usr/bin/env python3
"""Render one project's CHANGELOG.md into a site page.

The reading-page discipline applies: the page is generated from the
pinned checkout, so it can only show what the pin carries — never wrong,
only honestly behind. A pinned repo that does not carry a CHANGELOG.md
yet gets a page that SAYS so; an absent file is a fact to report, not a
build failure.

The markdown dialect is the small one the org's changelogs actually use:
#..#### headings, flat `- ` lists with indented continuations, fenced
code blocks, paragraphs, and inline `code`, **strong** and [links](…).
Everything is HTML-escaped first; no script, no style, CSP untouched.

Usage:
  render-changelog.py <name> <sub> <changelog.md> <repo-url> <pin> <outdir>

<changelog.md> may name a file that does not exist — that renders the
honest stub. Writes <outdir>/index.html, mode 0644.

A page per release. Every `## ` heading outside a code fence starts a
release, and each release is a page of its own, <outdir>/<name>/index.html;
<outdir>/index.html is the index: the text before the first release, then
each release, in the order the file gives them, linking its page. One page
for the whole file outgrew what a reader should have to load (the compiler's
passed 900 KB), and scripts/check-changelog-pages.py holds every page to
150 KB and every release heading to one page and one index entry.

A release whose heading starts with a version is named by it
(/changelog/wolf/0.2.45/). Any other is named from its date and its words: a
leading work tag (letters, then two or three digits) and any aside in
parentheses are dropped, the date comes first, and the words are cut at a
word near 60 characters; a repeated name is numbered. The index and the links
between releases show the heading the same way, without the tag or the
asides; each release's page shows it as written. Each index entry keeps the id its heading had on the single
page, so a link to /changelog/wolf/#0-2-45-2026-12-05 lands on the entry that
links the release's page. An entry whose label dropped a tag or an aside
takes its id from its label instead, since the old id may carry what was
dropped.
"""
import html
import importlib.util
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("site_chrome", ROOT / "scripts/site_chrome.py")
chrome = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(chrome)


CODE = re.compile(r"`([^`]+)`")
STRONG = re.compile(r"\*\*([^*]+)\*\*")
LINK = re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+|/[^)\s]*|#[^)\s]+)\)")


def inline(text: str) -> str:
    out = html.escape(text, quote=False)
    out = CODE.sub(r"<code>\1</code>", out)
    out = STRONG.sub(r"<strong>\1</strong>", out)
    out = LINK.sub(r'<a href="\2">\1</a>', out)
    return out


def slug(text: str, seen: dict) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "section"
    seen[s] = seen.get(s, 0) + 1
    return s if seen[s] == 1 else f"{s}-{seen[s]}"


def render(md: str, first_id: str = "") -> str:
    """MD as HTML. FIRST_ID, when given, is the first h2's id: a release page
    keeps the id its heading had on the single page."""
    out: list[str] = []
    seen: dict = {"main": 1}  # the page keeps "main" for its skip link
    if first_id:
        seen[first_id] = 1
    para: list[str] = []
    in_list = False
    in_code = False
    code_lines: list[str] = []
    first_h1_dropped = False

    def flush_para():
        nonlocal para
        if para:
            out.append(f"<p>{inline(' '.join(para))}</p>")
            para = []

    def close_list():
        nonlocal in_list
        if in_list:
            out.append("</ul>")
            in_list = False

    for line in md.splitlines():
        if in_code:
            if line.startswith("```"):
                out.append("<pre><code>" + html.escape("\n".join(code_lines)) + "</code></pre>")
                code_lines = []
                in_code = False
            else:
                code_lines.append(line)
            continue
        if line.startswith("```"):
            flush_para()
            close_list()
            in_code = True
            continue
        m = re.match(r"(#{1,4}) (.*)", line)
        if m:
            flush_para()
            close_list()
            level, text = len(m.group(1)), m.group(2).strip()
            if level == 1 and not first_h1_dropped:
                first_h1_dropped = True  # the page chrome is the h1
                continue
            tag = f"h{max(2, level)}"
            if first_id and tag == "h2":
                hid, first_id = first_id, ""
            else:
                hid = slug(text, seen)
            out.append(f'<{tag} id="{hid}">{inline(text)}</{tag}>')
            continue
        if line.startswith("- "):
            flush_para()
            if not in_list:
                out.append("<ul>")
                in_list = True
            out.append(f"<li>{inline(line[2:].strip())}</li>")
            continue
        if in_list and line.startswith("  ") and line.strip():
            out[-1] = out[-1][: -len("</li>")] + " " + inline(line.strip()) + "</li>"
            continue
        if not line.strip():
            flush_para()
            close_list()
            continue
        close_list()
        para.append(line.strip())
    flush_para()
    close_list()
    if in_code:  # an unclosed fence is still content
        out.append("<pre><code>" + html.escape("\n".join(code_lines)) + "</code></pre>")
    return "\n".join(out)




HEADING = re.compile(r"(#{1,4}) (.*)")
VERSION = re.compile(r"v?(\d+\.\d+\.\d+(?:-[0-9A-Za-z.]+)?)(?=\s|$)")
DATE = re.compile(r"\d{4}-\d\d-\d\d")
TAG = re.compile(r"[A-Za-z]{1,6}\d{2,3}\b[,:]?\s*(?:—\s*)?")
ASIDE = re.compile(r"\s*\([^()]*\)")
NAME_WORDS = 60


def split(md: str):
    """(preamble, releases): the text before the first `## ` heading outside a
    fence, then one (heading, id, text) per release, in the file's order. Each
    id is the one the single page gave that heading, every heading of the file
    slugged in order as render() does."""
    pre: list[str] = []
    releases: list[list] = []
    seen: dict = {"main": 1}
    in_code = False
    first_h1_dropped = False
    for line in md.splitlines():
        if line.startswith("```"):
            in_code = not in_code
        elif not in_code:
            m = HEADING.match(line)
            if m:
                level, text = len(m.group(1)), m.group(2).strip()
                if level == 1 and not first_h1_dropped:
                    first_h1_dropped = True
                else:
                    hid = slug(text, seen)
                    if level == 2 and not (len(releases) == 1 and not any(l.startswith("## ") for l in releases[0][2][1:])):
                        releases.append([text, hid, []])
        (releases[-1][2] if releases else pre).append(line)
    return "\n".join(pre), [(t, i, "\n".join(body)) for t, i, body in releases]


def label(heading: str) -> str:
    """The heading as the index, the titles and the links between releases
    show it: a leading work tag and any aside in parentheses dropped. The
    release's own page shows the heading as written."""
    text = TAG.sub("", heading, count=1) if TAG.match(heading) else heading
    while ASIDE.search(text):
        text = ASIDE.sub("", text)
    return " ".join(text.split())


def page_name(heading: str) -> str:
    """A release page's directory: its version, or its date and its words."""
    m = VERSION.match(heading)
    if m:
        return m.group(1)
    text = label(heading)
    date = DATE.search(text)
    if date:
        text = text[:date.start()] + " " + text[date.end():]
    words = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    if len(words) > NAME_WORDS:
        words = words[:NAME_WORDS + 1]
        words = words[:words.rfind("-")] if "-" in words else words[:NAME_WORDS]
    parts = [p for p in (date.group(0) if date else "", words) if p]
    return "-".join(parts) or "release"


def page_names(headings) -> list:
    """page_name() of each heading, a repeat numbered -2, -3 in order."""
    seen: dict = {}
    out = []
    for h in headings:
        base = page_name(h)
        seen[base] = seen.get(base, 0) + 1
        out.append(base if seen[base] == 1 else f"{base}-{seen[base]}")
    return out


def page(name: str, sub: str, title: str, current: str, body: str, footer: str) -> str:
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)} · wolf</title>
<meta name="description" content="{html.escape(sub, quote=True)}">
<link rel="stylesheet" href="{chrome.style_href()}">
<link rel="icon" href="/wolf.svg" type="image/svg+xml">
</head>
<body>
<a class="skip" href="#main">Skip to content</a>
{chrome.masthead(current)}

<main id="main">
<header class="page">
  <h1>{html.escape(name)} changelog</h1>
  <p class="sub">{inline(sub)}</p>
</header>
{body}
</main>

<footer class="site">
<div class="inner">
  <p>{footer}</p>
{chrome.footer()}
</div>
</footer>
</body>
</html>
"""


def emit(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(0o644)


def main(argv) -> int:
    name, sub, src, repo, pin, outdir = argv[1:7]
    src, out = Path(src), Path(outdir)
    here = f"/changelog/{out.name}/"
    current = chrome.current_href("changelog/index.html")
    title = f"{name} changelog"
    if not src.is_file():
        body = (
            '<section>\n'
            f'  <p>The checkout of <a href="{repo}">{html.escape(name)}</a> this site is built'
            f' from (<code>{pin}</code>) does not carry a <code>CHANGELOG.md</code> yet, so there'
            ' is honestly nothing to render. This page fills in when the site\'s pin advances'
            ' past one; until then, the commit log at the repository is the record.</p>\n'
            '</section>'
        )
        footer = (
            f'Generated from <a href="{repo}">{html.escape(name)}</a> revision '
            f'<code>{pin}</code>, the checkout this site was built from.'
        )
        emit(out / "index.html", page(name, sub, title, current, body, footer))
        print(f"  changelog/{out.name}: absent, said so")
        return 0
    footer = (
        f'Rendered from <code>CHANGELOG.md</code> at\n'
        f'  <a href="{repo}">{html.escape(name)}</a> revision <code>{pin}</code>, the checkout '
        f'this site was built from. The page shows what that revision carries — never wrong, '
        f'only honestly behind.'
    )
    pre, releases = split(src.read_text())
    names = page_names([h for h, _, _ in releases])
    # An entry keeps its heading's id from the single page when its label is
    # the heading as written. When the label dropped a work tag or an aside,
    # the old id may carry what the label dropped, so the entry's id comes
    # from its label, and an old link to it lands on the index.
    taken = {"main": 1, **{i: 1 for _, i, _ in releases}}
    entries = []
    kept = True
    for k, ((heading, hid, text), dirname) in enumerate(zip(releases, names)):
        eid = hid
        if label(heading) != " ".join(heading.split()):
            eid, kept = slug(label(heading), taken), False
        entries.append(f'  <li id="{eid}"><a href="{here}{dirname}/">{inline(label(heading))}</a></li>')
        nav = [f'<a href="{here}">Every release</a>']
        if k > 0:
            nav.append(f'newer: <a href="{here}{names[k - 1]}/">{inline(label(releases[k - 1][0]))}</a>')
        if k + 1 < len(releases):
            nav.append(f'older: <a href="{here}{names[k + 1]}/">{inline(label(releases[k + 1][0]))}</a>')
        links = f'<nav class="releases" aria-label="Releases">\n  <p>{" · ".join(nav)}</p>\n</nav>'
        body = f'{links}\n<section>\n{render(text, hid)}\n</section>\n{links}'
        emit(out / dirname / "index.html",
             page(name, sub, f"{label(heading)} · {title}", current, body, footer))
    intro = render(pre)
    listing = "\n".join(
        ['<section>'] + ([intro] if intro else []) +
        ['<p>Each release has a page of its own, in the order the file gives them.'
         + (' A link to a release on the single page this used to be lands on its entry here.' if kept else '')
         + '</p>',
         '<ul class="releases">'] + entries + ['</ul>', '</section>'])
    emit(out / "index.html", page(name, sub, title, current, listing, footer))
    print(f"  changelog/{out.name}: rendered, a page per release")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
