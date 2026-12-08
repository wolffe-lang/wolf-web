#!/usr/bin/env python3
"""Render the project pages from the registry.

    python3 scripts/render-projects.py data/projects.json DIST
    python3 scripts/render-projects.py data/projects.json DIST --check

Writes DIST/projects/index.html (every entry, by group, and the listed
repositories, which have no page yet, under their groups), one page per
entry at DIST/projects/<repo>/index.html, and DIST/projects/index.json (the
registry as served), and puts the channels table into the install hub,
DIST/install/index.html, at its one `<!-- channels -->` mark. The pages wear the site's masthead, marking Projects,
and its footer line, through scripts/site_chrome.py like every other page.

Everything on a page comes from the registry; the renderer adds structure
only, and reads nothing else: no clock, no network, no checkout. Two renders
of one registry are therefore the same bytes.

--check is the registry-render row: it renders twice into two scratch
directories and requires the two byte-identical and identical to what DIST
holds, with no other file under DIST/projects/, and the install hub to
carry the rendered table once and no mark; it refuses a clock read in
this file's source; and it validates the served index.json against the
schema (scripts/check-registry.py's validator). Prints
`FAIL registry-render <where>: <why>` per finding and a summary line.
"""
import html
import importlib.util
import json
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


chrome = _load('site_chrome', 'scripts/site_chrome.py')
E = html.escape
GROUPS = ['Language and toolchain', 'The operating system', 'Tools', 'Games', 'This project']
MARK = {'Released': 'ok', 'Preview': 'warn', 'Unreleased': 'none', 'Available': 'ok', 'Prepared': 'warn',
        'None': 'none', 'In the image': 'ok', 'Dev image': 'ok', 'Installer': 'ok', 'Package': 'ok'}
NOT_STATED = 'Not stated'
LINK = re.compile(r'\[([^\]]+)\]\((https://[^)\s]+|/[^)\s]*)\)')


def inline(text):
    """Escape, then `code` and [text](https://… or /…) links; nothing else becomes markup."""
    parts = re.split(r'(`[^`]+`)', text)
    out = []
    for part in parts:
        if part.startswith('`') and part.endswith('`') and len(part) > 1:
            out.append('<code>%s</code>' % E(part[1:-1]))
        else:
            pos, piece = 0, []
            for m in LINK.finditer(part):
                piece.append(E(part[pos:m.start()]))
                piece.append('<a href="%s">%s</a>' % (E(m.group(2), quote=True), E(m.group(1))))
                pos = m.end()
            piece.append(E(part[pos:]))
            out.append(''.join(piece))
    return ''.join(out)


def plain(text):
    return re.sub(r'`([^`]+)`', r'\1', LINK.sub(r'\1', text))


def state(word):
    return '<span class="state %s">%s</span>' % (MARK.get(word, 'none'), E(word))


def title(e):
    return '%s(%s)' % (e['name'], e['section'])


def page(head_title, description, body, foot_note):
    return '''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>%s · wolf</title>
<meta name="description" content="%s">
<link rel="stylesheet" href="%s">
<link rel="icon" href="/wolf.svg" type="image/svg+xml">
</head>
<body>
<a class="skip" href="#main">Skip to content</a>
%s

<main id="main">
%s
</main>

<footer class="site">
<div class="inner">
  <p>%s</p>
%s
</div>
</footer>
</body>
</html>
''' % (E(head_title), E(description, quote=True), chrome.style_href(), chrome.masthead('/projects/'),
       body, foot_note, chrome.footer())


def licence(e):
    if e['licence'] == NOT_STATED:
        return 'Not stated in the repository'
    return '<a href="https://github.com/wolffe-lang/%s/blob/trunk/LICENSE">%s</a>%s' % (
        e['repo'], E(e['licence']), ', ' + inline(e['licence_also']) if 'licence_also' in e else '')


