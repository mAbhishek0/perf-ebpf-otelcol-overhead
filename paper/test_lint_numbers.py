#!/usr/bin/env python3
"""Tests for lint_numbers.py: python3 -I paper/test_lint_numbers.py"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lint_numbers  # noqa: E402


class LintTest(unittest.TestCase):
    def test_flags_typed_percent(self):
        self.assertEqual(len(lint_numbers.offences(r"CPU rose by 12\,\% under perf.")), 1)
        self.assertEqual(len(lint_numbers.offences(r"CPU rose by 12 \% under perf.")), 1)

    def test_flags_other_units(self):
        self.assertEqual(len(lint_numbers.offences("p99 was 3.5 ms at 20000 req/s.")), 2)

    def test_passes_num_macro(self):
        self.assertEqual(lint_numbers.offences(r"CPU rose by \NUM{nginxPerfWideCpuEffectMax}\,\%."), [])

    def test_passes_marked_line(self):
        self.assertEqual(lint_numbers.offences(r"The laptop has 8 cores. % lint: ok (setup fact)"), [])

    def test_passes_comment(self):
        self.assertEqual(lint_numbers.offences(r"% note: 12\% was seen"), [])

    def test_real_sections_clean(self):
        # no section file may hold an offence right now
        here = os.path.dirname(os.path.abspath(__file__))
        for name in os.listdir(os.path.join(here, "sections")):
            with open(os.path.join(here, "sections", name), encoding="utf-8") as f:
                self.assertEqual(lint_numbers.offences(f.read()), [], name)


if __name__ == "__main__":
    unittest.main()
