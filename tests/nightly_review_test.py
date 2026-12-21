"""Predict a single nightly issue, replaced with the complete pending batch.
An incomplete check must not replace or close it; manual runs never write it.
"""
import os
import re
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ISSUE = 'Project README reviews pending'
RUN_URL = 'https://github.com/example-org/example-repo/actions/runs/42'
BODY = '\n'.join('- `%s`: [review %s to %s](https://github.com/wolffe-lang/%s/compare/%s...%s)' %
                 (repo, old, new, repo, old, new)
                 for repo, old, new in (('alpha-lang', 'a' * 40, 'c' * 40), ('beta', 'b' * 40, 'd' * 40)))
STAND_IN = r'''#!/bin/sh
printf '%s\0' "$@" >> "$GH_LOG"
printf '\0' >> "$GH_LOG"
if [ "$1 $2" = 'issue list' ]; then printf '%s' "$GH_OPEN"; fi
if [ "$1 $2" = 'issue edit' ] && [ "${GH_EDIT_FAILS:-}" ]; then exit 1; fi
exit 0
'''


def run(review=BODY, state=None, existing='', edit_fails=False):
    if state is None:
        state = 'pending' if review else 'clear'
    with tempfile.TemporaryDirectory() as d:
        gh = Path(d, 'gh')
        gh.write_text(STAND_IN)
        gh.chmod(gh.stat().st_mode | stat.S_IEXEC)
        log = Path(d, 'calls')
        env = {'PATH': '%s:/usr/bin:/bin' % d, 'GH_LOG': str(log), 'GH_OPEN': existing,
               'REPO': 'example-org/example-repo', 'RUN_URL': RUN_URL,
               'REVIEW_BODY': review, 'REVIEW_STATE': state, 'GH_EDIT_FAILS': '1' if edit_fails else '',
               'HOME': d, 'SHELL': '/bin/sh'}
        r = subprocess.run(['bash', str(ROOT / 'ci/registry-readme-review.sh')], env=env, capture_output=True, text=True)
        calls = [call.split('\0') for call in log.read_text().strip('\0').split('\0\0')] if log.exists() else []
        return r, calls


class NightlyReview(unittest.TestCase):
    def test_batch_opens_one_issue_with_every_compare(self):
        r, calls = run()
        self.assertEqual(r.returncode, 0, r.stderr)
        create = [c for c in calls if c[:2] == ['issue', 'create']]
        self.assertEqual(len(create), 1, calls)
        args = create[0]
        self.assertEqual(args[args.index('--title') + 1], ISSUE)
        self.assertEqual(args[args.index('--label') + 1], 'readme-review')
        body = args[args.index('--body') + 1]
        self.assertIn(BODY, body)
        self.assertIn(RUN_URL, body)
        self.assertIn('registry-readme-review: opened the review issue', r.stdout)

    def test_a_second_batch_replaces_the_same_issue_and_does_not_open_another(self):
        batch = BODY.splitlines()[1]
        r, calls = run(review=batch, existing='176 OPEN')
        self.assertEqual(r.returncode, 0, r.stderr)
        edits = [c for c in calls if c[:2] == ['issue', 'edit']]
        self.assertEqual(len(edits), 1, calls)
        self.assertEqual(edits[0][2], '176')
        body = edits[0][edits[0].index('--body') + 1]
        self.assertIn(batch, body)
        self.assertNotIn('alpha-lang', body)
        self.assertFalse(any(c[:2] == ['issue', 'create'] for c in calls), calls)

    def test_a_new_batch_reuses_the_closed_review_issue(self):
        r, calls = run(existing='176 CLOSED')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual([c[:3] for c in calls if c[1] != 'list'],
                         [['issue', 'edit', '176'], ['issue', 'reopen', '176']])
        self.assertIn('registry-readme-review: reopened #176', r.stdout)

    def test_duplicate_matches_do_not_spawn_another_issue(self):
        r, calls = run(existing='176 OPEN\n177 CLOSED')
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('expected at most one review issue', r.stderr)
        self.assertEqual([c[:2] for c in calls], [['issue', 'list']])

    def test_incomplete_check_does_not_touch_the_previous_issue(self):
        r, calls = run(review='', state='', existing='176 OPEN')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(calls, [])

    def test_missing_pending_body_never_means_clear(self):
        r, calls = run(review='', state='pending', existing='176 OPEN')
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('pending digest has no listing', r.stderr)
        self.assertEqual(calls, [])

    def test_complete_empty_batch_closes_only_an_existing_issue(self):
        r, calls = run(review='', existing='176 OPEN')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(any(c[:3] == ['issue', 'close', '176'] for c in calls), calls)
        r, calls = run(review='', existing='176 CLOSED')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual([c[:2] for c in calls], [['issue', 'list']])
        r, calls = run(review='')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual([c[:2] for c in calls], [['issue', 'list']])

    def test_edit_failure_does_not_retry_as_create(self):
        r, calls = run(existing='176 OPEN', edit_fails=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse(any(c[:2] == ['issue', 'create'] for c in calls), calls)

    def test_nightly_wiring_publishes_complete_digest_only_on_scheduled_runs(self):
        workflow = (ROOT / '.github/workflows/ci.yml').read_text()
        jobs = dict(re.findall(r'^  ([a-z-]+):\n(.*?)(?=^  [a-z-]+:\n|\Z)', workflow.split('\njobs:\n', 1)[1], re.M | re.S))
        live = jobs['registry-live']
        self.assertIn('contents: read', live)
        self.assertNotIn('issues: write', live)
        self.assertIn('--github-output "$GITHUB_OUTPUT"', live)
        for output in ('review_state', 'review_body'):
            self.assertIn("%s: ${{ steps.live.outputs.%s }}" % (output, output), live)
        issue = jobs['registry-readme-review']
        self.assertIn('needs: registry-live', issue)
        self.assertIn("!cancelled() && github.event_name == 'schedule' && needs.registry-live.outputs.review_state != ''", issue)
        self.assertIn('issues: write', issue)
        self.assertIn('group: registry-readme-review', issue)
        self.assertIn('cancel-in-progress: false', issue)
        self.assertIn('run: ci/registry-readme-review.sh', issue)


if __name__ == '__main__':
    unittest.main()
