"""The shared lock: the package site vendors site/shared.css and site/_masthead.html byte for byte, so a change to
either must move its line in scripts/shared-lock.txt in the same change, where the re-vendoring is asked for."""
import hashlib
import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('check_shared_lock', ROOT / 'scripts/check-shared-lock.py')
lock = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lock)

BLOCK = b'/* shared: begin */\n:root { --ink: #1a1a1a; }\n/* shared: end */\n'
MAST = b'<header class="masthead"><a class="brand" href="/">wolffe-lang</a></header>\n'


def digest(data):
    return hashlib.sha256(data).hexdigest()


def tree(d, block=BLOCK, mast=MAST, lines=None):
    root = Path(d)
    (root / 'site').mkdir()
    (root / 'scripts').mkdir()
    (root / 'site/shared.css').write_bytes(block)
    (root / 'site/_masthead.html').write_bytes(mast)
    if lines is None:
        lines = ['sha256 %s site/shared.css' % digest(BLOCK), 'sha256 %s site/_masthead.html' % digest(MAST)]
    (root / 'scripts/shared-lock.txt').write_text('# a comment\n\n' + '\n'.join(lines) + '\n')
    return root


class Lock(unittest.TestCase):
    def test_the_repository_matches_its_lock(self):
        self.assertEqual(lock.check(ROOT), [])

    def test_the_lock_names_exactly_the_two_vendored_files(self):
        self.assertEqual(sorted(p for _, p in lock.read(ROOT / 'scripts/shared-lock.txt')),
                         ['site/_masthead.html', 'site/shared.css'])

    def test_a_matching_tree_is_green(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(lock.check(tree(d)), [])

    def test_a_changed_block_is_named_with_both_digests(self):
        with tempfile.TemporaryDirectory() as d:
            changed = BLOCK.replace(b'#1a1a1a', b'#1a1a1b')
            found = lock.check(tree(d, block=changed))
            self.assertEqual(len(found), 1, found)
            self.assertIn('site/shared.css is sha256 %s; the lock says %s' % (digest(changed), digest(BLOCK)), found[0])
            self.assertIn('docs/site-shared.css', found[0])

    def test_a_changed_masthead_is_named(self):
        with tempfile.TemporaryDirectory() as d:
            found = lock.check(tree(d, mast=MAST.replace(b'wolffe-lang', b'wolffe')))
            self.assertEqual(len(found), 1, found)
            self.assertTrue(found[0].startswith('site/_masthead.html is sha256 '), found)
            self.assertIn('docs/site-masthead.html', found[0])

    def test_a_vendored_file_without_a_line_is_named(self):
        with tempfile.TemporaryDirectory() as d:
            found = lock.check(tree(d, lines=['sha256 %s site/shared.css' % digest(BLOCK)]))
            self.assertEqual(found, ['site/_masthead.html has no line in scripts/shared-lock.txt'])

    def test_a_listed_file_that_is_gone_is_named(self):
        with tempfile.TemporaryDirectory() as d:
            root = tree(d)
            (root / 'site/_masthead.html').unlink()
            self.assertEqual(lock.check(root), ['site/_masthead.html is listed in scripts/shared-lock.txt and missing'])

    def test_a_malformed_line_refuses_with_status_2(self):
        with tempfile.TemporaryDirectory() as d:
            root = tree(d, lines=['sha256 %s site/shared.css' % digest(BLOCK), 'md5 abc site/_masthead.html'])
            r = subprocess.run([sys.executable, str(ROOT / 'scripts/check-shared-lock.py'), '--root', str(root)],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
            self.assertIn('scripts/shared-lock.txt line 4', r.stdout + r.stderr)

    def test_the_command_is_red_on_a_finding_and_green_on_none(self):
        with tempfile.TemporaryDirectory() as d:
            root = tree(d)
            r = subprocess.run([sys.executable, str(ROOT / 'scripts/check-shared-lock.py'), '--root', str(root)],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            (root / 'site/shared.css').write_bytes(BLOCK + b'\n')
            r = subprocess.run([sys.executable, str(ROOT / 'scripts/check-shared-lock.py'), '--root', str(root)],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)


if __name__ == '__main__':
    unittest.main()
