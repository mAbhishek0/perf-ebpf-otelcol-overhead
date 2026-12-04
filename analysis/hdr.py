"""Decoder for the compressed HdrHistogram V2 string that memtier 2.5.2 stores in memtier.json.

Standard library only (base64, zlib, struct). Layout (HdrHistogram V2 compressed encoding):
  base64 -> 4-byte big-endian cookie + 4-byte length -> zlib payload ->
  inner header (40 bytes, big-endian): cookie, payloadLength, normalizingIndexOffset,
  numberOfSignificantValueDigits, lowestDiscernibleValue (int64), highestTrackableValue (int64),
  integerToDoubleValueConversionRatio (double) -> counts as ZigZag LEB128 varints (at most 9
  bytes each); a negative value -k stands for k consecutive zero counts.
Cookies: the low byte of the cookie is 0x03 (inner) / 0x04 (compressed) and the high nibble of
that byte holds the word size, so real files carry 0x1c849314 and 0x1c849313; only the base
bits are compared.

Value layout (the standard one): subBucketCountMagnitude = ceil(log2(2 * 10^digits)),
subBucketCount = 2^that, unitMagnitude = floor(log2(lowest)); an array index maps to
value = subBucketIndex << (bucketIndex + unitMagnitude). Histogram values in memtier are
microseconds (verified in analysis/test_hdr.py against memtier's own millisecond percentiles).
"""
import base64
import math
import struct
import zlib

COMPRESSED_BASE = 0x1C849304
INNER_BASE = 0x1C849303


def _check_cookie(cookie, base):
    if cookie & ~0xF0 != base:
        raise ValueError(f"bad HdrHistogram cookie {cookie:#x}, expected base {base:#x}")


def _varints(buf):
    """Yield ZigZag-decoded LEB128 integers (max 9 bytes; the 9th byte carries 8 bits)."""
    i, n = 0, len(buf)
    while i < n:
        v = 0
        shift = 0
        for k in range(9):
            b = buf[i]
            i += 1
            if k == 8:
                v |= b << shift
                break
            v |= (b & 0x7F) << shift
            if not b & 0x80:
                break
            shift += 7
        yield (v >> 1) ^ -(v & 1)


class Histogram:
    """Decoded histogram: .counts is a list over array indices, .total the sum."""

    def __init__(self, b64):
        raw = base64.b64decode(b64)
        cookie, length = struct.unpack(">II", raw[:8])
        _check_cookie(cookie, COMPRESSED_BASE)
        inner = zlib.decompress(raw[8:8 + length])
        (cookie, payload_len, self.norm_offset, self.digits,
         self.lowest, self.highest, self.ratio) = struct.unpack(">iiiiqqd", inner[:40])
        _check_cookie(cookie & 0xFFFFFFFF, INNER_BASE)
        if self.norm_offset != 0:
            raise ValueError(f"normalizingIndexOffset {self.norm_offset} is not supported")
        payload = inner[40:40 + payload_len]
        self.unit_mag = self.lowest.bit_length() - 1
        sbc_mag = math.ceil(math.log2(2 * 10 ** self.digits))
        self.half_mag = sbc_mag - 1
        self.sub_count = 1 << sbc_mag
        self.half_count = self.sub_count >> 1
        smallest = self.sub_count << self.unit_mag
        buckets = 1
        while smallest <= self.highest:
            smallest <<= 1
            buckets += 1
        self.length = (buckets + 1) * self.half_count
        counts = [0] * self.length
        idx = 0
        for v in _varints(payload):
            if v < 0:
                idx += -v
            else:
                counts[idx] = v
                idx += 1
        if idx > self.length:
            raise ValueError("counts overrun the array")
        self.counts = counts
        self.total = sum(counts)

    def value_from_index(self, index):
        """Lowest value of the array slot (units of the histogram, microseconds in memtier)."""
        b = (index >> self.half_mag) - 1
        s = (index & (self.half_count - 1)) + self.half_count
        if b < 0:
            s -= self.half_count
            b = 0
        return s << (b + self.unit_mag)

    def size_of_range(self, index):
        b = (index >> self.half_mag) - 1
        s = (index & (self.half_count - 1)) + self.half_count
        if b < 0:
            s -= self.half_count
            b = 0
        return 1 << (self.unit_mag + b + (1 if s >= self.sub_count else 0))

    def highest_equivalent(self, index):
        return self.value_from_index(index) + self.size_of_range(index) - 1

    def items(self):
        """[(index, count)] of the non-empty slots, ascending."""
        return [(i, c) for i, c in enumerate(self.counts) if c]

    def value_at_percentile(self, p):
        """HdrHistogram (C) rule: the highest value equivalent to the slot that holds the
        round(p/100 * total)-th smallest sample (at least the 1st)."""
        want = max(int(min(p, 100.0) / 100.0 * self.total + 0.5), 1)
        run = 0
        for i, c in self.items():
            run += c
            if run >= want:
                return self.highest_equivalent(i)
        return 0
