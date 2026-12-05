"""The contrast check: its arithmetic, its parsing, and its floors."""
import contextlib
import importlib.util
import io
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    'check_contrast', Path(__file__).resolve().parents[1] / 'scripts/check-contrast.py')
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)

SHEET = Path(__file__).resolve().parents[1] / 'site/shared.css'


def sheet(muted_dark='#aaa398'):
    """The shared block with the dark --muted token replaced."""
    css = SHEET.read_text()
    light, dark = check.tokens(css)
    head, sep, tail = css.partition('@media (prefers-color-scheme: dark)')
    return head + sep + tail.replace('--muted: %s;' % dark['muted'], '--muted: %s;' % muted_dark, 1)


class Contrast(unittest.TestCase):
    def test_black_on_white_is_twenty_one(self):
        self.assertAlmostEqual(check.ratio('#000000', '#ffffff'), 21.0, places=6)
        self.assertAlmostEqual(check.ratio('#fff', '#000'), 21.0, places=6)
        self.assertAlmostEqual(check.ratio('#777777', '#777777'), 1.0, places=6)

    def test_both_themes_are_read(self):
        light, dark = check.tokens(SHEET.read_text())
        for token in ('ink', 'paper', 'muted', 'link', 'code', 'edge', 'ok', 'warn', 'bad'):
            self.assertIn(token, light)
            self.assertIn(token, dark)
        self.assertNotEqual(light['paper'], dark['paper'])

    def test_the_site_palette_holds(self):
        lines = []
        self.assertEqual(check.check(SHEET.read_text(), lines.append), 0, '\n'.join(lines))

    def test_a_weak_token_fails_by_theme_and_pair(self):
        lines = []
        self.assertEqual(check.check(sheet('#4a4a4a'), lines.append), 1)
        failures = [l for l in lines if l.startswith('::error::')]
        self.assertTrue(failures)
        self.assertTrue(all('dark --muted' in l for l in failures), failures)

    def test_a_missing_sheet_is_not_a_pass(self):
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            code = check.main(['check-contrast.py', str(SHEET.with_name('absent.css'))])
        self.assertEqual(code, 2)
        self.assertIn('is missing, so no token is measured', said.getvalue())

    def test_a_missing_token_is_not_a_pass(self):
        css = SHEET.read_text().replace('--ok:', '--gone:')
        lines = []
        self.assertEqual(check.check(css, lines.append), 2)


if __name__ == '__main__':
    unittest.main()
