"""Registry rules over invented data, and the published directory's coverage."""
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
SCHEMA = json.loads((ROOT / 'data/projects.schema.json').read_text())


def entry(repo):
    return copy.deepcopy(next(e for e in DATA['entries'] if e['repo'] == repo))


def whys(entries):
    found, _ = registry.rules(entries)
    return [why for _, why in found]


class Registry(unittest.TestCase):
    def test_the_public_top_repository_is_in_the_project_directory(self):
        data = json.loads((ROOT / 'data/projects.json').read_text())
        repos = [row['repo'] for row in data['entries'] + data.get('listed', [])]
        self.assertEqual(repos.count('top'), 1)

    def test_the_public_desktop_and_text_projects_are_in_the_directory(self):
        data = json.loads((ROOT / 'data/projects.json').read_text())
        repos = [row['repo'] for row in data['entries'] + data.get('listed', [])]
        expected = {'bough', 'canopy', 'filecore', 'glade', 'glyph', 'hollow', 'horizon',
                    'pigment', 'rend', 'timber'}
        self.assertEqual({repo for repo in expected if repos.count(repo) != 1}, set())

    def test_howl_has_a_published_status(self):
        data = json.loads((ROOT / 'data/projects.json').read_text())
        howl = next(row for row in data['entries'] if row['repo'] == 'howl')
        self.assertIn(howl['status']['state'], {'Preview', 'Released'})

    def test_lope_has_a_published_status(self):
        data = json.loads((ROOT / 'data/projects.json').read_text())
        lope = next(row for row in data['entries'] if row['repo'] == 'lope')
        self.assertIn(lope['status']['state'], {'Preview', 'Released'})

    def test_aspen_has_a_published_status(self):
        data = json.loads((ROOT / 'data/projects.json').read_text())
        aspen = next(row for row in data['entries'] if row['repo'] == 'aspen')
        self.assertIn(aspen['status']['state'], {'Preview', 'Released'})

    def test_litter_has_a_published_status(self):
        data = json.loads((ROOT / 'data/projects.json').read_text())
        litter = next(row for row in data['entries'] if row['repo'] == 'litter')
        self.assertIn(litter['status']['state'], {'Preview', 'Released'})

    def test_the_sample_holds_the_schema_and_the_rules(self):
        self.assertEqual(registry.validate(DATA, SCHEMA, 'registry'), [])
        self.assertEqual(whys(DATA['entries']), [])

    def test_a_state_outside_the_closed_vocabulary_fails(self):
        data = copy.deepcopy(DATA)
        data['entries'][0]['channels'][0]['state'] = 'From source'
        found = registry.validate(data, SCHEMA, 'registry')
        self.assertEqual(len(found), 1)
        self.assertIn("'From source' is not one of", found[0][1])

    def test_an_unknown_field_fails(self):
        data = copy.deepcopy(DATA)
        data['entries'][0]['stars'] = 'many'
        self.assertIn(('registry.entries[0]', 'has an unknown field stars'),
                      registry.validate(data, SCHEMA, 'registry'))

    def test_every_see_also_names_another_entry(self):
        e = entry('beta')
        e['see_also'] = ['no-such-project', 'beta']
        found = whys([e])
        self.assertIn('See also names no-such-project, which has no entry', found)
        self.assertIn('See also names the entry itself', found)

    def test_a_status_carries_a_version_exactly_when_released(self):
        released = entry('alpha-lang')
        del released['status']['version']
        self.assertIn('a Released status needs its version and release page', whys([released]))
        unreleased = entry('beta')
        unreleased['status']['version'] = '0.1.0'
        self.assertIn('an Unreleased status names no version and no release page', whys([unreleased]))
        wrong = entry('alpha-lang')
        wrong['status']['version'] = '9.9.9'
        self.assertIn('the status version and its release page disagree', whys([wrong]))

    def test_versions_and_counts_stay_out_of_the_prose(self):
        e = entry('alpha-lang')
        e['lede'] = 'Now at 1.2.3, with ' + 'seven' + ' modes.'
        e['about'][0] = 'Run `alpha --version` to see `1.2.3`, or read [the notes](https://example.org/v1.2.3).'
        found = whys([e])
        self.assertIn('lede writes a version; versions live in the status', found)
        self.assertIn("lede writes a count; counts belong to the project's own pages, linked", found)
        self.assertFalse([w for w in found if w.startswith('about[0]')])

    def test_install_lines_only_for_a_channel_that_installs_today(self):
        e = entry('beta')
        prepared = next(c for c in e['channels'] if c['state'] == 'Prepared')
        prepared['lines'] = ['brew install beta']
        self.assertIn('the %s channel is Prepared; install lines are only for a channel that installs today'
                      % prepared['where'], whys([e]))

    def test_one_entry_per_repository_and_one_row_per_channel(self):
        e = entry('alpha-lang')
        e['channels'].append(copy.deepcopy(e['channels'][0]))
        found = whys([e, copy.deepcopy(e)])
        self.assertIn('the repository alpha-lang has more than one entry', found)
        self.assertIn('the channel %s has more than one row' % e['channels'][0]['where'], found)

    def test_a_listed_repository_carries_its_name_group_and_note_only(self):
        data = copy.deepcopy(DATA)
        self.assertEqual(registry.validate(data, SCHEMA, 'registry'), [])
        data['listed'][0]['about'] = ['A paragraph a listed repository has no page to show.']
        self.assertIn(('registry.listed[0]', 'has an unknown field about'), registry.validate(data, SCHEMA, 'registry'))

    def test_see_also_goes_to_a_page_not_a_listed_repository(self):
        e = entry('beta')
        e['see_also'] = ['gamma']
        found, _ = registry.rules([e], DATA['listed'])
        self.assertIn('See also names gamma, which is listed without a page', [why for _, why in found])

    def test_a_listed_repository_is_one_entry_like_any_other(self):
        listed = [dict(DATA['listed'][0], repo='beta')]
        found, _ = registry.rules([entry('beta')], listed)
        self.assertIn('the repository beta has more than one entry', [why for _, why in found])

    def test_a_listed_note_writes_no_version_and_no_count(self):
        listed = [dict(DATA['listed'][0], note='Recipes at 0.3.1, ' + 'twelve' + ' of them, with no README yet.')]
        found = [why for _, why in registry.rules([], listed)[0]]
        self.assertIn('note writes a version; versions live in the status', found)
        self.assertIn("note writes a count; counts belong to the project's own pages, linked", found)

    def test_a_model_written_entry_says_so_in_its_lede(self):
        e = entry('beta')
        e['see_also'] = []
        e['model_written'] = True
        self.assertEqual(registry.validate({'entries': [e]}, SCHEMA, 'registry'), [])
        self.assertIn('a model-written entry\'s lede says it was ' + registry.MODEL_WRITTEN, whys([e]))
        e['lede'] = 'A tool for the tests, %s.' % registry.MODEL_WRITTEN
        self.assertEqual(whys([e]), [])
        del e['model_written']
        self.assertIn('the lede says a language model wrote it; the entry is not marked model_written', whys([e]))
        e['model_written'] = False
        self.assertTrue(registry.validate({'entries': [e]}, SCHEMA, 'registry'))

    def test_the_licence_words(self):
        for word, ok in (('GPL-3.0-only', True), ('GPL-3.0', True), ('Apache-2.0', True), ('Not stated', True),
                         ('MIT', False), ('None', False)):
            e = entry('beta')
            e['licence'] = word
            self.assertEqual(registry.validate({'entries': [e]}, SCHEMA, 'registry') == [], ok, word)


if __name__ == '__main__':
    unittest.main()
