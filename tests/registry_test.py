"""The registry's own rules (registry-schema), beyond what its schema says, over a small invented
registry: the real one is the row's to hold, so a bad entry there reds the row, not these cases."""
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


if __name__ == '__main__':
    unittest.main()
