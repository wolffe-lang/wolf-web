"""The masthead stamp and its row: one partial, one mark per page, one hashed stylesheet."""
import importlib.util
import tempfile
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


chrome = load('site_chrome', 'scripts/site_chrome.py')
row = load('check_masthead', 'scripts/check-masthead.py')

PAGE = ('<!doctype html>\n<html lang="en">\n<head>\n<title>t</title>\n'
        '<link rel="stylesheet" href="/style.css">\n</head>\n<body>\n'
        '<a class="skip" href="#main">Skip to content</a>\n<!-- masthead -->\n'
        '<main id="main"><p>%s</p></main>\n'
        '<footer class="site"><div class="inner">\n<!-- footer -->\n</div></footer>\n'
        '</body>\n</html>\n')
PATHS = ['index.html', '404.html', 'install/index.html', 'std/index.html',
         'std/net/index.html', 'changelog/wolf/index.html', 'book/index.html']


class Site:
    """A small dist/ with one page per kind of path, stamped as build.sh does."""

    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dist = Path(self.tmp.name)
        for rel in PATHS:
            page = self.dist / rel
            page.parent.mkdir(parents=True, exist_ok=True)
            page.write_text(PAGE % rel)
        # The book and the compiler's wolf doc sample keep their own themes.
        (self.dist / 'book/index.html').write_text('<!doctype html><title>book</title>\n')
        (self.dist / 'docs/api').mkdir(parents=True)
        (self.dist / 'docs/api/index.html').write_text('<!doctype html><title>api</title>\n')
        chrome.stamp(self.dist, out=lambda line: None)

    def edit(self, rel, old, new):
        page = self.dist / rel
        text = page.read_text()
        assert old in text, (rel, old)
        page.write_text(text.replace(old, new, 1))

    def run(self):
        lines = []
        return row.check(self.dist, lines.append), lines


class Mapping(unittest.TestCase):
    def test_each_kind_of_path_marks_its_entry(self):
        self.assertEqual(chrome.current_href('index.html'), '/')
        self.assertIsNone(chrome.current_href('404.html'))
        self.assertEqual(chrome.current_href('install/index.html'), '/install/')
        self.assertEqual(chrome.current_href('install/wolf/index.html'), '/install/')
        self.assertEqual(chrome.current_href('language/index.html'), '/language/')
        self.assertIsNone(chrome.current_href('std/index.html'))
        self.assertIsNone(chrome.current_href('std/net/index.html'))
        self.assertIsNone(chrome.current_href('changelog/site/index.html'))
        self.assertIsNone(chrome.current_href('about/index.html'))

    def test_the_mark_lands_once_on_its_entry(self):
        home = chrome.masthead('/')
        self.assertEqual(home.count(chrome.CURRENT), 1)
        self.assertIn('class="brand" href="/"' + chrome.CURRENT, home)
        install = chrome.masthead('/install/')
        self.assertIn('href="/install/"' + chrome.CURRENT, install)
        self.assertEqual(install.replace(chrome.CURRENT, ''), chrome.partial('_masthead.html'))
        self.assertEqual(chrome.masthead(None), chrome.partial('_masthead.html'))

    def test_a_page_with_no_entry_is_refused(self):
        with self.assertRaises(ValueError):
            chrome.masthead('/nowhere/')

    def test_the_seven_entries_in_order(self):
        partial = chrome.partial('_masthead.html')
        hrefs = re.findall(r'<li><a href="([^"]+)">', partial)
        self.assertEqual(hrefs, ['/language/', '/pax/', '/projects/', 'https://pkg.lupp.us/packages/',
                                 '/install/', '/docs/', '/play/'])
        self.assertEqual(partial.count('class="brand" href="/"'), 1)

    def test_every_destination_of_the_old_nav_is_one_hop_away(self):
        partial = chrome.partial('_masthead.html')
        docs = (ROOT / 'site/docs/index.html').read_text()
        for href in ('/', '/install/', '/play/', '/reading/', '/std/', '/docs/', '/spec/', '/changelog/'):
            self.assertTrue('href="%s"' % href in partial or 'href="%s"' % href in docs, href)


