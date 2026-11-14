#!/usr/bin/env python3
"""Tests for lint_numbers.py: python3 -I paper/test_lint_numbers.py"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lint_numbers  # noqa: E402

# Every form that must be flagged (bypass attempts).
BYPASSES = [
    r"rose by 12\%.",
    r"rose by 12 \%.",
    r"rose by 12\,\%.",
    r"rose by 12~\%.",
    r"rose by 12\;\%.",
    r"rose by 12\:\%.",
    r"rose by 12\ \%.",
    r"p99 was 12~ms.",
    r"p99 was 12\,ms.",
    r"p99 was 12 ms.",
    r"p99 was 3.5 us.",
    r"p99 was 3.5\,\mu s.",
    r"p99 was 3.5\,\textmu s.",
    "p99 was 3.5 µs.",
    r"p99 was 40 ns.",
    r"about 1.5$\times$ slower.",
    r"about 1.5\times slower.",
    r"about 1.5 $\times$ slower.",
    r"about 12x slower.",
    r"up 12 percent.",
    r"up 12 pp.",
    r"at 20k req/s.",
    r"at 20000 req/s.",
    r"at 4500 IOPS.",
    r"needs 2 cores.",
    r"\SI{12}{\percent}",
    r"\SI{3}{ms}",
    r"\num{12}",
    r"\qty{3}{\milli\second}",
    "rose by 12\n\\% under perf.",
    "p99 was 12\nms.",
    "p99 was 12~\n  ms.",
]

# Added after approval: one case per extra form, each its own subtest.
MORE_BYPASSES = [
    r"p99 was 12~\si{ms}.",
    r"p99 was 12 \unit{ms}.",
    r"p99 was 12~\mathrm{ms}.",
    r"p99 was 12 \text{ms}.",
    r"rose by 12 \text{\%}.",
    r"rose by 12\textpercent.",
    r"rose by 12~{\%}.",
    r"rose by 12\hspace{2pt}\%.",
    r"p99 was 12\hspace*{1em}ms.",
    r"about 12 x slower.",
    r"p99 was 12 milliseconds.",
    r"p99 was 1 millisecond.",
    r"rose by 12 per cent.",
    r"rose by 12 per~cent.",
    r"rose by 12 percent.",
    r"at 5000 requests per second.",
    r"at 5000 requests~per~second.",
    r"at 1e3 req/s.",
    r"at 1.5e3 req/s.",
]

# Everything that must pass.
CLEAN = [
    r"CPU rose by \NUM{nginxPerfWideCpuEffectMax}\,\%.",
    r"\NUM{redisE4P99}~ms",
    "We used Python 3.14.",
    "Cells E1--E4 and E1–E4 are shown.",
    "See IEEE 754.",
    "Measured in 2026.",
    r"See Section 5 and Table 3.",
    r"RQ1 asks about perf.",
    r"% a comment mentioning 12\% and 3 ms and 8 cores",
    r"Text. % 12\% in a trailing comment",
    r"The laptop has 8 cores. % lint: ok (setup fact)",
    "A line with 12\\%. % lint: ok (reason)",
    r"Replace x by y in the model, with a 2nd pass.",
    r"The per-cell tests use a one-sided rule.",
    r"A requests-per-second figure is \NUM{nginxCapacity}.",
]


class LintTest(unittest.TestCase):
    def test_every_bypass_is_flagged(self):
        for text in BYPASSES:
            with self.subTest(text=text):
                self.assertTrue(lint_numbers.offences(text), text)

    def test_extra_bypasses_are_flagged(self):
        for text in MORE_BYPASSES:
            with self.subTest(text=text):
                self.assertTrue(lint_numbers.offences(text), text)

    def test_every_clean_case_passes(self):
        for text in CLEAN:
            with self.subTest(text=text):
                self.assertEqual(lint_numbers.offences(text), [], text)

    def test_cores_flagged_then_exempt(self):
        self.assertEqual(len(lint_numbers.offences("The laptop has 8 cores.")), 1)
        self.assertEqual(lint_numbers.offences("The laptop has 8 cores. % lint: ok (setup)"), [])

    def test_line_number_of_split_unit(self):
        text = "First line.\nSecond line rose by 12\n\\% overall.\n"
        self.assertEqual([n for n, _ in lint_numbers.offences(text)], [2])

    def test_exemption_is_per_line(self):
        text = "8 cores. % lint: ok (setup)\nand 9 cores here.\n"
        self.assertEqual([n for n, _ in lint_numbers.offences(text)], [2])

    def test_exit_code(self):
        """Run the lint as a program on a temporary copy: 1 with an offence, 0 without."""
        import shutil
        import subprocess
        import tempfile
        here = os.path.dirname(os.path.abspath(__file__))
        for text, want in (("CPU rose by 12 cores.\n", 1), ("A clean line.\n", 0)):
            with self.subTest(want=want), tempfile.TemporaryDirectory() as tmp:
                shutil.copy(os.path.join(here, "lint_numbers.py"), tmp)
                os.mkdir(os.path.join(tmp, "sections"))
                with open(os.path.join(tmp, "sections", "x.tex"), "w", encoding="utf-8") as f:
                    f.write(text)
                res = subprocess.run([sys.executable, "-I", os.path.join(tmp, "lint_numbers.py")],
                                     capture_output=True, text=True)
                self.assertEqual(res.returncode, want, res.stdout)

    def test_real_sections_clean(self):
        here = os.path.dirname(os.path.abspath(__file__))
        for name in os.listdir(os.path.join(here, "sections")):
            with open(os.path.join(here, "sections", name), encoding="utf-8") as f:
                self.assertEqual(lint_numbers.offences(f.read()), [], name)


if __name__ == "__main__":
    unittest.main()
