"""Jalankan dari root repo: python -m unittest modules.collect.test_collect"""

import struct
import unittest
from datetime import datetime, timedelta, timezone

from modules.collect.collect import (
    _extension_matches_format,
    detect_image_format,
    format_utc,
)


def make_bmp():
    width, height, bits_per_pixel = 1, 1, 24
    pixel_offset = 54
    pixel_data = b"\x00" * 4
    file_size = pixel_offset + len(pixel_data)
    file_header = struct.pack("<2sIHHI", b"BM", file_size, 0, 0, pixel_offset)
    dib_header = struct.pack(
        "<IiiHHIIiiII",
        40, width, height, 1, bits_per_pixel, 0, len(pixel_data), 0, 0, 0, 0,
    )
    return file_header + dib_header + pixel_data


class CollectTest(unittest.TestCase):
    def test_fat_timestamp_keeps_wall_clock_across_timezone_offsets(self):
        wall_clock = datetime(2026, 12, 12, 1, 29, 52)
        results = []
        for offset in (7, -5):
            local_timezone = timezone(timedelta(hours=offset))
            timestamp = wall_clock.replace(tzinfo=local_timezone).timestamp()
            results.append(format_utc(
                timestamp,
                fat_local_time=True,
                local_timezone=local_timezone,
            ))

        self.assertEqual(results, ["2026-12-12 01:29:52 UTC"] * 2)

    def test_bmp_requires_a_plausible_bitmap_header(self):
        valid_bmp = make_bmp()
        self.assertEqual(detect_image_format(valid_bmp, len(valid_bmp)), "BMP")
        self.assertIsNone(detect_image_format(b"BM this is ordinary text" + b" " * 40, 64))

    def test_upcase_table_is_not_mistaken_for_ico(self):
        upcase_prefix = b"".join(value.to_bytes(2, "little") for value in range(32))
        self.assertIsNone(detect_image_format(upcase_prefix, 65536))

    def test_valid_ico_header_is_detected(self):
        directory = struct.pack("<HHH", 0, 1, 1)
        entry = struct.pack("<BBBBHHII", 1, 1, 0, 0, 1, 32, 4, 22)
        ico = directory + entry + b"\x00" * 4
        self.assertEqual(detect_image_format(ico, len(ico)), "ICO")

    def test_header_signature_does_not_override_file_extension_check(self):
        png_header = b"\x89PNG\r\n\x1a\n" + b"\x00" * 8
        self.assertEqual(detect_image_format(png_header, len(png_header)), "PNG")
        self.assertFalse(_extension_matches_format("image.jpg", "PNG"))
        self.assertTrue(_extension_matches_format("image.png", "PNG"))


if __name__ == "__main__":
    unittest.main()
