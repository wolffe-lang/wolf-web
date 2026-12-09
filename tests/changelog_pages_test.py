"""The changelogs, a page per release: render-changelog.py's split and names, and the row that holds every
release heading of a source to one page and one index entry, and every changelog file to 150 KB."""
import importlib.util
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


render = load('render_changelog', 'scripts/render-changelog.py')
pages = load('check_changelog_pages', 'scripts/check-changelog-pages.py')

SOURCE = """# Changelog

Every release of the example, newest first.

## 0.2.1 — 2026-02-01

### Changed

- the second release
  with a continued line

```
## 0.0.9 — a heading inside a fence is code, not a release
```

## 0.2.0 — 2026-01-15

### Changed

- the first release with **strong** and `code`

## 0.2.0 — 2026-01-02

A heading repeated: its page is numbered.
"""

DATED = """# Changelog

## qq58, the book at 0.2.21 — 2026-10-03 — chapter six runs everywhere

Text.

## qq27 — 2026-09-03 — the scalar table grows

Text.

## The site takes the pairing — 2026-09-09

Text.
"""


def write(source, out, name='example'):
    with tempfile.NamedTemporaryFile('w', suffix='.md', delete=False) as f:
        f.write(source)
    r = subprocess.run([sys.executable, str(ROOT / 'scripts/render-changelog.py'), name, 'A sub line.', f.name,
                        'https://github.com/example/example', 'abc1234', str(out)],
                       capture_output=True, text=True)
    Path(f.name).unlink()
    return r


class Names(unittest.TestCase):
    def test_a_version_heading_names_its_page_by_the_version(self):
        self.assertEqual(render.page_name('0.2.45 — 2026-12-05'), '0.2.45')

    def test_a_dated_heading_is_named_from_its_date_and_its_text(self):
        self.assertEqual(render.page_name('The site takes the pairing — 2026-09-09'),
                         '2026-09-09-the-site-takes-the-pairing')

    def test_a_leading_work_tag_is_no_part_of_a_name_or_a_label(self):
        heading = 'qq58, the book at 0.2.21 — 2026-10-03 — chapter six runs everywhere'
        self.assertEqual(render.page_name(heading), '2026-10-03-the-book-at-0-2-21-chapter-six-runs-everywhere')
        self.assertEqual(render.label(heading), 'the book at 0.2.21 — 2026-10-03 — chapter six runs everywhere')
        self.assertEqual(render.page_name('qq27 — 2026-09-03 — the scalar table grows'),
                         '2026-09-03-the-scalar-table-grows')

    def test_a_long_name_is_cut_at_a_word(self):
        name = render.page_name('The site reads a directory through one buffer and makes exact file calls — 2026-12-08')
        words = 'the-site-reads-a-directory-through-one-buffer-and-makes-exact-file-calls'
        self.assertTrue(name.startswith('2026-12-08-the-site-reads-'), name)
        self.assertLessEqual(len(name) - len('2026-12-08-'), 60)
        self.assertFalse(name.endswith('-'), name)
        self.assertTrue(words.startswith(name[len('2026-12-08-'):]), name)
        self.assertEqual(words[len(name) - len('2026-12-08-')], '-', 'cut at a word: %s' % name)

    def test_an_aside_in_parentheses_is_no_part_of_a_name_or_a_label(self):
        heading = 'The parts shipping — 2026-08-09 → 08-12 (qq01–qq10, rr01)'
        self.assertEqual(render.label(heading), 'The parts shipping — 2026-08-09 → 08-12')
        self.assertEqual(render.page_name(heading), '2026-08-09-the-parts-shipping-08-12')
        self.assertEqual(render.page_name('The site at 0.2.45 (one buffer, exact calls) — 2026-12-08'),
                         '2026-12-08-the-site-at-0-2-45')

    def test_a_repeated_name_is_numbered(self):
        self.assertEqual(render.page_names(['0.2.0 — 2026-01-15', '0.2.0 — 2026-01-02', '0.2.0 — 2025-12-30']),
                         ['0.2.0', '0.2.0-2', '0.2.0-3'])


