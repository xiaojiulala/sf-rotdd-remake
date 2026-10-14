import struct
import unittest
import uuid
from pathlib import Path

from tools.rotdd_compression import ResourceError, lzss, rle
from tools.extract_rotdd import parse_animations, parse_forms, resources


def tagged(tag, payload):
    return tag + struct.pack("<I", len(payload)) + payload


class CustomCompressionTests(unittest.TestCase):
    def test_lsb_first_flags_and_overlap(self):
        decoded = lzss(b"\x01A\xee\xf4")
        self.assertEqual(decoded.data, b"A" * 8)
        self.assertEqual((decoded.literals, decoded.references), (1, 1))

    def test_zero_dictionary_and_wrap(self):
        # 18 zero bytes from the initialized range, then 18 through the wrap.
        decoded = lzss(b"\x00\xdc\xff\xee\xff")
        self.assertEqual(decoded.data, bytes(36))

    def test_flag_reload(self):
        self.assertEqual(lzss(b"\xffABCDEFGH\x01I").data, b"ABCDEFGHI")

    def test_custom_rle(self):
        self.assertEqual(rle(b"\x82AB\x03C").data, b"ABCCC")

    def test_malformed_and_limits(self):
        for data in (b"\x00", b"\x00\x01", b"\x00\xee\xf0"):
            with self.subTest(data=data), self.assertRaises(ResourceError):
                lzss(data)
        with self.assertRaises(ResourceError):
            lzss(b"\x00\xdc\xff", max_output=17)
        for data in (b"\x00", b"\x82A", b"\x02"):
            with self.subTest(data=data), self.assertRaises(ResourceError):
                rle(data)

    def test_tagged_chunk_with_cd_alignment_bytes(self):
        encoded = b"\x00\xdc\xff\xee\xfb"  # 18 + 14 zero bytes
        rom = tagged(b"CHAS", struct.pack("<II", 32, len(encoded)) + encoded + b"\xcd" * 3)
        records, rejected = resources(rom)
        self.assertFalse(rejected)
        self.assertEqual(records[0][1], bytes(32))
        self.assertEqual(records[0][0]["padding_hex"], "cdcdcd")

    def test_attribute_stride_and_initialized_tail(self):
        encoded = b"\x00\xdc\xf0"  # three zeros
        rom = tagged(b"ATTS", struct.pack("<III", 3, 2, len(encoded)) + encoded + b"\0")
        records, rejected = resources(rom)
        self.assertFalse(rejected)
        self.assertTrue(records[0][0]["implicit_last_zero"])
        self.assertEqual(records[0][0]["expected_size"], 4)

    def test_forms_and_animation_references(self):
        part = struct.pack("<IIHHHH", 1, 16, 0x00E0, 0x81F0, 0x0C00, 0)
        forms = parse_forms(struct.pack("<I", 1) + tagged(b"ROT ", bytes(4)) + tagged(b"PART", part))
        self.assertEqual(forms[0]["parts"][0]["tile_index"], 0)
        self.assertEqual(forms[0]["parts"][0]["x"], -16)
        frames = tagged(b"FRAM", struct.pack("<III", 1, 0, 2))
        animations = parse_animations(struct.pack("<I", 1) + tagged(b"XY  ", struct.pack("<ii", 64, 64)) + frames, 1)
        self.assertEqual(animations[0]["frames"], [{"form": 0, "duration_raw": 2}])
        with self.assertRaises(ResourceError):
            parse_animations(struct.pack("<I", 1) + frames, 0)

    def test_render_palette_transparency_flip_and_anchor(self):
        try:
            from PIL import Image
            import numpy
        except ImportError:
            self.skipTest("render dependencies are optional for binary-only tests")
        from tools.extract_rotdd import render_forms
        part = struct.pack("<IIHHHH", 1, 1, 0x00FF, 0x11FF, 0, 0)
        forms = parse_forms(struct.pack("<I", 1) + tagged(b"ROT ", bytes(4)) + tagged(b"PART", part))
        metadata = {"bpp": 4, "forms": forms}
        palette = bytes(2) + struct.pack("<H", 31) + bytes(508)
        root = Path("out/test-temp")
        root.mkdir(parents=True, exist_ok=True)
        directory = root / f"render-{uuid.uuid4().hex}"
        directory.mkdir()
        try:
            images = render_forms(b"\x01" + bytes(31), palette, metadata, directory)
            self.assertEqual(images[0].getpixel((7, 0)), (255, 0, 0, 255))
            self.assertEqual(images[0].getpixel((0, 0))[3], 0)
            self.assertEqual(metadata["canvas"]["anchor"], [1, 1])
            with Image.open(directory / "form_0000.png") as image:
                self.assertEqual(image.size, (8, 8))
        finally:
            for name in ("form_0000.png", "sheet.png"):
                (directory / name).unlink(missing_ok=True)
            directory.rmdir()


if __name__ == "__main__":
    unittest.main()
