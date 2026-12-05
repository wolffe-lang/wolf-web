"""The HTML check's wrapper: what it reads, what it skips, how it fails."""
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/check-html.py'

# A stand-in checker: one GNU-format error for each file whose name starts
# with "bad", and every argument it was given written to args.txt.
FAKE = '''#!/bin/sh
dir=$(dirname "$0")
printf '%s\\n' "$@" > "$dir/args.txt"
for f in "$@"; do
  case "$(basename "$f")" in bad*) printf '"file:%s":3.1-3.9: error: Duplicate ID.\\n' "$f" >&2 ;; esac
done
'''


def run(pages, require=False, checker=True):
    with tempfile.TemporaryDirectory() as d:
        dist = Path(d, 'dist')
        for name in pages:
            path = dist / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('<!doctype html>\n')
        env = {k: v for k, v in os.environ.items() if k not in ('VNU', 'VNU_JAR')}
        if checker:
            fake = Path(d, 'vnu')
            fake.write_text(FAKE)
            fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
            env['VNU'] = str(fake)
        argv = [sys.executable, str(SCRIPT)] + (['--require'] if require else []) + [str(dist)]
        done = subprocess.run(argv, capture_output=True, text=True, env=env)
        args = Path(d, 'args.txt').read_text() if checker and Path(d, 'args.txt').exists() else ''
        return done.returncode, done.stdout, args


class HtmlCheck(unittest.TestCase):
    def test_valid_pages_pass(self):
        code, out, _ = run(['index.html', 'std/index.html'])
        self.assertEqual(code, 0, out)
        self.assertIn('2 pages checked, 0 errors', out)

    def test_an_error_names_page_and_line(self):
        code, out, _ = run(['index.html', 'docs/bad.html'])
        self.assertEqual(code, 1)
        self.assertIn('::error::html: docs/bad.html:3: Duplicate ID.', out)

    def test_the_book_is_not_read(self):
        code, out, args = run(['index.html', 'book/bad.html'])
        self.assertEqual(code, 0, out)
        self.assertNotIn('book', args)

    def test_no_checker_is_a_skip_and_fails_when_required(self):
        code, out, _ = run(['index.html'], checker=False)
        self.assertEqual(code, 0)
        self.assertIn('SKIP html-valid reason=no-validator', out)
        code, out, _ = run(['index.html'], checker=False, require=True)
        self.assertEqual(code, 1)


if __name__ == '__main__':
    unittest.main()