def project(e, entries):
    repo, name, sec = e['repo'], e['name'], e['section']
    status = e['status']
    version = ' %s' % E(status['version']) if 'version' in status else ''
    release = ' (<a href="%s">release page</a>)' % E(status['url'], quote=True) if 'url' in status else ''
    facts = [
        ('Status', '%s%s%s<br>%s' % (state(status['state']), version, release, inline(status['note']))),
        ('On PAX', '%s<br>%s' % (state(e['pax']['state']), inline(e['pax']['note']))),
        ('Builds on', inline(e['platforms'])),
        # The licence is one field of the registry, so a ruling on it is a one-line change there.
        ('Licence', licence(e)),
    ]
    if 'held_to' in e:
        facts.append(('Held to', inline(e['held_to'])))
    facts.append(('Source', '<a href="https://github.com/wolffe-lang/%s">wolffe-lang/%s</a>' % (repo, repo)))
    rows = ['<tr><th scope="row">PAX</th><td>%s</td><td>%s</td></tr>' % (state(e['pax']['state']), inline(e['pax']['note']))]
    commands = []
    for c in e['channels']:
        how = inline(c['how'])
        if 'url' in c:
            how += ' <a href="%s">%s</a>' % (E(c['url'], quote=True), 'Its page' if c['where'] != 'Release archive' else 'The release')
        rows.append('<tr><th scope="row">%s</th><td>%s</td><td>%s</td></tr>' % (E(c['where']), state(c['state']), how))
        if c.get('lines'):
            commands.append('<figure class="cmd">\n<figcaption>%s</figcaption>\n<pre><code>%s</code></pre>\n</figure>'
                            % (E(c['where']), E('\n'.join(c['lines']))))
    src = e['source']
    docs = ''.join('<dt><a href="%s">%s</a></dt><dd>%s</dd>' % (E(d['url'], quote=True), E(d['title']), inline(d['what']))
                   for d in e['docs'])
    known = {x['repo']: x for x in entries}
    see = ', '.join('<a href="/projects/%s/">%s</a>' % (E(t), E(title(known[t])) if t in known else E(t))
                    for t in e['see_also'])
    body = '''<p class="runhead" aria-hidden="true"><span>{t}</span><span>wolffe-lang</span><span>{t}</span></p>

<div class="project">
<div class="prose">
<h1>{name}</h1>
<p class="lede">{lede}</p>
</div>

<aside class="facts" aria-labelledby="facts-h">
<h2 id="facts-h">At a glance</h2>
<dl>
{facts}
</dl>
</aside>

<div class="prose">
<section aria-labelledby="what">
<h2 id="what">What it is</h2>
{about}
</section>

<section aria-labelledby="install">
<h2 id="install">Install</h2>
<div class="scroll" role="region" aria-labelledby="install-cap" tabindex="0">
<table class="channels">
<caption id="install-cap">Where {name} installs from</caption>
<thead><tr><th scope="col">Where</th><th scope="col">State</th><th scope="col">How</th></tr></thead>
<tbody>
{rows}
</tbody>
</table>
</div>
<p class="note">Available installs today. Prepared means the recipe is written and waits for a published release;
nothing installs from it until then, and this page shows a channel's commands only once it does.</p>
{commands}
<h3 id="source">From source</h3>
<figure class="cmd">
<figcaption>{caption}</figcaption>
<pre><code>{lines}</code></pre>
</figure>
{srcnote}
</section>

<section aria-labelledby="docs">
<h2 id="docs">Documentation</h2>
<dl class="index">{docs}</dl>
</section>
{see}
</div>
</div>

<p class="runfoot" aria-hidden="true"><span>wolffe-lang · {state}</span><span>{t}</span></p>'''.format(
        t=E(title(e)), name=E(name), lede=inline(e['lede']),
        facts='\n'.join('<dt>%s</dt>\n<dd>%s</dd>' % (k, v) for k, v in facts),
        about='\n'.join('<p>%s</p>' % inline(p) for p in e['about']),
        rows='\n'.join(rows), commands='\n'.join(commands),
        caption=E(src['caption']), lines=E('\n'.join(src['lines'])),
        srcnote='<p>%s</p>' % inline(src['note']) if 'note' in src else '',
        docs=docs, state=E(status['state'].lower()),
        see='\n<section aria-labelledby="see">\n<h2 id="see">See also</h2>\n<p class="mono">%s</p>\n</section>' % see
        if e['see_also'] else '')
    note = ('Written for this site from the project\'s own repository, its releases and its channels, re-read %s. '
            'The project\'s own pages are the record; where they and this page disagree, they are right.'
            % E(e['reread']))
    return page('%s · projects' % name, plain(e['lede']), body, note)


