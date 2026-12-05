#!/usr/bin/env python3
"""deployed-equals-checked: the served site is the build CI checked, file for file.

    python3 scripts/check-deployed.py SERVED CHECKED

CHECKED is a directory holding the checked build (the build job's dist/, as
its tarball unpacks). SERVED is either a directory (a staged release, as a
rehearsed deploy leaves it) or an https:// base URL (the live site). Every
file of CHECKED, the book and the binaries included, must be served with the
same SHA-256; a served directory may hold no file the checked build lacks.

Prints `FAIL deployed-equals-checked <path>: <why>` per finding and a
summary line. Exit status 1 on any finding, 2 when SERVED cannot be read at
all, 0 otherwise.
"""
import concurrent.futures
import hashlib
import sys
import urllib.error
import urllib.request
from pathlib import Path


def digest(data):
    return hashlib.sha256(data).hexdigest()


def files(root):
    return sorted(p.relative_to(root).as_posix() for p in root.rglob('*') if p.is_file())


def fetch(base, rel):
    """The served bytes at BASE/REL, or None when the server answers 404."""
    request = urllib.request.Request(base.rstrip('/') + '/' + rel, headers={
        'User-Agent': 'wolf-web deployed-equals-checked', 'Cache-Control': 'no-cache'})
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.read()
    except urllib.error.HTTPError as err:
        if err.code == 404:
            return None
        raise


def check(served, checked, out=print):
    checked = Path(checked)
    if not checked.is_dir():
        out('FAIL deployed-equals-checked %s: the checked build is not a directory' % checked)
        return 2
    wanted = files(checked)
    findings = []

    def compare(rel, got):
        want = (checked / rel).read_bytes()
        if got is None:
            findings.append((rel, 'not served'))
        elif got != want:
            findings.append((rel, 'served %s (%d bytes), checked %s (%d bytes)' % (
                digest(got)[:12], len(got), digest(want)[:12], len(want))))

    if served.startswith('https://'):
        try:
            with concurrent.futures.ThreadPoolExecutor(8) as pool:
                for rel, got in zip(wanted, pool.map(lambda r: fetch(served, r), wanted)):
                    compare(rel, got)
        except (urllib.error.URLError, OSError) as err:
            out('FAIL deployed-equals-checked %s: cannot be read: %s' % (served, err))
            return 2
    else:
        root = Path(served)
        if not root.is_dir():
            out('FAIL deployed-equals-checked %s: the served tree is not a directory' % served)
            return 2
        for rel in wanted:
            path = root / rel
            compare(rel, path.read_bytes() if path.is_file() else None)
        for rel in sorted(set(files(root)) - set(wanted)):
            findings.append((rel, 'served, but not in the checked build'))
    for rel, why in sorted(findings):
        out('FAIL deployed-equals-checked %s: %s' % (rel, why))
    out('deployed-equals-checked: %d files of the checked build compared with %s, %d finding(s)'
        % (len(wanted), served, len(findings)))
    return 1 if findings else 0


if __name__ == '__main__':
    if len(sys.argv) != 3:
        sys.exit('usage: check-deployed.py SERVED CHECKED')
    sys.exit(check(sys.argv[1], sys.argv[2]))
