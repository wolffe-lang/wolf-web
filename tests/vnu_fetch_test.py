"""scripts/fetch-vnu.py: the Nu checker's jar, fetched from a versioned
package that cannot move under its pin, held to two digests, and cached.

Rows, against a local HTTP server (nothing leaves the machine):
  good          the package is fetched, its sha256 and the jar's both match,
                and the jar lands in the cache under its digest
  package-digest a package whose sha256 is not the pin's fails by name
  jar-digest    a jar whose sha256 is not the pin's fails by name
  no-jar        a package without the jar fails by name
  gone          an HTTP 404 fails by name at once: the pinned version is gone
  server-error  an HTTP 500 is retried, then named as a fetch failure (75)
  stall         a server that never answers is ended at the bound, retried,
                then named as a fetch failure (75)
  cached        a cached jar under the pin's digest is used without a fetch
  stale-cache   a cached jar whose bytes are not the pin's is refused and
                fetched again
  remote-http   a plain-http URL to any host but this machine is refused
  repo-pin      scripts/vnu.txt names a versioned registry tarball over https,
                never a `latest` that moves, with both digests
  wiring        CI fetches through this script, caches by the pin, and
                downloads no jar itself
"""
import hashlib
import http.server
import io
import os
import re
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FETCH = ROOT / 'scripts' / 'fetch-vnu.py'
JAR = b'PK\x03\x04 a stand-in jar ' + b'x' * 64


def package(jar=JAR, member='package/build/dist/vnu.jar'):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode='w:gz') as t:
        info = tarfile.TarInfo(member)
        info.size = len(jar)
        t.addfile(info, io.BytesIO(jar))
    return buf.getvalue()


def sha(b):
    return hashlib.sha256(b).hexdigest()


class Server:
    def __init__(self, case, body=b'', status=200, stall=False):
        self.hits = 0
        server = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                server.hits += 1
                if stall:
                    time.sleep(30)
                    return
                self.send_response(status)
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass

        self.httpd = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.httpd.daemon_threads = True
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        case.addCleanup(self.httpd.server_close)
        case.addCleanup(self.httpd.shutdown)
        self.url = 'http://127.0.0.1:%d/vnu-jar/-/vnu-jar-26.11.28.tgz' % self.httpd.server_address[1]


