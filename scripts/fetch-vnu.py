#!/usr/bin/env python3
"""Fetch the Nu Html Checker's jar for scripts/check-html.py: print its path.

scripts/vnu.txt pins a versioned package of the checker, which its registry
never changes once published, by two digests: the package's and the jar's
inside it. The jar is kept in --cache under its digest; a cached jar is
used only when its bytes are the pin's, so most runs fetch nothing.

A fetch is bounded (VNU_FETCH_TIMEOUT seconds, default 60, for each read)
and tried VNU_FETCH_TRIES times (default 3) with VNU_FETCH_PAUSE seconds
(default 10) between. An HTTP 404 is not retried: the pinned version is
gone, which only a new pin answers. Exit 0 with the jar's path on stdout;
1 on a digest that is not the pin's, a missing jar or a 404 (FAIL vnu: …);
75 when the registry does not answer after every try (FETCH-FAILURE vnu: …),
which is a fetch failure, not a verdict on the pages; 2 on a bad pin.

    scripts/fetch-vnu.py [--pin scripts/vnu.txt] --cache DIR
"""
import argparse
import hashlib
import io
import os
import sys
import tarfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MEMBER = 'package/build/dist/vnu.jar'
FETCH_FAILURE = 75


def fail(message, code=1):
    print('FAIL vnu: ' + message, file=sys.stderr, flush=True)
    raise SystemExit(code)


def read_pin(path):
    pin = {}
    for line in path.read_text().splitlines():
        if line.strip() and not line.startswith('#'):
            key, _, value = line.partition(' ')
            pin[key] = value.strip()
    for field in ('version', 'url', 'package_sha256', 'sha256'):
        if not pin.get(field):
            fail('%s names no %s' % (path, field), 2)
    url = urllib.parse.urlsplit(pin['url'])
    if url.scheme != 'https' and not (url.scheme == 'http' and url.hostname == '127.0.0.1'):
        fail('%s must be fetched over https: %s' % (path, pin['url']), 2)
    return pin


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def fetch(url):
    timeout = float(os.environ.get('VNU_FETCH_TIMEOUT', '60'))
    tries = int(os.environ.get('VNU_FETCH_TRIES', '3'))
    pause = float(os.environ.get('VNU_FETCH_PAUSE', '10'))
    last = 'no try made'
    for n in range(1, tries + 1):
        try:
            with urllib.request.urlopen(url, timeout=timeout) as response:
                return response.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                fail('HTTP 404 for %s: the pinned version is gone; it needs a new pin' % url)
            last = 'HTTP %d' % e.code
        except (urllib.error.URLError, OSError) as e:
            last = str(getattr(e, 'reason', e))
        print('fetch-vnu: try %d of %d failed (%s)%s' % (n, tries, last, '; trying again' if n < tries else ''),
              file=sys.stderr, flush=True)
        if n < tries:
            time.sleep(pause)
    print('FETCH-FAILURE vnu: %s did not answer after %d tries (%s); this is a fetch failure, '
          'not a verdict on the pages' % (url, tries, last), file=sys.stderr, flush=True)
    raise SystemExit(FETCH_FAILURE)


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--pin', type=Path, default=ROOT / 'scripts' / 'vnu.txt')
    p.add_argument('--cache', type=Path, required=True)
    a = p.parse_args()
    pin = read_pin(a.pin)
    jar = a.cache / ('vnu-%s.jar' % pin['sha256'])
    if jar.is_file():
        if sha256(jar.read_bytes()) == pin['sha256']:
            print('fetch-vnu: the cached jar is the pinned %s' % pin['version'], file=sys.stderr)
            print(jar)
            return 0
        print("fetch-vnu: REFUSED the cached jar: its bytes are not the pin's; fetching again", file=sys.stderr)
        jar.unlink()
    data = fetch(pin['url'])
    if sha256(data) != pin['package_sha256']:
        fail("the package's sha256 is %s, the pin's %s (%s)" % (sha256(data), pin['package_sha256'], pin['url']))
    try:
        with tarfile.open(fileobj=io.BytesIO(data), mode='r:gz') as t:
            member = t.getmember(MEMBER)
            if not member.isfile():
                raise KeyError(MEMBER)
            body = t.extractfile(member).read()
    except (KeyError, tarfile.TarError):
        fail('the package holds no %s' % MEMBER)
    if sha256(body) != pin['sha256']:
        fail("the jar's sha256 is %s, the pin's %s" % (sha256(body), pin['sha256']))
    a.cache.mkdir(parents=True, exist_ok=True)
    partial = jar.with_suffix('.partial')
    partial.write_bytes(body)
    os.replace(partial, jar)
    print('fetch-vnu: fetched the pinned %s and held it to both digests' % pin['version'], file=sys.stderr)
    print(jar)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
