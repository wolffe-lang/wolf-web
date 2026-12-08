"""The public-text check: its list format, its word boundaries, its silence."""
import importlib.util
import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    'check_public_text', Path(__file__).resolve().parents[1] / 'scripts/check-public-text.py')
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)

# Invented entries; none names anything real.
LIST = """# a comment, then a blank line

word:example-host
word:a.b/c
lane:qz
"""


def run(files, listed, baseline=None):
    """Exit status and output of the check over a tree of FILES."""
    with tempfile.TemporaryDirectory() as d:
        root = Path(d, 'dist')
        for name, text in files.items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        root.mkdir(exist_ok=True)
        argv = ['check-public-text.py', str(root)]
        if baseline is not None:
            Path(d, 'baseline.txt').write_text(baseline)
            argv = ['check-public-text.py', '--baseline', str(Path(d, 'baseline.txt')), str(root)]
        old = os.environ.pop('PUBLIC_TEXT_DENY', None)
        if listed is not None:
            os.environ['PUBLIC_TEXT_DENY'] = listed
        out = io.StringIO()
        try:
            with redirect_stdout(out):
                try:
                    code = check.main(argv)
                except SystemExit as e:
                    code = e.code
        finally:
            os.environ.pop('PUBLIC_TEXT_DENY', None)
            if old is not None:
                os.environ['PUBLIC_TEXT_DENY'] = old
        return code, out.getvalue()


class PublicText(unittest.TestCase):
    def test_clean_tree_passes(self):
        code, out = run({'index.html': '<p>wolf runs on x86-64 and arm64.</p>\n'}, LIST)
        self.assertEqual(code, 0, out)
        self.assertIn('0 findings', out)

    def test_word_is_whole_and_case_blind(self):
        code, out = run({'a.html': 'one\nserved from Example-Host today\n'}, LIST)
        self.assertEqual(code, 1)
        self.assertIn('a.html:2 rule=word', out)
        code, out = run({'a.html': 'myexample-hosts are fine\n'}, LIST)
        self.assertEqual(code, 0, out)

    def test_word_punctuation_is_literal(self):
        code, out = run({'a.md': 'see a.b/c here\n'}, LIST)
        self.assertEqual(code, 1)
        code, out = run({'a.md': 'see aXb/c here\n'}, LIST)
        self.assertEqual(code, 0, out)

    def test_lane_needs_two_or_three_digits_as_a_word(self):
        for text, hit in [('qz12', True), ('QZ123', True), ('qz1', False), ('qz1234', False),
                          ('qz12a', False), ('xqz12', False), ('(qz12)', True), ('qz12-note', True)]:
            code, out = run({'a.txt': text + '\n'}, LIST)
            self.assertEqual(code, 1 if hit else 0, (text, out))

    def test_message_never_carries_the_match(self):
        code, out = run({'a.html': 'served from example-host as qz12\n'}, LIST)
        self.assertEqual(code, 1)
        self.assertNotIn('example-host', out.lower())
        self.assertNotIn('qz12', out.lower())
        self.assertIn('a.html:1 rule=word', out)
        self.assertIn('a.html:1 rule=lane', out)

    def test_general_rules_without_a_list(self):
        code, out = run({'a.html': 'as Ruling #37 says\nthe maintainer did\nsee sprints/x.md\n'}, None)
        self.assertEqual(code, 1)
        self.assertIn('SKIP public-text-deny reason=no-list', out)
        for line, kind in [(1, 'ruling-id'), (2, 'maintainer'), (3, 'planning-path')]:
            self.assertIn('a.html:%d rule=%s' % (line, kind), out)

    def test_general_rules_leave_ordinary_words_alone(self):
        code, out = run({'a.html': 'the spec rulings\nmaintainers of a package\n'
                                   'docs/sprints-of-work is a page\n'}, None)
        self.assertEqual(code, 0, out)

    def test_malformed_entry_names_its_line_only(self):
        code, out = run({'a.html': 'x\n'}, '# c\nword:fine\nsecret-entry-text\n')
        self.assertEqual(code, 2)
        self.assertIn('line 3', out)
        self.assertNotIn('secret-entry-text', out)
        code, out = run({'a.html': 'x\n'}, 'lane:q1\n')
        self.assertEqual(code, 2)
        self.assertNotIn('q1', out.replace('line 1', ''))

    def test_served_programs_are_read(self):
        code, out = run({'play/samples/a.lu': '// from example-host\nfn main() {}\n'}, LIST)
        self.assertEqual(code, 1)
        self.assertIn('play/samples/a.lu:1 rule=word', out)

    def test_binary_files_are_not_read(self):
        code, out = run({'a.wasm': 'example-host\n', 'b.pdf': 'qz12\n'}, LIST)
        self.assertEqual(code, 0, out)


