"""registry-copy: an entry's prose shares no run of six words with its project's README, at the README's recorded
commit; a README that cannot be fetched is a finding. Over invented text and a fetch that reads from memory, so the
cases need no network."""
import copy
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('registry_copy', ROOT / 'scripts/check-registry-copy.py')
rc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rc)

DATA = json.loads((ROOT / 'tests/fixtures/projects-sample.json').read_text())
README = {
    'alpha-lang': 'Alpha is a small tool that does one thing well and says so plainly.\n'
                  '```\nalpha --version\n```\nIts state: it works on every Tuesday afternoon.\n',
    'beta': 'Beta reads the manual so you do not have to read the manual yourself.\n',
}


def get(repo, commit):
    if repo not in README:
        raise OSError('404 Not Found')
    return README[repo]


def run(data):
    lines = []
    code = rc.check(data, get, out=lines.append)
    return code, lines


class Words(unittest.TestCase):
    def test_code_spans_and_link_targets_are_not_prose(self):
        self.assertEqual(rc.words('Run `alpha --version`, then read [the notes](https://e.org/p/q).'),
                         ['run', 'then', 'read', 'the', 'notes'])

    def test_case_punctuation_and_curly_apostrophes_do_not_count(self):
        self.assertEqual(rc.readme_words('The Compiler’s own, (checked) tier!'),
                         ['the', "compiler's", 'own', 'checked', 'tier'])

    def test_a_run_is_reported_whole_and_once(self):
        readme = rc.readme_words('one two three four five six seven eight')
        self.assertEqual(rc.shared_runs(rc.words('zero one two three four five six seven nine'), readme, 6),
                         ['one two three four five six seven'])

    def test_five_shared_words_are_not_a_run_of_six(self):
        readme = rc.readme_words('one two three four five six')
        self.assertEqual(rc.shared_runs(rc.words('one two three four five and more'), readme, 6), [])


class Check(unittest.TestCase):
    def test_the_sample_is_its_own_words(self):
        code, lines = run(DATA)
        self.assertEqual(code, 0, lines)
        self.assertIn('registry-copy: 2 entries against 2 README(s) at their recorded commits, runs of 6 words, '
                      '0 finding(s)', lines)

    def test_a_copied_sentence_reds_by_entry_and_field(self):
        data = copy.deepcopy(DATA)
        data['entries'][0]['about'].append('It is a small tool that does one thing well, we hope.')
        code, lines = run(data)
        self.assertEqual(code, 1)
        self.assertIn('FAIL registry-copy alpha-lang about[1]: "is a small tool that does one thing well"', lines)

    def test_a_readme_code_block_counts_and_a_code_span_does_not(self):
        data = copy.deepcopy(DATA)
        data['entries'][1]['lede'] = 'It reads `the manual so you do not have` to, for you.'
        self.assertEqual(run(data)[0], 0)
        data['entries'][1]['lede'] = 'It reads the manual so you do not have to.'
        self.assertEqual(run(data)[0], 1)

    def test_a_readme_that_cannot_be_fetched_is_a_finding(self):
        data = copy.deepcopy(DATA)
        data['entries'][1]['repo'] = 'gone'
        code, lines = run(data)
        self.assertEqual(code, 1)
        self.assertTrue(any(line.startswith('FAIL registry-copy gone readme: its README at bbbbbbbbbbbb cannot be '
                                            'fetched') for line in lines), lines)

    def test_names_and_commands_are_not_checked(self):
        data = copy.deepcopy(DATA)
        data['entries'][0]['licence_also'] = 'a small tool that does one thing well'
        data['entries'][0]['source']['lines'] = ['a small tool that does one thing well']
        self.assertEqual(run(data)[0], 0)

    def test_the_cache_is_read_before_the_network(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, 'beta-%s.md' % ('b' * 40)).write_text('kept')
            self.assertEqual(rc.fetch('beta', 'b' * 40, cache=d), 'kept')


if __name__ == '__main__':
    unittest.main()
