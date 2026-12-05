"""Which std the reference may describe: the one the advertised release ships.

A release names the wolf-std commit its archive carries in the compiler's
crates/wolf_driver/STD-PIN. The reference describes that commit. The std's
own `upstream` gitlink records the compiler it was last tested against, which
is a different fact: 0.2.44 ships a std whose gitlink names 0.2.42.
"""
import importlib.util
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('std_reference', ROOT / 'scripts/std-reference.py')
ref = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ref)
spec = importlib.util.spec_from_file_location('render_std', ROOT / 'scripts/render-std.py')
renderer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(renderer)

WHO = ['-c', 'user.name=Std pin test', '-c', 'user.email=std-pin-test@example.invalid', '-c', 'commit.gpgsign=false']


def sh(cwd, *args):
    return subprocess.run(['git', '-C', str(cwd), *args], check=True, capture_output=True, text=True).stdout.strip()


def commit(repo, message, stage=True):
    if stage:
        sh(repo, 'add', '-A')
    sh(repo, *WHO, 'commit', '--quiet', '--allow-empty', '-m', message)
    return sh(repo, 'rev-parse', 'HEAD')


class Pair:
    """A compiler and a std, shaped like a release and the std it ships."""

    def __init__(self, temp, pin='shipped', std_pin_file=True):
        self.compiler, self.std = Path(temp, 'compiler'), Path(temp, 'std')
        for repo in (self.compiler, self.std):
            repo.mkdir()
            sh(repo, 'init', '--quiet')
        (self.compiler / 'CHANGELOG.md').write_text('## 0.2.2 — 2026-12-03\n\n## 0.2.1 — 2026-11-29\n')
        older = commit(self.compiler, 'the release before')
        module = self.std / 'std/prelude'
        module.mkdir(parents=True)
        (module / 'prelude.lu').write_text('//! The prelude. Stability tier: core.\n\n'
                                           '/// The same value.\npub fn id(x: int) -> int {\n    x\n}\n')
        (self.std / 'upstream').mkdir()  # an unpopulated submodule, as a fresh clone has it
        sh(self.std, 'add', 'std')
        sh(self.std, 'update-index', '--add', '--cacheinfo', '160000,%s,upstream' % older)
        shipped = commit(self.std, 'a std tested against the release before', stage=False)
        if std_pin_file:
            named = {'shipped': shipped, 'other': older}[pin]
            target = self.compiler / 'crates/wolf_driver'
            target.mkdir(parents=True)
            (target / 'STD-PIN').write_text('# the std this release ships\nwolf-std-commit = %s\n' % named)
        commit(self.compiler, 'the release, naming the std it ships')
        self.shipped = shipped


class ShippedStd(unittest.TestCase):
    def test_the_release_shape_of_0_2_44_is_accepted(self):
        with tempfile.TemporaryDirectory() as temp:
            pair = Pair(temp)
            data = ref.extract(pair.std, pair.compiler)
            self.assertEqual(data['std_pin'], pair.shipped)
            self.assertEqual(data['wolf_version'], '0.2.2')

    def test_a_std_the_release_does_not_ship_is_refused(self):
        with tempfile.TemporaryDirectory() as temp:
            pair = Pair(temp, pin='other')
            with self.assertRaisesRegex(ValueError, 'std pin differs from the std the advertised release ships'):
                ref.extract(pair.std, pair.compiler)

    def test_a_release_naming_no_std_is_refused(self):
        with tempfile.TemporaryDirectory() as temp:
            pair = Pair(temp, std_pin_file=False)
            with self.assertRaisesRegex(ValueError, 'names no shipped std'):
                ref.extract(pair.std, pair.compiler)


class PageNote(unittest.TestCase):
    """The page says what the rule checked: which release ships this std, not that the std's
    own toolchain pin is the site's compiler, which a release need not make true."""

    def test_the_note_names_the_release_that_ships_the_std(self):
        with tempfile.TemporaryDirectory() as temp:
            pair = Pair(temp)
            page = renderer.render(ref.extract(pair.std, pair.compiler))['index.html']
            self.assertIn('the library wolf 0.2.2 ships', page)
            self.assertNotIn('toolchain pin verified', page)


if __name__ == '__main__':
    unittest.main()
