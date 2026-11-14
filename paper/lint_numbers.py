#!/usr/bin/env python3
"""Refuse result-like numbers typed into the paper's prose: python3 -I paper/lint_numbers.py

Results must come from \\NUM{...} macros (analysis/paper_tex.py). Each file in paper/sections/
is scanned as a whole (so a number at a line end with its unit on the next line is caught), and
the line number of the number is reported.

Flagged:
  * a number (decimal, optionally with a trailing k as in 20k) followed by one of these units:
    \\%, percent, pp, ms, us, ns, a micro sign or \\mu or \\textmu followed by s, cores, core,
    IOPS, req/s, or a times sign (\\times, with or without surrounding $);
  * between the number and the unit, any of: nothing, ~, whitespace (including a line break),
    or the spacing commands \\, \\; \\: \\! and "\\ " (backslash space);
  * a number directly followed by x, as in 12x;
  * the siunitx macros \\SI, \\SIrange, \\num, \\numrange, \\qty, \\ang (a typed value in disguise).
Allowed: \\NUM{...} (the macro name is not \\num), numbers with no unit (Python 3.14, E1, IEEE 754,
years, section numbers), and everything after an unescaped % (a LaTeX comment).
Exemption: a line containing "% lint: ok (<reason>)" is skipped; use it for setup facts such as
"8 cores" or "120 s" that are inputs, not results. Seconds ("120 s") are not covered at all.
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))

NUMBER = r"(?<![\w.\\])[+-]?\d+(?:\.\d+)?k?"
SEP = r"(?:[~\s]|\\[,;:! ])*"
UNIT = (r"(?:\\%|\$?\\times\$?"
        r"|(?:percent|pp|ms|us|ns|cores?|IOPS|req/s)(?![A-Za-z])"
        r"|(?:µ|\\(?:text)?mu)\s*s(?![A-Za-z]))")
PATTERN = re.compile(NUMBER + r"(?:" + SEP + UNIT + r"|x(?!\w))")
MACRO = re.compile(r"\\(?:SIrange|SI|numrange|num|qty|ang)(?![A-Za-z])")


def offences(text):
    """Return a list of (line number, matched text) for every typed result-like number."""
    lines = []
    for line in text.splitlines():
        if "% lint: ok" in line:
            lines.append("")
        else:
            lines.append(re.sub(r"(?<!\\)%.*", "", line))
    body = "\n".join(lines)
    out = []
    for rx in (PATTERN, MACRO):
        for m in rx.finditer(body):
            out.append((body.count("\n", 0, m.start()) + 1, " ".join(m.group(0).split())))
    return sorted(out)


def main():
    bad = 0
    for name in sorted(os.listdir(os.path.join(HERE, "sections"))):
        with open(os.path.join(HERE, "sections", name), encoding="utf-8") as f:
            for line, hit in offences(f.read()):
                print(f"sections/{name}:{line}: typed number '{hit}' - use \\NUM{{...}} or mark '% lint: ok (reason)'")
                bad += 1
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
