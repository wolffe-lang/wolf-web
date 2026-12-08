"""pax-anchor: /pax/ prints the root key from the pinned copy of paxage's trust anchor, and nothing else."""
import importlib.util
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('pax_anchor', ROOT / 'scripts/pax-anchor.py')
anchor = importlib.util.module_from_spec(spec)
spec.loader.exec_module(anchor)


class PaxAnchor(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dist = Path(self.tmp.name)
        (self.dist / 'pax').mkdir()
        shutil.copy(ROOT / 'site/pax/index.html', self.dist / 'pax/index.html')
        self.lines = []

    def tearDown(self):
        self.tmp.cleanup()

    def test_the_blob_id_is_gits(self):
        data = (ROOT / 'data/pax/TRUST-ANCHOR.md').read_bytes()
        git = subprocess.run(['git', 'hash-object', '--stdin'], input=data, capture_output=True, check=True)
        self.assertEqual(anchor.blob_id(data), git.stdout.decode().strip())

    def test_the_copy_states_a_whole_identity(self):
        stated, missing = anchor.facts((ROOT / 'data/pax/TRUST-ANCHOR.md').read_text())
        self.assertEqual(missing, [])
        self.assertRegex(stated['sha256'], r'^[0-9a-f]{64}$')
        self.assertTrue(stated['keys'])

    def test_stamped_then_held(self):
        self.assertEqual(anchor.check(self.dist, self.lines.append), 1)
        self.assertIn('FAIL pax-anchor pax/index.html: __PAX_ROOT_SHA256__ was not stamped', self.lines)
        self.assertEqual(anchor.stamp(self.dist, self.lines.append), 0)
        self.lines.clear()
        self.assertEqual(anchor.check(self.dist, self.lines.append), 0, self.lines)

    def test_a_page_missing_a_key_reds(self):
        anchor.stamp(self.dist, self.lines.append)
        page = self.dist / 'pax/index.html'
        stated, _ = anchor.facts((ROOT / 'data/pax/TRUST-ANCHOR.md').read_text())
        page.write_text(page.read_text().replace(stated['keys'][-1], ''))
        self.assertEqual(anchor.check(self.dist, self.lines.append), 1)
        self.assertIn('FAIL pax-anchor pax/index.html: lacks the root-role key ID %s' % stated['keys'][-1][:12],
                      self.lines)

    def test_an_edited_copy_is_refused(self):
        edited = Path(self.tmp.name, 'TRUST-ANCHOR.md')
        text = (ROOT / 'data/pax/TRUST-ANCHOR.md').read_text()
        stated, _ = anchor.facts(text)
        flipped = stated['sha256'][:-1] + ('0' if stated['sha256'][-1] != '0' else '1')
        edited.write_text(text.replace(stated['sha256'], flipped))
        saved = anchor.COPY
        anchor.COPY = edited
        try:
            self.assertEqual(anchor.stamp(self.dist, self.lines.append), 1)
            self.assertTrue(self.lines[0].startswith('FAIL pax-anchor data/pax/TRUST-ANCHOR.md: its blob id is'))
        finally:
            anchor.COPY = saved


if __name__ == '__main__':
    unittest.main()
