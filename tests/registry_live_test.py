"""The nightly registry check (check-registry.py --live), over recorded responses for the invented test registry:
no network, every build. The recorded world agrees with the registry; each case changes one answer and reds by
name, and a read that never came back is "not measured", never green."""
import copy
import importlib.util
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('check_registry', ROOT / 'scripts/check-registry.py')
registry = importlib.util.module_from_spec(spec)
spec.loader.exec_module(registry)

DATA = json.loads((ROOT / 'tests/fixtures/projects-sample.json').read_text())
RECORDED = json.loads((ROOT / 'tests/fixtures/registry-live.json').read_text())
G = 'https://api.github.com'


def world():
    """The test registry with an AUR package of its own and a same-name one that is another program's."""
    data = copy.deepcopy(DATA)
    alpha = data['entries'][0]
    aur = next(c for c in alpha['channels'] if c['where'] == 'AUR')
    aur.update(state='Available', how='The `alpha-bin` package.', lines=['git clone https://aur.archlinux.org/alpha-bin.git'],
               url='https://aur.archlinux.org/packages/alpha-bin')
    beta = data['entries'][1]
    beta['channels'].append({'where': 'AUR', 'state': 'None', 'how': 'Not packaged. The AUR\'s `beta` is a different program.'})
    data['listed'] = [{'repo': 'gamma', 'name': 'gamma', 'group': 'Tools', 'note': 'An invented repository with no README, so it has no page.'}]
    return data


def run(data=None, answers=None, down=()):
    answers = copy.deepcopy(RECORDED) if answers is None else answers

    def fetch(url):
        if url in down:
            raise registry.NotMeasured(url, 'connection refused')
        if url not in answers:
            raise AssertionError('the check asked for a URL nothing recorded: %s' % url)
        return answers[url]
    lines = []
    code = registry.live(world() if data is None else data, fetch, out=lines.append)
    return code, lines


