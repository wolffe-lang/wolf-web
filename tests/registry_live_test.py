"""The nightly registry check (check-registry.py --live), over recorded responses for the invented test registry:
no network, every build. Predict that README movement remains visible as pending without blocking the gate;
real drift and unread evidence still block, even when a README is pending."""
import copy
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('check_registry', ROOT / 'scripts/check-registry.py')
registry = importlib.util.module_from_spec(spec)
spec.loader.exec_module(registry)

DATA = json.loads((ROOT / 'tests/fixtures/projects-sample.json').read_text())
RECORDED = json.loads((ROOT / 'tests/fixtures/registry-live.json').read_text())
G = 'https://api.github.com'
ALPHA_README = G + '/repos/wolffe-lang/alpha-lang/commits?path=README.md&per_page=1'
BETA_README = G + '/repos/wolffe-lang/beta/commits?path=README.md&per_page=1'
ALPHA_RELEASE = G + '/repos/wolffe-lang/alpha-lang/releases?per_page=100'
PUBLIC = G + '/orgs/wolffe-lang/repos?type=public&per_page=100&page=1'
TARGETS = 'https://pkg.lupp.us/pax/metadata/5.targets.json'


def moved_readmes():
    answers = copy.deepcopy(RECORDED)
    answers[ALPHA_README] = [{'sha': 'c' * 40}]
    answers[BETA_README] = [{'sha': 'd' * 40}]
    return answers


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


def run(data=None, answers=None, down=(), review=None):
    answers = copy.deepcopy(RECORDED) if answers is None else answers

    def fetch(url):
        if url in down:
            raise registry.NotMeasured(url, 'connection refused')
        if url not in answers:
            raise AssertionError('the check asked for a URL nothing recorded: %s' % url)
        return answers[url]
    lines = []
    kwargs = {} if review is None else {'review': review}
    code = registry.live(world() if data is None else data, fetch, out=lines.append, **kwargs)
    return code, lines


class Live(unittest.TestCase):
    def test_the_recorded_world_is_green(self):
        code, lines = run()
        self.assertEqual(code, 0, lines)
        self.assertTrue(lines[-1].startswith('registry-live: 3 public repositories, 3 in the registry (2 with a page, 1 listed)'), lines)
        self.assertTrue(lines[-1].endswith('0 red, 0 not measured, 0 pending README reviews'), lines)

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

    def test_readme_only_move_is_pending_not_silently_green(self):
        answers = moved_readmes()
        data = world()
        original = copy.deepcopy(data)
        code, lines = run(data=data, answers=answers)
        compare = 'https://github.com/wolffe-lang/beta/compare/%s...%s' % ('b' * 40, 'd' * 40)
        self.assertEqual(code, 0, lines)
        self.assertIn('PENDING registry-live beta readme: %s -> %s; %s' % ('b' * 40, 'd' * 40, compare), lines)
        self.assertTrue(lines[-1].endswith('0 red, 0 not measured, 2 pending README reviews'), lines)
        self.assertEqual(data, original, 'a pending review never marks itself reviewed')
        self.assertEqual(run(data=data, answers=answers), (code, lines), 'a later check still reports both')

    def test_advancing_reviewed_commit_clears_only_that_entry(self):
        data = world()
        data['entries'][1]['readme'] = 'd' * 40
        code, lines = run(data=data, answers=moved_readmes())
        self.assertEqual(code, 0, lines)
        self.assertEqual([line.split()[2] for line in lines if line.startswith('PENDING ')], ['alpha-lang'])

    def test_pending_does_not_mask_a_hard_drift_or_failed_read(self):
        for kind, url, mutate, expected, witness in (
            ('release', ALPHA_RELEASE, lambda rows: rows[0].update(tag_name='v9.9.9'), 1, 'FAIL registry-live alpha-lang status:'),
            ('coverage', PUBLIC, lambda rows: rows.append({'name': 'delta', 'private': False}), 1, 'FAIL registry-live coverage:'),
            ('visibility', PUBLIC, lambda rows: rows.pop(1), 1, 'in the registry is not public (not named)'),
            ('package', TARGETS, lambda row: row['signed']['targets'].clear(), 1, 'FAIL registry-live alpha-lang PAX:'),
            ('failed read', BETA_README, None, 3, 'NOT MEASURED registry-live'),
        ):
            with self.subTest(kind=kind):
                data, answers = world(), moved_readmes()
                data['entries'][0]['pax'] = {'state': 'Package', 'note': 'A package in the repository.'}
                if mutate:
                    mutate(answers[url])
                code, lines = run(data=data, answers=answers, down=() if mutate else (url,))
                self.assertEqual(code, expected, lines)
                self.assertTrue(any(witness in line for line in lines), lines)
                self.assertTrue(any(line.startswith('PENDING registry-live alpha-lang readme:') for line in lines), lines)
                if kind == 'visibility':
                    self.assertFalse(any('beta readme:' in line or '/beta/compare/' in line for line in lines), lines)

    def test_digest_keeps_every_pending_row_and_an_incomplete_read_keeps_the_previous_digest(self):
        reviews = []
        code, lines = run(answers=moved_readmes(), review=reviews.append)
        self.assertEqual(code, 0, lines)
        self.assertEqual(reviews, [[('alpha-lang', 'a' * 40, 'c' * 40), ('beta', 'b' * 40, 'd' * 40)]])
        code, lines = run(answers=moved_readmes(), down=(BETA_README,), review=reviews.append)
        self.assertEqual(code, 3, lines)
        self.assertIsNone(reviews[-1])
        code, lines = run(answers=RECORDED, review=reviews.append)
        self.assertEqual(code, 0, lines)
        self.assertEqual(reviews[-1], [])

    def test_a_missing_or_malformed_readme_commit_does_not_emit_a_broken_compare(self):
        for value in (None, [], [{'sha': 'malformed'}]):
            with self.subTest(value=value):
                answers = moved_readmes()
                answers[BETA_README] = value
                reviews = []
                code, lines = run(answers=answers, review=reviews.append)
                self.assertEqual(code, 3, lines)
                self.assertFalse(any('/beta/compare/' in line for line in lines), lines)
                self.assertEqual(reviews, [None])

    def test_github_output_carries_a_complete_batch_or_a_distinct_empty_batch(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / 'output'
            save = lambda pending: registry.github_review_output(path, pending)
            code, lines = run(answers=moved_readmes(), review=save)
            self.assertEqual(code, 0, lines)
            self.assertEqual(path.read_text().splitlines(), [
                'review_body<<README_REVIEW',
                '- `alpha-lang`: [review %s to %s](https://github.com/wolffe-lang/alpha-lang/compare/%s...%s)' %
                    ('a' * 40, 'c' * 40, 'a' * 40, 'c' * 40),
                '- `beta`: [review %s to %s](https://github.com/wolffe-lang/beta/compare/%s...%s)' %
                    ('b' * 40, 'd' * 40, 'b' * 40, 'd' * 40),
                'README_REVIEW', 'review_complete=true',
            ])
            path.unlink()
            code, lines = run(answers=moved_readmes(), review=save, down=(BETA_README,))
            self.assertEqual(code, 3, lines)
            self.assertFalse(path.exists(), 'incomplete reads must not replace the public digest')
            code, lines = run(answers=RECORDED, review=save)
            self.assertEqual(code, 0, lines)
            self.assertEqual(path.read_text().splitlines(), ['review_body<<README_REVIEW', 'README_REVIEW', 'review_complete=true'])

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
        self.assertTrue(lines[-1].endswith('0 red, 1 not measured, 0 pending README reviews'), lines)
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
