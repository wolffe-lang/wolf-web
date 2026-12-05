#!/usr/bin/env python3
"""Hold every page the site writes to the HTML standard, with the Nu checker.

    python3 scripts/check-html.py [--require] DIST

Checks every .html file under DIST except the book's (book/ is mdBook's
output in the book's own theme, and its markup is the book's to own).
Errors fail; warnings are not read.

The checker comes from the environment: VNU names a `vnu` executable (the
self-contained build the Nu project publishes for each platform), or
VNU_JAR names the `vnu.jar` that CI downloads and checks against
scripts/vnu.txt, run with the `java` on PATH. With neither, the check
prints `SKIP html-valid reason=no-validator`, which is not a pass; with
--require (as CI runs it) a missing checker fails.

Prints `::error::html: PATH:LINE: MESSAGE` per error.
Exit status: 1 on an error or a required checker missing, 0 otherwise.
"""
import os
import re
import subprocess
import sys
from pathlib import Path

GNU = re.compile(r'^"?(?:file:)?(?P<path>[^":]+)"?:(?P<line>\d+)(?:\.\d+)?(?:-\d+(?:\.\d+)?)?: (?P<kind>[a-z ]+): (?P<msg>.*)$')


def command():
    if os.environ.get('VNU'):
        return [os.environ['VNU']]
    if os.environ.get('VNU_JAR'):
        return ['java', '-jar', os.environ['VNU_JAR']]
    return None


def main(argv):
    args = argv[1:]
    require = '--require' in args
    args = [a for a in args if a != '--require']
    if len(args) != 1:
        print('usage: check-html.py [--require] DIST', file=sys.stderr)
        return 2
    dist = Path(args[0]).resolve()
    pages = sorted(p for p in dist.rglob('*.html') if p.relative_to(dist).parts[0] != 'book')
    run = command()
    if run is None:
        print('SKIP html-valid reason=no-validator')
        return 1 if require else 0
    errors = 0
    for start in range(0, len(pages), 200):
        batch = [str(p) for p in pages[start:start + 200]]
        done = subprocess.run(run + ['--errors-only', '--format', 'gnu', '--exit-zero-always'] + batch,
                              capture_output=True, text=True)
        for line in (done.stderr + done.stdout).splitlines():
            m = GNU.match(line.strip())
            if not m:
                continue
            path = Path(m['path'])
            where = path.relative_to(dist) if path.is_absolute() and dist in path.parents else path
            print('::error::html: %s:%s: %s' % (where, m['line'], m['msg']))
            errors += 1
        if done.returncode != 0:
            print('::error::html: the checker exited %d' % done.returncode)
            errors += 1
    print('html: %d pages checked, %d errors' % (len(pages), errors))
    return 1 if errors else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