class Live(unittest.TestCase):
    def test_the_recorded_world_is_green(self):
        code, lines = run()
        self.assertEqual(code, 0, lines)
        self.assertTrue(lines[-1].startswith('registry-live: 3 public repositories, 3 in the registry (2 with a page, 1 listed)'), lines)
        self.assertTrue(lines[-1].endswith('0 red, 0 not measured'), lines)

    def test_a_tap_without_a_formula_the_registry_calls_available_reds(self):
        answers = copy.deepcopy(RECORDED)
        answers[G + '/repos/wolffe-lang/homebrew-wolf/contents/Formula'] = []
        code, lines = run(answers=answers)
        self.assertEqual(code, 1)
        self.assertIn('FAIL registry-live alpha-lang Homebrew: Available, but the tap has no alpha.rb', lines)

    def test_a_prerelease_where_the_registry_says_released_reds(self):
        answers = copy.deepcopy(RECORDED)
        answers[G + '/repos/wolffe-lang/alpha-lang/releases?per_page=100'][0]['prerelease'] = True
        code, lines = run(answers=answers)
        self.assertEqual(code, 1)
        self.assertIn('FAIL registry-live alpha-lang status: Released, but v1.2.3 is published as a prerelease', lines)

    def test_an_unreleased_entry_with_a_release_reds_and_a_link_bundle_does_not(self):
        answers = copy.deepcopy(RECORDED)
        answers[G + '/repos/wolffe-lang/beta/releases?per_page=100'].append(
            {'tag_name': 'v0.1.0', 'draft': False, 'prerelease': False, 'assets': []})
        code, lines = run(answers=answers)
        self.assertEqual(code, 1)
        self.assertIn('FAIL registry-live beta status: Unreleased, but v0.1.0 is published', lines)
        self.assertEqual(len([l for l in lines if l.startswith('FAIL')]), 1, lines)

    def test_an_available_archive_needs_assets(self):
        answers = copy.deepcopy(RECORDED)
        answers[G + '/repos/wolffe-lang/alpha-lang/releases?per_page=100'][0]['assets'] = []
        code, lines = run(answers=answers)
        self.assertIn('FAIL registry-live alpha-lang Release archive: Available, but v1.2.3 carries no asset', lines)

    def test_a_public_repository_without_an_entry_is_named_and_a_registry_one_not_public_is_counted(self):
        answers = copy.deepcopy(RECORDED)
        answers[G + '/orgs/wolffe-lang/repos?type=public&per_page=100&page=1'] = [
            {'name': 'alpha-lang', 'private': False}, {'name': 'beta', 'private': False}, {'name': 'delta', 'private': False}]
        code, lines = run(answers=answers)
        self.assertEqual(code, 1)
        self.assertIn('FAIL registry-live coverage: the public repository delta has no entry', lines)
        self.assertIn('FAIL registry-live coverage: 1 repository in the registry is not public (not named)', lines)
        self.assertFalse([l for l in lines if 'gamma' in l], lines)

    def test_aur_packages_answer_and_point_where_the_registry_says(self):
        answers = copy.deepcopy(RECORDED)
        url = 'https://aur.archlinux.org/rpc/v5/info?arg%5B%5D=alpha-bin&arg%5B%5D=beta'
        answers[url]['results'][0]['URL'] = 'https://example.org/someone-else'
        answers[url]['results'][1]['URL'] = 'https://github.com/wolffe-lang/beta'
        code, lines = run(answers=answers)
        self.assertIn('FAIL registry-live alpha-lang AUR: alpha-bin points at https://example.org/someone-else, not this project', lines)
        self.assertIn('FAIL registry-live beta AUR: the AUR\'s beta, called a different program, is this project\'s', lines)
        answers[url]['results'] = []
        code, lines = run(answers=answers)
        self.assertIn('FAIL registry-live alpha-lang AUR: no AUR package alpha-bin', lines)

    def test_a_readme_edited_since_its_reread_reds(self):
        answers = copy.deepcopy(RECORDED)
        answers[G + '/repos/wolffe-lang/beta/commits?path=README.md&per_page=1'] = [{'sha': 'c' * 40}]
        code, lines = run(answers=answers)
        self.assertEqual(code, 1)
        self.assertIn('FAIL registry-live beta readme: its README.md changed since the re-read (bbbbbbbbbbbb, now cccccccccccc); re-read it', lines)

    def test_the_sites_own_readme_is_not_chased(self):
        data = world()
        data['entries'][1]['repo'] = registry.SELF
        answers = copy.deepcopy(RECORDED)
        answers = {k.replace('/wolffe-lang/beta/', '/wolffe-lang/%s/' % registry.SELF): v for k, v in answers.items()}
        answers[G + '/orgs/wolffe-lang/repos?type=public&per_page=100&page=1'][1]['name'] = registry.SELF
        del answers[G + '/repos/wolffe-lang/%s/commits?path=README.md&per_page=1' % registry.SELF]
        code, lines = run(data=data, answers=answers)
        self.assertEqual(code, 0, lines)
        self.assertIn("NOTE registry-live %s: its README is this repository's own, so its newest commit is not chased"
                      % registry.SELF, lines)

    def test_a_package_entry_is_held_to_the_signed_targets_list(self):
        data = world()
        data['entries'][0]['pax'] = {'state': 'Package', 'note': 'A package in the repository.'}
        code, lines = run(data=data)
        self.assertEqual(code, 0, lines)
        answers = copy.deepcopy(RECORDED)
        answers['https://pkg.lupp.us/pax/metadata/5.targets.json']['signed']['targets'] = {'zeta-1-1.payload.tar': {}}
        code, lines = run(data=data, answers=answers)
        self.assertIn('FAIL registry-live alpha-lang PAX: Package, but the signed targets list names no alpha package', lines)

    def test_no_package_entry_reads_no_package_metadata(self):
        answers = {k: v for k, v in RECORDED.items() if 'pkg.lupp.us' not in k}
        code, lines = run(answers=answers)
        self.assertEqual(code, 0, lines)

    def test_a_read_that_never_came_back_is_not_measured_never_green(self):
        down = (G + '/repos/wolffe-lang/beta/commits?path=README.md&per_page=1',)
        code, lines = run(down=down)
        self.assertEqual(code, 3)
        self.assertIn('NOT MEASURED registry-live %s: connection refused' % down[0], lines)
        self.assertTrue(lines[-1].endswith('0 red, 1 not measured'), lines)
        answers = copy.deepcopy(RECORDED)
        answers[G + '/repos/wolffe-lang/homebrew-wolf/contents/Formula'] = []
        code, lines = run(answers=answers, down=down)
        self.assertEqual(code, 1, 'a red outranks a gap, and neither is green')

    def test_the_whole_network_down_is_not_measured(self):
        code, lines = run(down=tuple(RECORDED))
        self.assertEqual(code, 3)
        self.assertFalse([l for l in lines if l.startswith('FAIL')], lines)
        self.assertTrue(lines[-1].startswith('registry-live: the public repositories not read, 3 in the registry'),
                        'a listing that never came back is no count of 0: %s' % lines[-1])


if __name__ == '__main__':
    unittest.main()