def index(entries, listed):
    parts = ['<header class="page">\n<h1>Projects</h1>\n<p class="sub">Every project below is written in wolf or '
             'for it, by section, the way a manual numbers its pages.</p>\n</header>']
    for group in GROUPS:
        members = [e for e in entries if e['group'] == group]
        unpaged = [x for x in listed if x['group'] == group]
        if not members and not unpaged:
            continue
        slug = re.sub(r'[^a-z]+', '-', group.lower()).strip('-')
        rows = ['<dt><a href="/projects/%s/">%s</a> %s</dt><dd>%s</dd>' % (
            E(e['repo']), E(title(e)), state(e['status']['state']), inline(e['lede'])) for e in members]
        rows += ['<dt><a href="https://github.com/wolffe-lang/%s">%s</a></dt><dd>%s</dd>' % (
            E(x['repo']), E(x['name']), inline(x['note'])) for x in unpaged]
        parts.append('<section aria-labelledby="%s">\n<h2 id="%s">%s</h2>\n<dl class="index">%s</dl>\n</section>' % (
            slug, slug, E(group), ''.join(rows)))
    parts.append('<p class="note">The same entries as data: <a href="/projects/index.json">index.json</a>.</p>')
    newest = max(e['reread'] for e in entries)
    return page('projects', 'The wolffe-lang projects: what each is, its state, and where it installs from.',
                '\n'.join(parts), 'Each entry is written for this site from its project\'s repository, releases and '
                'channels; the newest re-read is %s.' % E(newest))


CHANNELS = ['Homebrew', 'AUR', 'Release archive']
PAX_STATES = ['In the image', 'Dev image', 'Installer', 'Package']
INSTALL_MARK = '<!-- channels -->'


def install_table(entries):
    """The install hub's table: a row per entry with a channel, its channels' states and what it is in PAX;
    then the entries with no channel, one row per PAX state they share; an entry with neither is left out."""
    def link(e):
        return '<a href="/projects/%s/">%s</a>' % (E(e['repo']), E(e['name']))

    def row(head, states, pax):
        cells = ''.join('<td>%s</td>' % state(states.get(w, 'None')) for w in CHANNELS)
        return '<tr><th scope="row">%s</th>%s<td>%s</td></tr>' % (head, cells, state(pax))

    rows, quiet = [], {}
    for e in entries:
        states = {c['where']: c['state'] for c in e['channels']}
        if any(states.get(w, 'None') != 'None' for w in CHANNELS):
            rows.append(row(link(e), states, e['pax']['state']))
        elif e['pax']['state'] in PAX_STATES:
            quiet.setdefault(e['pax']['state'], []).append(e)
    for pax in PAX_STATES:
        if pax in quiet:
            rows.append(row(', '.join(link(e) for e in quiet[pax]), {}, pax))
    return ('<ul class="legend">\n'
            '<li>%s installs today</li>\n<li>%s a recipe is written and not published yet</li>\n'
            '<li>%s not offered</li>\n</ul>\n'
            '<div class="scroll" role="region" aria-labelledby="where-cap" tabindex="0">\n'
            '<table class="channels">\n<caption id="where-cap">Install channels by project</caption>\n'
            '<thead><tr><th scope="col">Project</th>%s<th scope="col">PAX</th></tr></thead>\n'
            '<tbody>\n%s\n</tbody>\n</table>\n</div>'
            % (state('Available'), state('Prepared'), state('None'),
               ''.join('<th scope="col">%s</th>' % E(w) for w in CHANNELS), '\n'.join(rows)))


def fill_install(entries, dist):
    """Put the table in DIST/install/index.html at its one marker."""
    hub = Path(dist) / 'install' / 'index.html'
    text = hub.read_text()
    if text.count(INSTALL_MARK) != 1:
        raise ValueError('install/index.html carries %d channel marks, needs 1' % text.count(INSTALL_MARK))
    hub.write_text(text.replace(INSTALL_MARK, install_table(entries), 1))
    hub.chmod(0o644)


