#!/usr/bin/env python3
"""Refuse result-like numbers typed into the paper's prose: python3 -I paper/lint_numbers.py

A result-like number is a decimal number followed by a unit (%, ms, cores, req/s, IOPS, ns, x).
Results must come from \\NUM{...} macros (analysis/paper_tex.py). Allowed: numbers in comments,
in generated/ files, and on lines ending with the marker "% lint: ok (<reason>)", for setup facts
such as "8 cores" or "120 s" that are inputs, not results.
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
UNIT = re.compile(r"(?<![\\\w{])[+-]?\d+(\.\d+)?\s*(\\,)?\s*(\\%|ms\b|cores?\b|req/s|IOPS\b|ns\b|\\times)")


def offences(text):
    out = []
    for i, line in enumerate(text.splitlines(), 1):
        if "% lint: ok" in line:
            continue
        body = re.split(r"(?<!\\)%", line, maxsplit=1)[0]
        for m in UNIT.finditer(body):
            out.append((i, m.group(0)))
    return out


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