class Ratchet(unittest.TestCase):
    """Upstream text may keep its old findings, counted, and only fewer."""
    UP = {'std/up.txt': 'qz12\nqz13\nfine\n'}

    def test_at_the_count_passes(self):
        code, out = run(self.UP, LIST, 'std/up.txt lane 2\n')
        self.assertEqual(code, 0, out)
        self.assertIn('2 held by the baseline', out)

    def test_over_the_count_fails_naming_both_numbers(self):
        code, out = run(self.UP, LIST, 'std/up.txt lane 1\n')
        self.assertEqual(code, 1)
        self.assertIn('std/up.txt rule=lane has 2 findings, its baseline 1', out)

    def test_under_the_count_asks_for_a_lower_baseline(self):
        code, out = run(self.UP, LIST, 'std/up.txt lane 3\n')
        self.assertEqual(code, 1)
        self.assertIn('lower the baseline', out)

    def test_a_path_with_no_line_prints_each_finding(self):
        code, out = run(dict(self.UP, **{'spec/b.md': 'qz99\n'}), LIST, 'std/up.txt lane 2\n')
        self.assertEqual(code, 1)
        self.assertIn('spec/b.md:1 rule=lane', out)

    def test_a_stale_line_fails(self):
        code, out = run(self.UP, LIST, 'std/up.txt lane 2\nstd/gone.txt word 4\n')
        self.assertEqual(code, 1)
        self.assertIn('std/gone.txt word is stale', out)

    def test_a_page_written_here_may_not_be_counted(self):
        code, out = run({'index.html': 'qz12\n'}, LIST, 'index.html lane 1\n')
        self.assertEqual(code, 1)
        self.assertIn('index.html is written here', out)

    def test_the_project_pages_are_written_here(self):
        code, out = run({'projects/x/index.html': 'qz12\n'}, LIST, 'projects/x/index.html lane 1\n')
        self.assertEqual(code, 1)
        self.assertIn('projects/x/index.html is written here', out)

    PAGE = ('<header>site</header>\n'
            '<h2 id="b">Newer entry \u2014 2026-12-09</h2>\n<p>NEW</p>\n'
            '<h2 id="a">The site exists \u2014 2026-08-13 to 2026-08-22</h2>\n<p>qz12 then</p>\n')

    def page(self, new_text):
        return {'changelog/site/index.html': self.PAGE.replace('NEW', new_text)}

    def test_history_admits_old_entries_of_the_site_changelog(self):
        line = 'history changelog/site/index.html through 2026-12-01\nchangelog/site/index.html lane 1\n'
        code, out = run(self.page('clean'), LIST, line)
        self.assertEqual(code, 0, out)
        code, out = run(self.page('clean'), LIST, 'changelog/site/index.html lane 1\n')
        self.assertEqual(code, 1)
        self.assertIn('is written here', out)

    def test_a_newer_entry_fails_whatever_the_count(self):
        line = 'history changelog/site/index.html through 2026-12-01\nchangelog/site/index.html lane 2\n'
        code, out = run(self.page('qz13 now'), LIST, line)
        self.assertEqual(code, 1)
        self.assertIn('changelog/site/index.html:3 rule=lane (an entry after 2026-12-01)', out)

    def test_history_names_only_text_written_here(self):
        code, out = run(self.UP, LIST, 'history std/up.txt through 2026-12-01\nstd/up.txt lane 2\n')
        self.assertEqual(code, 1)
        self.assertIn('history names std/up.txt', out)
        code, out = run(self.UP, LIST, 'history changelog/site/index.html\n')
        self.assertEqual(code, 2)

    def test_literal_counts_wait_for_the_list(self):
        code, out = run(self.UP, None, 'std/up.txt lane 2\n')
        self.assertEqual(code, 0, out)
        self.assertIn('SKIP public-text-deny', out)

    def test_general_counts_hold_without_the_list(self):
        code, out = run({'std/up.txt': 'ruling #1\nruling #2\n'}, None, 'std/up.txt ruling-id 1\n')
        self.assertEqual(code, 1)
        self.assertIn('has 2 findings, its baseline 1', out)

    def test_a_malformed_baseline_names_its_line(self):
        code, out = run(self.UP, LIST, '# c\nstd/up.txt lane two\n')
        self.assertEqual(code, 2)
        self.assertIn('baseline line 2', out)


if __name__ == '__main__':
    unittest.main()
