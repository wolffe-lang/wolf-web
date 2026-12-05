"""The tracked-text check: every tracked file, .github/ included, and its fixtures."""
import importlib.util
import subprocess
import tempfile
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    'check_tracked_text', Path(__file__).resolve().parents[1] / 'scripts/check-tracked-text.py')
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)

# Hits are assembled at run time, so this file holds none of them itself.
RULING = 'as Ruling #' + '37 says'
KEEPER = 'the ' + 'maintainer did'
PLANNING = 'see sprint' + 's/x.md'
WORD = 'zq-example-' + 'host'
LANE = 'qz' + '123'
LIST = 'word:%s\nlane:qz\n' % WORD


def run(files, listed=None, fixtures=None, gitlink=False):
    """Exit status and output lines of the check over a fresh repository of FILES."""
    with tempfile.TemporaryDirectory() as d:
        root = Path(d, 'repo')
        root.mkdir()
        for name, data in files.items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(data, bytes):
                path.write_bytes(data)
            else:
                path.write_text(data)
        git = ['git', '-C', str(root)]
        subprocess.run(git[:1] + ['-c', 'init.defaultBranch=trunk', 'init', '-q', str(root)], check=True)
        subprocess.run(git + ['add', '-A'], check=True)
        if gitlink:
            subprocess.run(git + ['update-index', '--add', '--cacheinfo',
                                  '160000,' + 'a' * 40 + ',mod'], check=True)
        fixtures_path = Path(d, 'fixtures.txt')
        if fixtures is not None:
            fixtures_path.write_text(fixtures)
        environ = {} if listed is None else {'PUBLIC_TEXT_DENY': listed}
        lines = []
        code = check.check(root, fixtures_path, environ, out=lines.append)
        return code, lines


class TrackedText(unittest.TestCase):
    def test_a_clean_tree_passes_and_says_the_list_was_absent(self):
        code, out = run({'README.md': 'nothing to see\n'})
        self.assertEqual(code, 0)
        self.assertIn('SKIP tracked-text-deny reason=no-list', out)
        self.assertTrue(out[-1].startswith('tracked text: 1 files read'))

    def test_every_suffix_and_github_are_read(self):
        code, out = run({'.github/workflows/ci.yml': 'x\n# ' + RULING + '\n',
                         'scripts/a.py': '# ' + KEEPER + '\n',
                         'scripts/b.sh': PLANNING + '\n'})
        self.assertEqual(code, 1)
        self.assertIn('::error::tracked text: .github/workflows/ci.yml:2 rule=ruling-id', out)
        self.assertIn('::error::tracked text: scripts/a.py:1 rule=maintainer', out)
        self.assertIn('::error::tracked text: scripts/b.sh:1 rule=planning-path', out)

    def test_a_phrase_wrapped_across_two_lines_is_found_where_it_starts(self):
        wrapped = KEEPER.replace(' ', '\n', 1)
        code, out = run({'CHANGELOG.md': 'one\nfix for ' + wrapped + '\nthree\n'})
        self.assertEqual(code, 1)
        self.assertIn('::error::tracked text: CHANGELOG.md:2 rule=maintainer', out)
        code, out = run({'a.md': 'x\n' + PLANNING + '\n'})
        self.assertIn('::error::tracked text: a.md:2 rule=planning-path', out)

    def test_the_literal_rules_name_the_kind_and_never_the_text(self):
        code, out = run({'notes.txt': 'on %s today\nlane %s\n' % (WORD, LANE)}, LIST)
        self.assertEqual(code, 1)
        self.assertIn('::error::tracked text: notes.txt:1 rule=word', out)
        self.assertIn('::error::tracked text: notes.txt:2 rule=lane', out)
        for line in out:
            self.assertNotIn(WORD, line)
            self.assertNotIn(LANE, line)

    def test_without_the_list_the_literal_half_is_silent(self):
        code, out = run({'notes.txt': 'on %s today\n' % WORD})
        self.assertEqual(code, 0)

    def test_a_path_is_held_too_and_printed_masked(self):
        files = {'notes/%s-plan.txt' % LANE: 'fine\n', 'a/sprint' + 's/b.md': 'fine\n'}
        code, out = run(files, LIST)
        self.assertEqual(code, 1)
        self.assertIn('::error::tracked text: notes/[lane]-plan.txt rule=lane (in the path)', out)
        self.assertIn('::error::tracked text: a[planning-path]b.md rule=planning-path (in the path)', out)
        for line in out:
            self.assertNotIn(LANE, line)
        code, out = run({'notes/%s-plan.txt' % LANE: 'fine\n'})
        self.assertEqual(code, 0)
        code, out = run({'notes/%s-plan.txt' % LANE: 'fine\n'}, LIST,
                        fixtures='notes/%s-plan.txt lane 1 a fixture cannot hold a path\n' % LANE)
        self.assertEqual(code, 1)

    def test_binary_files_and_submodules_are_counted_not_read(self):
        code, out = run({'a.png': b'\x89PNG\0' + RULING.encode(), 'b.bin': b'\xff\xfe' + KEEPER.encode()},
                        gitlink=True)
        self.assertEqual(code, 0)
        self.assertTrue(out[-1].startswith('tracked text: 0 files read (2 binary and 1 submodules not read)'))

    def test_a_fixture_holds_its_exact_count(self):
        files = {'scripts/rules.py': '# ' + KEEPER + '\n# ' + KEEPER + '\n'}
        code, out = run(files, fixtures='scripts/rules.py maintainer 2 the rule names its phrase\n')
        self.assertEqual(code, 0)
        self.assertIn('2 held as fixtures', out[-1])
        code, out = run(files, fixtures='scripts/rules.py maintainer 3 the rule names its phrase\n')
        self.assertEqual(code, 1)
        self.assertIn('::error::tracked text: scripts/rules.py rule=maintainer has 2, its fixture line 3', out)
        code, out = run(files, fixtures='scripts/rules.py maintainer 1 the rule names its phrase\n')
        self.assertEqual(code, 1)

    def test_a_fixture_for_an_untracked_path_is_stale(self):
        code, out = run({'a.txt': 'fine\n'}, fixtures='gone.py maintainer 1 it was a fixture\n')
        self.assertEqual(code, 1)
        self.assertIn('::error::tracked-text fixtures: gone.py maintainer is stale; '
                      'the repository no longer tracks gone.py', out)

    def test_a_fixture_line_needs_a_kind_a_count_and_a_reason(self):
        for bad in ('a.txt maintainer 1\n', 'a.txt nonsense 1 why\n', 'a.txt maintainer 0 why\n',
                    'a.txt maintainer one why\n', 'a.txt maintainer 1 why\na.txt maintainer 1 again\n'):
            with self.assertRaises(SystemExit) as raised:
                run({'a.txt': 'fine\n'}, fixtures=bad)
            self.assertEqual(raised.exception.code, 2)


if __name__ == '__main__':
    unittest.main()
