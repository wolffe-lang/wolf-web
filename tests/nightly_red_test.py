"""ci/nightly-red.sh: a red scheduled run on trunk opens one issue, or comments on the one already open, with a
stand-in `gh` that records what it is asked and answers as an issue list would. Everything the script writes is
held to the site's public-text rules."""
import importlib.util
import os
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('public_text', ROOT / 'scripts/check-public-text.py')
public_text = importlib.util.module_from_spec(spec)
spec.loader.exec_module(public_text)

STAND_IN = r'''#!/bin/sh
# a stand-in gh: appends each call to $GH_LOG, one argument a line, then a blank line;
# `issue list` answers the number in $GH_OPEN (empty: no open issue)
for a in "$@"; do printf '%s\n' "$a" >> "$GH_LOG"; done
printf '\n' >> "$GH_LOG"
if [ "$1 $2" = "issue list" ]; then printf '%s' "$GH_OPEN"; fi
if [ "$1 $2" = "label create" ] && [ -n "$GH_LABEL_FAILS" ]; then exit 1; fi
exit 0
'''


def run(open_issue='', label_fails=False):
    with tempfile.TemporaryDirectory() as d:
        gh = Path(d, 'gh')
        gh.write_text(STAND_IN)
        gh.chmod(gh.stat().st_mode | stat.S_IEXEC)
        log = Path(d, 'calls')
        env = {'PATH': '%s:/usr/bin:/bin' % d, 'GH_LOG': str(log), 'GH_OPEN': open_issue,
               'GH_LABEL_FAILS': '1' if label_fails else '', 'REPO': 'example-org/example-repo', 'WORKFLOW': 'CI',
               'RUN_URL': 'https://github.com/example-org/example-repo/actions/runs/1', 'HOME': d, 'SHELL': '/bin/sh'}
        r = subprocess.run(['bash', str(ROOT / 'ci/nightly-red.sh')], env=env, capture_output=True, text=True)
        calls = [c.split('\n') for c in log.read_text().strip('\n').split('\n\n')] if log.exists() else []
        return r, calls


class NightlyRed(unittest.TestCase):
    def test_no_open_issue_opens_one_with_the_label(self):
        r, calls = run()
        self.assertEqual(r.returncode, 0, r.stderr)
        create = [c for c in calls if c[:2] == ['issue', 'create']]
        self.assertEqual(len(create), 1, calls)
        args = create[0]
        self.assertEqual(args[args.index('--title') + 1], 'nightly red: CI on trunk')
        self.assertEqual(args[args.index('--label') + 1], 'nightly-red')
        self.assertIn('https://github.com/example-org/example-repo/actions/runs/1', args[args.index('--body') + 1])
        self.assertFalse([c for c in calls if c[:2] == ['issue', 'comment']])

    def test_an_open_issue_gets_a_comment_and_no_second_issue(self):
        r, calls = run(open_issue='176')
        self.assertEqual(r.returncode, 0, r.stderr)
        comment = [c for c in calls if c[:2] == ['issue', 'comment']]
        self.assertEqual(len(comment), 1, calls)
        self.assertEqual(comment[0][2], '176')
        self.assertFalse([c for c in calls if c[:2] == ['issue', 'create']])

    def test_a_label_that_cannot_be_made_is_no_failure(self):
        r, calls = run(label_fails=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue([c for c in calls if c[:2] == ['issue', 'create']], calls)

    def test_a_missing_variable_refuses(self):
        r = subprocess.run(['bash', str(ROOT / 'ci/nightly-red.sh')], env={'PATH': '/usr/bin:/bin'}, capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('REPO (owner/name) is unset', r.stderr, 'the refusal names the variable')

    def test_what_it_writes_holds_the_public_text_rules(self):
        _, calls = run()
        written = '\n'.join(a for c in calls for a in c)
        self.assertIn('nightly red: CI on trunk', written, 'something was written, or there is nothing to hold')
        with tempfile.TemporaryDirectory() as d:
            f = Path(d, 'written.md')
            f.write_text(written)
            self.assertEqual(public_text.scan(f, public_text.GENERAL), [])


if __name__ == '__main__':
    unittest.main()