class Split(unittest.TestCase):
    def test_every_release_is_a_page_and_an_index_entry_in_order(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d, 'changelog', 'example')
            r = write(SOURCE, out)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(sorted(p.name for p in out.iterdir() if p.is_dir()), ['0.2.0', '0.2.0-2', '0.2.1'])
            index = (out / 'index.html').read_text()
            hrefs = re.findall(r'<li id="[^"]+"><a href="/changelog/example/([^"]+)/">', index)
            self.assertEqual(hrefs, ['0.2.1', '0.2.0', '0.2.0-2'])
            self.assertIn('Every release of the example, newest first.', index)
            page = (out / '0.2.1' / 'index.html').read_text()
            self.assertIn('the second release with a continued line', page)
            self.assertIn('## 0.0.9 — a heading inside a fence is code, not a release', page)
            self.assertNotIn('the first release', page)
            self.assertIn('href="/changelog/example/"', page)
            self.assertIn('href="/changelog/example/0.2.0/"', page)

    def test_the_index_keeps_the_ids_the_single_page_gave_each_release(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d, 'changelog', 'example')
            self.assertEqual(write(SOURCE, out).returncode, 0)
            ids = re.findall(r'<li id="([^"]+)">', (out / 'index.html').read_text())
            # the single page slugged every heading in order: the two "Changed" took changed, changed-2
            self.assertEqual(ids, ['0-2-1-2026-02-01', '0-2-0-2026-01-15', '0-2-0-2026-01-02'])
            self.assertIn('<h2 id="0-2-0-2026-01-15">', (out / '0.2.0' / 'index.html').read_text())

    def test_a_dated_changelog_names_its_pages_from_date_and_text(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d, 'changelog', 'dated')
            self.assertEqual(write(DATED, out, 'dated').returncode, 0)
            self.assertEqual(sorted(p.name for p in out.iterdir() if p.is_dir()),
                             ['2026-09-03-the-scalar-table-grows', '2026-09-09-the-site-takes-the-pairing',
                              '2026-10-03-the-book-at-0-2-21-chapter-six-runs-everywhere'])
            self.assertNotIn('qq58', re.sub(r'<h2[^>]*>.*?</h2>', '', (out / 'index.html').read_text()))

    def test_an_absent_changelog_says_so_and_writes_no_release_page(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d, 'changelog', 'none')
            r = subprocess.run([sys.executable, str(ROOT / 'scripts/render-changelog.py'), 'none', 'Sub.',
                                str(Path(d, 'missing.md')), 'https://github.com/example/none', 'abc1234', str(out)],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn('does not carry a <code>CHANGELOG.md</code> yet', (out / 'index.html').read_text())
            self.assertEqual([p for p in out.iterdir() if p.is_dir()], [])


class Row(unittest.TestCase):
    def rendered(self, d):
        dist = Path(d, 'dist')
        src = Path(d, 'CHANGELOG.md')
        src.write_text(SOURCE)
        self.assertEqual(write(SOURCE, dist / 'changelog' / 'example').returncode, 0)
        return dist, src

    def test_a_fresh_render_is_green(self):
        with tempfile.TemporaryDirectory() as d:
            dist, src = self.rendered(d)
            self.assertEqual(pages.check(dist, [('example', src)]), [])

    def test_the_heading_lines_are_read_outside_fences(self):
        self.assertEqual([n for n, _ in pages.headings(SOURCE)], [5, 16, 22])

    def test_a_dropped_release_is_named_by_its_source_line(self):
        with tempfile.TemporaryDirectory() as d:
            dist, src = self.rendered(d)
            out = dist / 'changelog' / 'example'
            for f in (out / '0.2.0').iterdir():
                f.unlink()
            (out / '0.2.0').rmdir()
            index = out / 'index.html'
            index.write_text(re.sub(r'<li id="0-2-0-2026-01-15">.*?</li>\n?', '', index.read_text()))
            found = pages.check(dist, [('example', src)])
            self.assertIn('example: the release heading at CHANGELOG.md line 16 has no page', found)
            self.assertIn('example: the release heading at CHANGELOG.md line 16 has no index entry', found)

    def test_a_page_no_heading_asked_for_is_named(self):
        with tempfile.TemporaryDirectory() as d:
            dist, src = self.rendered(d)
            extra = dist / 'changelog' / 'example' / 'stray'
            extra.mkdir()
            (extra / 'index.html').write_text('<h2 id="x">stray</h2>')
            self.assertIn('example: changelog/example/stray/ answers no release heading', pages.check(dist, [('example', src)]))

    def test_a_file_over_the_limit_is_named_with_its_size(self):
        with tempfile.TemporaryDirectory() as d:
            dist, src = self.rendered(d)
            big = dist / 'changelog' / 'example' / '0.2.1' / 'index.html'
            big.write_text(big.read_text() + 'x' * pages.LIMIT)
            found = pages.check(dist, [('example', src)])
            self.assertTrue([f for f in found if f.startswith('size: changelog/example/0.2.1/index.html is ')], found)

    def test_the_limit_is_150_kb(self):
        self.assertEqual(pages.LIMIT, 150 * 1024)


if __name__ == '__main__':
    unittest.main()
