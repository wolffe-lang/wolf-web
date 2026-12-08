"""The project pages (registry-render): one registry, one set of bytes, and the check that holds the
build to it, over a small invented registry, so the real one is held only by the row."""
import copy
import importlib.util
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('render_projects', ROOT / 'scripts/render-projects.py')
render = importlib.util.module_from_spec(spec)
spec.loader.exec_module(render)

REGISTRY = ROOT / 'tests/fixtures/projects-sample.json'
DATA = json.loads(REGISTRY.read_text())


def check(dist):
    lines = []
    code = render.check(str(REGISTRY), str(dist), out=lines.append)
    return code, lines


class Render(unittest.TestCase):
    def test_two_renders_are_the_same_bytes(self):
        self.assertEqual(render.render(copy.deepcopy(DATA)), render.render(copy.deepcopy(DATA)))

    def test_a_page_per_entry_the_index_and_the_json(self):
        names = set(render.render(DATA))
        for e in DATA['entries']:
            self.assertIn('%s/index.html' % e['repo'], names)
        self.assertIn('index.html', names)
        self.assertIn('index.json', names)
        self.assertEqual(len(names), len(DATA['entries']) + 2)

    def test_inline_markup_is_code_and_links_only(self):
        self.assertEqual(render.inline('a <b> & `x < y` [t](https://e.org/p) [u](/install/)'),
                         'a &lt;b&gt; &amp; <code>x &lt; y</code> <a href="https://e.org/p">t</a> '
                         '<a href="/install/">u</a>')
        self.assertEqual(render.inline('[no](javascript:alert)'), '[no](javascript:alert)')

    def test_every_page_wears_the_masthead_marking_projects(self):
        for name, text in render.render(DATA).items():
            if name.endswith('.html'):
                self.assertIn('<header class="masthead">', text)
                self.assertIn('href="/projects/" aria-current="page"', text)

    def test_the_check_holds_the_build_to_the_render(self):
        with tempfile.TemporaryDirectory() as d:
            render.write(render.render(DATA), Path(d, 'projects'))
            code, out = check(d)
            self.assertEqual(code, 0, out)
            page = Path(d, 'projects', DATA['entries'][0]['repo'], 'index.html')
            page.write_text(page.read_text().replace('</main>', '<p>edited</p></main>'))
            Path(d, 'projects', 'stray.html').write_text('x')
            (Path(d, 'projects') / DATA['entries'][1]['repo'] / 'index.html').unlink()
            code, out = check(d)
            self.assertEqual(code, 1)
            self.assertIn('FAIL registry-render projects/%s/index.html: differs from a render of the registry'
                          % DATA['entries'][0]['repo'], out)
            self.assertIn('FAIL registry-render projects/stray.html: served, but the registry renders no such file',
                          out)
            self.assertIn('FAIL registry-render projects/%s/index.html: the build serves no such file'
                          % DATA['entries'][1]['repo'], out)

    def test_the_served_json_is_held_to_the_schema(self):
        with tempfile.TemporaryDirectory() as d:
            render.write(render.render(DATA), Path(d, 'projects'))
            served = Path(d, 'projects', 'index.json')
            bad = json.loads(served.read_text())
            bad['entries'][0]['status']['state'] = 'Shipped'
            served.write_text(json.dumps(bad))
            code, out = check(d)
            self.assertEqual(code, 1)
            self.assertTrue(any(line.startswith('FAIL registry-render projects/index.json served.entries[0]')
                                for line in out), out)

    def test_no_registry_is_a_named_finding(self):
        lines = []
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(render.check(str(Path(d, 'none.json')), d, out=lines.append), 1)
        self.assertTrue(lines[0].startswith('FAIL registry-render %s: cannot be read as JSON' % Path(d, 'none.json')))

    def hub(self, d):
        Path(d, 'install').mkdir(parents=True, exist_ok=True)
        Path(d, 'install', 'index.html').write_text('<main>\n<!-- channels -->\n</main>\n')

    def test_main_writes_the_pages_and_the_hub_table(self):
        with tempfile.TemporaryDirectory() as d, redirect_stdout(io.StringIO()):
            self.hub(d)
            self.assertEqual(render.main([str(REGISTRY), d]), 0)
            self.assertTrue(Path(d, 'projects', 'index.json').is_file())
            hub = Path(d, 'install', 'index.html').read_text()
            self.assertNotIn('<!-- channels -->', hub)
            for e in DATA['entries']:
                self.assertIn('<a href="/projects/%s/">%s</a>' % (e['repo'], e['name']), hub)
            self.assertEqual(check(d)[0], 0)

    def test_the_check_holds_the_hub_table(self):
        with tempfile.TemporaryDirectory() as d, redirect_stdout(io.StringIO()):
            self.hub(d)
            render.write(render.render(DATA), Path(d, 'projects'))
            code, out = check(d)
            self.assertEqual(code, 1)
            self.assertIn('FAIL registry-render install/index.html: still carries the channel mark; '
                          'the table was not put in', out)
            render.fill_install(DATA['entries'], d)
            hub = Path(d, 'install', 'index.html')
            hub.write_text(hub.read_text().replace('Prepared', 'Ready'))
            code, out = check(d)
            self.assertIn("FAIL registry-render install/index.html: does not carry the registry's channels "
                          "table exactly once", out)

    def test_a_hub_without_its_mark_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, 'install').mkdir()
            Path(d, 'install', 'index.html').write_text('<main></main>\n')
            with self.assertRaises(ValueError):
                render.fill_install(DATA['entries'], d)


if __name__ == '__main__':
    unittest.main()