class Stylesheet(unittest.TestCase):
    def test_the_shared_block_goes_in_byte_for_byte(self):
        css = chrome.stylesheet()
        shared = (ROOT / 'site/shared.css').read_text()
        self.assertNotIn(chrome.STYLE_INCLUDE, css)
        self.assertIsNotNone(chrome.shared_block(shared))
        self.assertEqual(chrome.shared_block(css), chrome.shared_block(shared))

    def test_the_reference_carries_the_content_hash(self):
        self.assertRegex(chrome.style_href(), r'^/style\.css\?v=[0-9a-f]{12}$')
        self.assertNotEqual(chrome.style_href('a'), chrome.style_href('b'))


class Row(unittest.TestCase):
    def setUp(self):
        self.site = Site()

    def tearDown(self):
        self.site.tmp.cleanup()

    def test_a_stamped_site_holds(self):
        code, lines = self.site.run()
        self.assertEqual(code, 0, '\n'.join(lines))
        self.assertIn('masthead-identical: 6 pages outside /book/ and /docs/api/, 0 finding(s)', lines)
        self.assertEqual((self.site.dist / '404.html').read_text().count('aria-current'), 0)

    def assertFinding(self, rel, words):
        code, lines = self.site.run()
        self.assertEqual(code, 1, '\n'.join(lines))
        failing = [l for l in lines if l.startswith('FAIL ')]
        self.assertTrue(failing)
        self.assertTrue(all(l.startswith('FAIL masthead-identical %s: ' % rel) for l in failing), failing)
        self.assertTrue(any(words in l for l in failing), failing)

    def test_an_edited_copy_reds_by_page_and_line(self):
        self.site.edit('install/index.html', '>Docs<', '>Documents<')
        self.assertFinding('install/index.html', 'differs from site/_masthead.html at its line')

    def test_a_missing_masthead_reds(self):
        page = self.site.dist / 'docs/index.html'
        page.write_text(PAGE.replace('<!-- masthead -->\n', '') % 'docs')
        chrome.stamp(self.site.dist, out=lambda line: None)
        self.assertFinding('docs/index.html', 'carries 0 masthead blocks')

    def test_a_second_mark_reds(self):
        self.site.edit('install/index.html', 'href="/docs/"', 'href="/docs/"' + chrome.CURRENT)
        self.assertFinding('install/index.html', 'marks 2 masthead entries')

    def test_a_mark_where_the_section_has_no_entry_reds(self):
        self.site.edit('std/net/index.html', 'href="/docs/"', 'href="/docs/"' + chrome.CURRENT)
        self.assertFinding('std/net/index.html', 'marks 1 masthead entries; this page marks none')

    def test_the_wrong_entry_reds(self):
        self.site.edit('install/index.html', 'href="/install/"' + chrome.CURRENT, 'href="/install/"')
        self.site.edit('install/index.html', 'href="/docs/"', 'href="/docs/"' + chrome.CURRENT)
        self.assertFinding('install/index.html', 'marks the wrong entry')

    def test_a_mark_on_the_not_found_page_reds(self):
        self.site.edit('404.html', 'class="brand" href="/"', 'class="brand" href="/"' + chrome.CURRENT)
        self.assertFinding('404.html', 'this page marks none')

    def test_an_aria_current_outside_the_masthead_reds(self):
        self.site.edit('install/index.html', '<p>install', '<p aria-current="step">install')
        self.assertFinding('install/index.html', 'outside the masthead')

    def test_a_missing_footer_line_reds(self):
        self.site.edit('index.html', 'What this build serves', 'What this serves')
        self.assertFinding('index.html', 'shared footer line 0 times')

    def test_a_stale_stylesheet_hash_reds(self):
        self.site.edit('std/index.html', '/style.css?v=', '/style.css?v=0')
        self.assertFinding('std/index.html', 'needs exactly /style.css?v=')

    def test_a_served_sheet_without_the_shared_block_reds(self):
        sheet = self.site.dist / 'style.css'
        sheet.write_text(sheet.read_text().replace('--ink: #', '--ink:#', 1))
        code, lines = self.site.run()
        self.assertEqual(code, 1)
        self.assertTrue(any(l.startswith('FAIL masthead-identical style.css: ') for l in lines), lines)


if __name__ == '__main__':
    unittest.main()
