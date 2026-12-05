"""The link check's fragments: an #id must land on an element with that id."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/check-links.py'

PAGES = {
    'a.html': '<h2 id="here">x</h2><a name="old">y</a>'
              '<a href="#here">1</a><a href="#old">2</a><a href="b.html#there">3</a>'
              '<a href="sub/#deep">4</a><a href="notes.md#anything">5</a>'
              '<a href="#%E2%9C%93">6</a>',
    'b.html': '<p id="there">z</p>',
    'sub/index.html': '<section id="deep"></section>',
    'notes.md': '# notes\n',
    'tick.html': '',
}


def run(extra):
    with tempfile.TemporaryDirectory() as d:
        pages = dict(PAGES)
        pages['a.html'] = pages['a.html'].replace('<h2 id="here">', '<h2 id="✓"></h2><h2 id="here">')
        pages.update(extra)
        for name, text in pages.items():
            path = Path(d, name)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        done = subprocess.run([sys.executable, str(SCRIPT), d], capture_output=True, text=True)
        return done.returncode, done.stdout


class Fragments(unittest.TestCase):
    def test_every_fragment_that_lands_passes(self):
        code, out = run({})
        self.assertEqual(code, 0, out)

    def test_a_missing_id_on_the_same_page_fails(self):
        code, out = run({'c.html': '<a href="#nowhere">x</a>'})
        self.assertEqual(code, 1)
        self.assertIn('c.html -> #nowhere (no such id on the page)', out)

    def test_a_missing_id_on_another_page_fails(self):
        code, out = run({'c.html': '<a href="b.html#elsewhere">x</a>'})
        self.assertEqual(code, 1)
        self.assertIn('c.html -> b.html#elsewhere (no such id on the target)', out)

    def test_a_directory_lands_on_its_index(self):
        code, out = run({'c.html': '<a href="sub/#shallow">x</a>'})
        self.assertEqual(code, 1)
        self.assertIn('sub/#shallow (no such id on the target)', out)


if __name__ == '__main__':
    unittest.main()
