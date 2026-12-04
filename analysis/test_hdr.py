#!/usr/bin/env python3
"""Tests for analysis/hdr.py: python3 -I analysis/test_hdr.py

Real inputs: analysis/tests/fixtures/memtier_<mech>_narrow_E4_B1.json (trimmed copies of the
memtier.json of L_redis_<mech>_narrow_E4_try1_B1, one per mechanism).
"""
import base64
import glob
import json
import os
import struct
import sys
import unittest
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import hdr  # noqa: E402

def load(p):
    with open(p) as f:
        return json.load(f)


FIX = sorted(glob.glob(os.path.join(HERE, "tests", "fixtures", "memtier_*_narrow_E4_B1.json")))


def encode(counts, digits=2, lowest=10, highest=600000000, norm=0):
    """Reference encoder (tests only): zigzag LEB128 with zero runs, V2 compressed."""
    out = bytearray()

    def put(v):
        z = (v << 1) ^ (v >> 63)
        while z > 0x7F:
            out.append((z & 0x7F) | 0x80)
            z >>= 7
        out.append(z)
    i = 0
    while i < len(counts):
        if counts[i] == 0:
            j = i
            while j < len(counts) and counts[j] == 0:
                j += 1
            put(-(j - i))
            i = j
        else:
            put(counts[i])
            i += 1
    inner = struct.pack(">iiiiqqd", 0x1C849313, len(out), norm, digits, lowest, highest, 1.0) + bytes(out)
    z = zlib.compress(inner)
    return base64.b64encode(struct.pack(">II", 0x1C849314, len(z)) + z).decode()


class T(unittest.TestCase):
    def test_fixtures_exist(self):
        self.assertEqual(len(FIX), 3)

    def test_real_runs_match_memtier(self):
        for p in FIX:
            d = load(p)
            t = d["ALL STATS"]["Totals"]
            h = hdr.Histogram(t["Percentile Latencies"]["Histogram log format"]["Compressed Histogram"])
            self.assertEqual(h.total, t["Count"], p)
            for q, key in ((50, "p50.00"), (99, "p99.00"), (99.9, "p99.90")):
                got_ms = h.value_at_percentile(q) / 1000.0  # histogram unit is microseconds
                # memtier prints the highest equivalent value / 1000 rounded to 3 decimals
                self.assertAlmostEqual(got_ms, t["Percentile Latencies"][key], delta=0.0005, msg=(p, key))

    def test_real_header(self):
        d = load(FIX[0])
        h = hdr.Histogram(d["ALL STATS"]["Totals"]["Percentile Latencies"]["Histogram log format"]["Compressed Histogram"])
        self.assertEqual((h.digits, h.lowest, h.highest, h.unit_mag, h.sub_count), (2, 10, 600000000, 3, 256))

    def test_roundtrip_with_zero_runs_and_big_counts(self):
        h0 = hdr.Histogram(encode([0] * 300))  # all-zero array
        self.assertEqual(h0.total, 0)
        counts = [0] * 2600
        counts[3] = 7
        counts[1000] = 123456789012
        counts[2599] = 1
        n = hdr.Histogram(encode([0] * 1))  # length must not matter
        self.assertEqual(n.total, 0)
        h = hdr.Histogram(encode(counts))
        self.assertEqual(h.counts[3], 7)
        self.assertEqual(h.counts[1000], 123456789012)
        self.assertEqual(h.counts[2599], 1)

    def test_value_layout(self):
        h = hdr.Histogram(encode([1]))
        # unit 8 us, 256 sub-buckets: slot 0 is [0, 8), slot 128 is value 1024 (sub 128 << 3), slot 255 is 2040
        self.assertEqual(h.value_from_index(0), 0)
        self.assertEqual(h.value_from_index(1), 8)
        self.assertEqual(h.value_from_index(255), 2040)
        self.assertEqual(h.value_from_index(256), 2048)  # bucket 1: sub 128 << (1 + 3)
        self.assertEqual(h.size_of_range(255), 8)
        self.assertEqual(h.size_of_range(256), 16)

    def test_nonzero_normalizing_offset_refused(self):
        with self.assertRaises(ValueError):
            hdr.Histogram(encode([1], norm=5))

    def test_bad_cookie(self):
        with self.assertRaises(ValueError):
            hdr.Histogram(base64.b64encode(struct.pack(">II", 0x12345678, 0) + b"x").decode())


if __name__ == "__main__":
    unittest.main()
