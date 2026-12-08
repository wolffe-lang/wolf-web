#!/usr/bin/env python3
"""registry-copy: the registry's prose is written for this site, not copied from the projects' READMEs.

    python3 scripts/check-registry-copy.py [--cache DIR] [--words N]

Each entry in data/projects.json records `readme`, the commit of its
project's README.md that the entry was last re-read against. This fetches
that README at that commit, read-only and without a token, from
raw.githubusercontent.com, and finds every run of N words (six by default)
that the entry's own prose shares with it: the lede, the about paragraphs,
the notes, the channel lines, what it is held to, and what each linked
document is. Code spans and link targets are not prose and are left out;
case and punctuation do not count. A licence's title and the install and
source lines are not checked: those are names and commands, the same
everywhere by design.

A README that cannot be fetched is a finding, never a pass. With --cache, a
README already fetched is read from DIR/<repo>-<commit>.md, and one fetched
now is kept there.

Prints `FAIL registry-copy <repo> <field>: "<shared words>"` per run, then a
summary. Exit status 1 on any finding, 0 otherwise.
"""
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / 'data/projects.json'
RAW = 'https://raw.githubusercontent.com/wolffe-lang/%s/%s/README.md'


def words(text):
    """The words of a piece of prose: code spans and link targets out, lower case, punctuation dropped."""
    text = re.sub(r'`[^`]*`', ' ', text)
    text = re.sub(r'\]\([^)]*\)', ']', text)
    return readme_words(text)


def readme_words(text):
    """Every word of a README, code and all: prose copied from a README's code is still copied."""
    return re.findall(r"[a-z0-9]+(?:'[a-z]+)?", text.lower().replace('\u2019', "'"))


def shared_runs(prose, readme, n):
    """Each maximal run of N or more consecutive words of PROSE that also stands, N words at a time, in README."""
    grams = {tuple(readme[i:i + n]) for i in range(len(readme) - n + 1)}
    runs, i = [], 0
    while i <= len(prose) - n:
        if tuple(prose[i:i + n]) in grams:
            j = i + n
            while j < len(prose) and tuple(prose[j - n + 1:j + 1]) in grams:
                j += 1
            runs.append(' '.join(prose[i:j]))
            i = j
        else:
            i += 1
    return runs


def fields(e):
    out = [('lede', e.get('lede', ''))]
    out += [('about[%d]' % i, p) for i, p in enumerate(e.get('about', []))]
    out += [('status.note', e.get('status', {}).get('note', '')), ('pax.note', e.get('pax', {}).get('note', ''))]
    out += [('held_to', e.get('held_to', '')), ('source.note', e.get('source', {}).get('note', ''))]
    out += [('channels[%d].how' % i, c.get('how', '')) for i, c in enumerate(e.get('channels', []))]
    out += [('docs[%d].what' % i, d.get('what', '')) for i, d in enumerate(e.get('docs', []))]
    return [(f, t) for f, t in out if t]


def fetch(repo, commit, cache=None, tries=3):
    if cache is not None:
        kept = Path(cache) / ('%s-%s.md' % (repo, commit))
        if kept.is_file():
            return kept.read_text(errors='replace')
    last = None
    for attempt in range(tries):
        try:
            request = urllib.request.Request(RAW % (repo, commit), headers={'User-Agent': 'registry-copy-check'})
            with urllib.request.urlopen(request, timeout=30) as response:
                text = response.read().decode('utf-8', 'replace')
            if cache is not None:
                Path(cache).mkdir(parents=True, exist_ok=True)
                (Path(cache) / ('%s-%s.md' % (repo, commit))).write_text(text)
            return text
        except OSError as err:
            last = err
            if attempt + 1 < tries:
                time.sleep(2 * (attempt + 1))
    raise OSError(str(last))


def check(registry, get, n=6, out=print):
    findings, readmes = [], 0
    for e in registry.get('entries', []):
        repo, commit = e.get('repo'), e.get('readme')
        if not commit:
            findings.append((repo, 'readme', 'names no README commit'))
            continue
        try:
            readme = readme_words(get(repo, commit))
        except OSError as err:
            findings.append((repo, 'readme', 'its README at %s cannot be fetched: %s' % (commit[:12], err)))
            continue
        readmes += 1
        for field, text in fields(e):
            for run in shared_runs(words(text), readme, n):
                findings.append((repo, field, '"%s"' % run))
    for repo, field, why in findings:
        out('FAIL registry-copy %s %s: %s' % (repo, field, why))
    out('registry-copy: %d entries against %d README(s) at their recorded commits, runs of %d words, %d finding(s)'
        % (len(registry.get('entries', [])), readmes, n, len(findings)))
    return 1 if findings else 0


def main(argv):
    cache = argv[argv.index('--cache') + 1] if '--cache' in argv else None
    n = int(argv[argv.index('--words') + 1]) if '--words' in argv else 6
    try:
        registry = json.loads(REGISTRY.read_text())
    except (OSError, ValueError) as err:
        print('FAIL registry-copy %s: cannot be read as JSON: %s' % (REGISTRY.relative_to(ROOT), err))
        return 1
    return check(registry, lambda repo, commit: fetch(repo, commit, cache), n)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
