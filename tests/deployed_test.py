"""deployed-equals-checked over directories: a staged release held to the checked build."""
import importlib.util
import tempfile
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    'check_deployed', Path(__file__).resolve().parents[1] / 'scripts/check-deployed.py')
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)


class Deployed(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.checked, self.served = base / 'checked', base / 'served'
        for root in (self.checked, self.served):
            (root / 'reading').mkdir(parents=True)
            (root / 'index.html').write_text('<p>wolf</p>\n')
            (root / 'reading/index.html').write_text('<p>6.2 MB</p>\n')
            (root / 'version.json').write_text('{"built": "a"}\n')

    def tearDown(self):
        self.tmp.cleanup()

    def run_check(self):
        lines = []
        return check.check(str(self.served), str(self.checked), lines.append), lines

    def test_the_same_tree_holds(self):
        code, lines = self.run_check()
        self.assertEqual(code, 0, lines)
        self.assertIn('3 files of the checked build compared', lines[-1])

    def test_another_build_reds_by_path(self):
        (self.served / 'reading/index.html').write_text('<p>6.4 MB</p>\n')
        (self.served / 'version.json').write_text('{"built": "b"}\n')
        code, lines = self.run_check()
        self.assertEqual(code, 1)
        failing = [l for l in lines if l.startswith('FAIL ')]
        self.assertEqual([l.split(':')[0] for l in failing],
                         ['FAIL deployed-equals-checked reading/index.html', 'FAIL deployed-equals-checked version.json'])

    def test_a_missing_file_and_an_extra_one_red(self):
        (self.served / 'index.html').unlink()
        (self.served / 'stale.html').write_text('old\n')
        code, lines = self.run_check()
        self.assertEqual(code, 1)
        self.assertTrue(any('index.html: not served' in l for l in lines), lines)
        self.assertTrue(any('stale.html: served, but not in the checked build' in l for l in lines), lines)

    def test_no_served_tree_is_not_a_pass(self):
        lines = []
        self.assertEqual(check.check(str(self.served / 'absent'), str(self.checked), lines.append), 2)


if __name__ == '__main__':
    unittest.main()