def render(registry):
    entries, listed = registry['entries'], registry.get('listed', [])
    out = {'index.html': index(entries, listed),
           'index.json': json.dumps({'entries': entries, 'listed': listed}, indent=1, ensure_ascii=False,
                                    sort_keys=True) + '\n'}
    for e in entries:
        out['%s/index.html' % e['repo']] = project(e, entries)
    return out


def write(outputs, base):
    for name, text in outputs.items():
        target = base / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)
        target.chmod(0o644)


def check(registry_path, dist, out=print):
    findings = []
    # The renderer's own source, above this check: it may read no clock.
    source = Path(__file__).read_text().split('\ndef check(')[0]
    for pattern in (r'^\s*(?:import|from)\s+(?:time|datetime|calendar)\b', r'\btime\.(?:time|strftime|gmtime|localtime|monotonic)',
                    r'\bdatetime\b', r'\bdate\.today\b'):
        if re.search(pattern, source, re.M):
            findings.append(('scripts/render-projects.py', 'reads a clock (%s)' % pattern))
    try:
        registry = json.loads(Path(registry_path).read_text())
    except (OSError, ValueError) as err:
        out('FAIL registry-render %s: cannot be read as JSON: %s' % (registry_path, err))
        out('registry-render: no registry, nothing rendered')
        return 1
    with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
        write(render(registry), Path(a))
        write(render(json.loads(Path(registry_path).read_text())), Path(b))
        files_a = {str(p.relative_to(a)): p.read_bytes() for p in Path(a).rglob('*') if p.is_file()}
        files_b = {str(p.relative_to(b)): p.read_bytes() for p in Path(b).rglob('*') if p.is_file()}
        for f in sorted(set(files_a) | set(files_b)):
            if files_a.get(f) != files_b.get(f):
                findings.append(('projects/' + f, 'two renders of one registry differ'))
        served = Path(dist) / 'projects'
        want = sorted(str(p.relative_to(a)) for p in Path(a).rglob('*') if p.is_file())
        have = sorted(str(p.relative_to(served)) for p in served.rglob('*') if p.is_file()) if served.is_dir() else []
        for f in sorted(set(want) - set(have)):
            findings.append(('projects/' + f, 'the build serves no such file'))
        for f in sorted(set(have) - set(want)):
            findings.append(('projects/' + f, 'served, but the registry renders no such file'))
        for f in sorted(set(want) & set(have)):
            if (served / f).read_bytes() != (Path(a) / f).read_bytes():
                findings.append(('projects/' + f, 'differs from a render of the registry'))
    hub = Path(dist) / 'install' / 'index.html'
    if hub.is_file():
        text = hub.read_text()
        if INSTALL_MARK in text:
            findings.append(('install/index.html', 'still carries the channel mark; the table was not put in'))
        elif text.count(install_table(registry['entries'])) != 1:
            findings.append(('install/index.html', 'does not carry the registry\'s channels table exactly once'))
    registry_check = _load('check_registry', 'scripts/check-registry.py')
    index = served / 'index.json'
    if index.is_file():
        schema = json.loads((ROOT / 'data/projects.schema.json').read_text())
        findings += [('projects/index.json ' + w, why) for w, why in
                     registry_check.validate(json.loads(index.read_text()), schema, 'served')]
    for where, why in findings:
        out('FAIL registry-render %s: %s' % (where, why))
    out('registry-render: %d entries rendered twice, %d file(s) compared with the build, %d finding(s)'
        % (len(registry['entries']), len(want), len(findings)))
    return 1 if findings else 0


def main(argv):
    if len(argv) not in (2, 3) or (len(argv) == 3 and argv[2] != '--check'):
        sys.exit('usage: render-projects.py REGISTRY DIST [--check]')
    if len(argv) == 3:
        return check(argv[0], argv[1])
    registry = json.loads(Path(argv[0]).read_text())
    outputs = render(registry)
    write(outputs, Path(argv[1]) / 'projects')
    fill_install(registry['entries'], argv[1])
    print('  projects: %d pages, index.json, and the install hub\'s table' % (len(outputs) - 1))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
