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


def run(files, listed):
    """Exit status and output of the check over a tree of FILES."""
    with tempfile.TemporaryDirectory() as d:
        for name, text in files.items():
            path = Path(d, name)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        old = os.environ.pop('PUBLIC_TEXT_DENY', None)
        if listed is not None:
            os.environ['PUBLIC_TEXT_DENY'] = listed
        out = io.StringIO()
        try:
            with redirect_stdout(out):
                try:
                    code = check.main(['check-public-text.py', d])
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

    def test_binary_files_are_not_read(self):
        code, out = run({'a.wasm': 'example-host\n', 'b.pdf': 'qz12\n'}, LIST)
        self.assertEqual(code, 0, out)


if __name__ == '__main__':
    unittest.main()
