#!/usr/bin/env python3
"""Hold the site's colour tokens to their contrast, in both themes.

    python3 scripts/check-contrast.py [STYLESHEET]

Reads the light tokens from the stylesheet's first `:root { … }` and the dark
ones from the `:root` inside `@media (prefers-color-scheme: dark)`, and
measures every pair the site puts together (WCAG 2 relative luminance). The
tokens live in site/shared.css, the block both sites share, so that is the
file it reads unless told otherwise. Text needs 4.5:1, body text 7:1; a focus
ring, a caret, a state rule or the rule beside a program needs 3:1 against the
ground it sits on. `--rule` draws hairlines that carry no meaning, and is held
to nothing.

Prints the table, then `::error::contrast: …` for each pair below its floor.
Exit status: 1 on a pair below its floor, 2 on a token the table names that
the stylesheet does not define, 0 otherwise.
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# (foreground, ground, floor, where the stylesheet puts them together)
PAIRS = [
    ('ink', 'paper', 7.0, 'body text'),
    ('ink', 'code', 7.0, 'code, buttons, the editor'),
    ('muted', 'paper', 4.5, 'subtitles, notes, footers, index descriptions'),
    ('muted', 'code', 4.5, 'line numbers, verdict keys'),
    ('link', 'paper', 4.5, 'links'),
    ('link', 'code', 4.5, 'links in banners'),
    ('ok', 'paper', 4.5, 'state text: available'),
    ('warn', 'paper', 4.5, 'state text: prepared; a declined sample in a note'),
    ('bad', 'paper', 4.5, 'state text: refused'),
    ('warn', 'code', 4.5, 'warning output'),
    ('bad', 'code', 4.5, 'diagnostic output'),
    ('link', 'paper', 3.0, 'focus outline'),
    ('link', 'code', 3.0, 'editor focus ring and carets'),
    ('edge', 'paper', 3.0, 'the rule beside a program, table-head rule, button edge'),
    ('ok', 'code', 3.0, 'verdict rule: ok'),
    ('warn', 'code', 3.0, 'verdict and banner rule: declined'),
    ('bad', 'code', 3.0, 'verdict and banner rule: fault'),
]


def luminance(colour):
    h = colour.lstrip('#')
    if len(h) == 3:
        h = ''.join(c * 2 for c in h)
    channels = []
    for i in (0, 2, 4):
        c = int(h[i:i + 2], 16) / 255
        channels.append(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4)
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


def ratio(a, b):
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def tokens(css):
    """(light, dark) dicts of the hex tokens, or None for a theme not found."""
    def grab(block):
        return dict(re.findall(r'--([a-z-]+):\s*(#[0-9a-fA-F]{3}(?:[0-9a-fA-F]{3})?)\s*;', block))
    light = re.search(r':root\s*\{(.*?)\}', css, re.S)
    dark = re.search(r'prefers-color-scheme:\s*dark\)\s*\{\s*:root\s*\{(.*?)\}', css, re.S)
    return (grab(light.group(1)) if light else None, grab(dark.group(1)) if dark else None)


def check(css, out=print):
    light, dark = tokens(css)
    failed, missing = 0, 0
    for theme, t in (('light', light), ('dark', dark)):
        if t is None:
            out('::error::contrast: the stylesheet has no %s :root block' % theme)
            missing += 1
            continue
        for fg, bg, floor, where in PAIRS:
            if fg not in t or bg not in t:
                out('::error::contrast: %s lacks --%s or --%s' % (theme, fg, bg))
                missing += 1
                continue
            got = ratio(t[fg], t[bg])
            out('  %-5s --%-6s on --%-7s %5.2f:1  floor %.1f  %s' % (theme, fg, bg, got, floor, where))
            if got < floor:
                out('::error::contrast: %s --%s on --%s is %.2f:1, needs %.1f:1 (%s)' % (
                    theme, fg, bg, got, floor, where))
                failed += 1
    return 2 if missing else (1 if failed else 0)


def main(argv):
    path = Path(argv[1]) if len(argv) > 1 else ROOT / 'site/shared.css'
    if not path.is_file():
        print('::error::contrast: %s is missing, so no token is measured' % path)
        return 2
    code = check(path.read_text())
    print('contrast: %d pairs in two themes, %s' % (len(PAIRS), 'all at or above their floors' if code == 0 else 'not all held'))
    return code


if __name__ == '__main__':
    sys.exit(main(sys.argv))