class Fetch(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix='vnu-fetch-test.'))
        self.addCleanup(subprocess.run, ['rm', '-rf', str(self.dir)])
        self.cache = self.dir / 'cache'

    def pin(self, url, package_sha, jar_sha):
        p = self.dir / 'vnu.txt'
        p.write_text('# test pin\nversion 26.11.28\nurl %s\npackage_sha256 %s\nsha256 %s\n' % (url, package_sha, jar_sha))
        return p

    def run_fetch(self, pin, timeout='1', tries='2', pause='0'):
        env = dict(os.environ, VNU_FETCH_TIMEOUT=timeout, VNU_FETCH_TRIES=tries, VNU_FETCH_PAUSE=pause)
        started = time.monotonic()
        p = subprocess.run([sys.executable, '-I', str(FETCH), '--pin', str(pin), '--cache', str(self.cache)],
                           capture_output=True, text=True, env=env, timeout=120)
        p.seconds = time.monotonic() - started
        p.all = p.stdout + p.stderr
        return p

    def test_good_package_lands_in_the_cache(self):
        body = package()
        s = Server(self, body)
        p = self.run_fetch(self.pin(s.url, sha(body), sha(JAR)))
        self.assertEqual(p.returncode, 0, 'good\n' + p.all)
        jar = Path(p.stdout.strip().splitlines()[-1])
        self.assertEqual(sha(jar.read_bytes()), sha(JAR), 'good-jar-digest')
        self.assertTrue(str(jar).startswith(str(self.cache)), 'good-in-cache')

    def test_package_digest_fails_by_name(self):
        body = package()
        s = Server(self, body)
        p = self.run_fetch(self.pin(s.url, '0' * 64, sha(JAR)))
        self.assertEqual(p.returncode, 1, 'package-digest\n' + p.all)
        self.assertIn("FAIL vnu: the package's sha256", p.all, 'package-digest-named')

    def test_jar_digest_fails_by_name(self):
        body = package()
        s = Server(self, body)
        p = self.run_fetch(self.pin(s.url, sha(body), '1' * 64))
        self.assertEqual(p.returncode, 1, 'jar-digest\n' + p.all)
        self.assertIn("FAIL vnu: the jar's sha256", p.all, 'jar-digest-named')

    def test_package_without_the_jar_fails_by_name(self):
        body = package(member='package/README.md')
        s = Server(self, body)
        p = self.run_fetch(self.pin(s.url, sha(body), sha(JAR)))
        self.assertEqual(p.returncode, 1, 'no-jar\n' + p.all)
        self.assertIn('FAIL vnu: the package holds no package/build/dist/vnu.jar', p.all, 'no-jar-named')

    def test_gone_version_fails_at_once(self):
        s = Server(self, b'not found', status=404)
        p = self.run_fetch(self.pin(s.url, '0' * 64, '0' * 64), tries='3')
        self.assertEqual(p.returncode, 1, 'gone\n' + p.all)
        self.assertIn('FAIL vnu: HTTP 404', p.all, 'gone-named')
        self.assertEqual(s.hits, 1, 'gone-not-retried')

    def test_server_error_is_retried_then_named(self):
        s = Server(self, b'oops', status=500)
        p = self.run_fetch(self.pin(s.url, '0' * 64, '0' * 64), tries='3')
        self.assertEqual(p.returncode, 75, 'server-error\n' + p.all)
        self.assertIn('FETCH-FAILURE vnu', p.all, 'server-error-named')
        self.assertEqual(s.hits, 3, 'server-error-three-tries')

    def test_stalled_server_is_bounded(self):
        s = Server(self, stall=True)
        p = self.run_fetch(self.pin(s.url, '0' * 64, '0' * 64), timeout='1', tries='2')
        self.assertEqual(p.returncode, 75, 'stall\n' + p.all)
        self.assertIn('FETCH-FAILURE vnu', p.all, 'stall-named')
        self.assertLess(p.seconds, 20, 'stall-within-bound')

    def test_cached_jar_is_used_without_a_fetch(self):
        s = Server(self, b'', status=500)
        self.cache.mkdir()
        (self.cache / ('vnu-%s.jar' % sha(JAR))).write_bytes(JAR)
        p = self.run_fetch(self.pin(s.url, '0' * 64, sha(JAR)))
        self.assertEqual(p.returncode, 0, 'cached\n' + p.all)
        self.assertEqual(s.hits, 0, 'cached-no-fetch')

    def test_stale_cache_is_refused(self):
        body = package()
        s = Server(self, body)
        self.cache.mkdir()
        (self.cache / ('vnu-%s.jar' % sha(JAR))).write_bytes(b'other bytes')
        p = self.run_fetch(self.pin(s.url, sha(body), sha(JAR)))
        self.assertEqual(p.returncode, 0, 'stale-cache\n' + p.all)
        self.assertIn('REFUSED the cached jar', p.all, 'stale-cache-named')
        self.assertEqual(s.hits, 1, 'stale-cache-fetched-again')

    def test_remote_plain_http_is_refused(self):
        p = self.run_fetch(self.pin('http://example.org/vnu-jar-26.11.28.tgz', '0' * 64, '0' * 64))
        self.assertEqual(p.returncode, 2, 'remote-http\n' + p.all)
        self.assertIn('https', p.all, 'remote-http-named')

    def test_repository_pin_cannot_move(self):
        pin = dict(line.split(None, 1) for line in (ROOT / 'scripts/vnu.txt').read_text().splitlines()
                   if line.strip() and not line.startswith('#'))
        url = pin['url'].strip()
        self.assertRegex(url, r'^https://registry\.npmjs\.org/vnu-jar/-/vnu-jar-\d+\.\d+\.\d+\.tgz$', 'repo-pin-versioned')
        self.assertNotIn('latest', url, 'repo-pin-not-latest')
        self.assertIn('vnu-jar-%s.tgz' % pin['version'].strip(), url, 'repo-pin-version-is-the-url')
        for field in ('package_sha256', 'sha256'):
            self.assertRegex(pin[field].strip(), r'^[0-9a-f]{64}$', 'repo-pin-' + field)

    def test_ci_fetches_through_the_script(self):
        text = (ROOT / '.github/workflows/ci.yml').read_text()
        step = text.split('- name: the pages are valid HTML', 1)[1].split('\n      - name:', 1)[0]
        self.assertIn('python3 -I scripts/fetch-vnu.py', step, 'wiring-script')
        self.assertNotIn('curl', step, 'wiring-no-bare-download')
        self.assertRegex(text, r"key: vnu-\$\{\{ hashFiles\('scripts/vnu\.txt'\) \}\}", 'wiring-cache-key-is-the-pin')


if __name__ == '__main__':
    unittest.main(verbosity=2)
