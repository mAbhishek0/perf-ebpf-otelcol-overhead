#!/usr/bin/env python3
"""Refuse result-like numbers typed into the paper's prose: python3 -I paper/lint_numbers.py

This lint is a safety net, not a proof. It catches the common ways a result number gets typed
into prose, but an unusual spelling can still slip through. The real rule is that every result
comes from \\NUM{...} (analysis/paper_tex.py), and that is checked by reading the text.

Each file in paper/sections/ is scanned as a whole (so a number at a line end with its unit on
the next line is caught), and the line number of the number is reported.

Flagged:
  * a number (decimal, optionally in exponent form such as 1e3, optionally with a trailing k as
    in 20k) followed by one of these units: \\%, {\\%}, \\textpercent, percent, per cent, pp, ms,
    us, ns, milliseconds (also micro- and nano-), a micro sign or \\mu or \\textmu followed by s,
    cores, core, IOPS, req/s, "requests per second", or a times sign (\\times, with or without $);
  * the same units wrapped in \\text{..}, \\textrm{..}, \\textnormal{..}, \\mathrm{..} or \\mbox{..};
  * \\si{..} or \\unit{..} right after a number;
  * between the number and the unit, any of: nothing, ~, whitespace (including a line break),
    the spacing commands \\, \\; \\: \\! and "\\ " (backslash space), and \\hspace{..};
  * a number followed by x, with or without a space (12x, 12 x);
  * the siunitx macros \\SI, \\SIrange, \\num, \\numrange, \\qty, \\ang (a typed value in disguise).
Allowed: \\NUM{...} (the macro name is not \\num), numbers with no unit (Python 3.14, E1, IEEE 754,
years, section numbers), and everything after an unescaped % (a LaTeX comment).
Exemption: a line containing "% lint: ok (<reason>)" is skipped; use it for setup facts such as
"8 cores" that are inputs, not results. A bare "s" for seconds ("120 s") is not covered.
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))

NUMBER = r"(?<![\w.\\])[+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?k?"
SEP = r"(?:[~\s]|\\[,;:! ]|\\hspace\*?\{[^}]*\})*"
BARE = (r"(?:\\%|\{\\%\}|\\textpercent|\$?\\times\$?"
        r"|(?:percent|pp|ms|us|ns|cores?|IOPS|req/s"
        r"|(?:milli|micro|nano)?seconds?|per(?:~|\s)*cent"
        r"|requests?(?:~|\s)+per(?:~|\s)+second)(?![A-Za-z])"
        r"|(?:µ|\\(?:text)?mu)\s*s(?![A-Za-z]))")
WRAP = r"\\(?:text|textrm|textnormal|mathrm|mbox)\s*\{\s*"
UNIT = r"(?:(?:" + WRAP + r")?" + BARE + r"|\\(?:si|unit)\s*\{)"
PATTERN = re.compile(NUMBER + SEP + r"(?:" + UNIT + r"|x(?!\w))")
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
