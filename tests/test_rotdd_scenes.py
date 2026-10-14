import struct
import unittest

from tools.assemble_rotdd import ResourceError, load_banks, parse_layout, render_layer
from tools.verify_rotdd_timing import expected_states


def tagged(tag, payload):
    return tag + struct.pack("<I", len(payload)) + payload


class SceneTests(unittest.TestCase):
    def test_bank_destinations_follow_loader(self):
        rom = tagged(b"CHRB", struct.pack("<I", 2) + b"\x12" * 32)
        vram, known, records = load_banks(rom, [0])
        self.assertEqual(vram[0x3400:0x3420], b"\x12" * 32)
        self.assertEqual(known[0x3400:0x3420], b"\x01" * 32)
        self.assertFalse(any(known[:0x3400]))
        self.assertEqual(records[0]["vram_offset"], 0x3400)

    def test_nested_map_layout(self):
        cells = struct.pack("<HH", 1, 0x1402)
        rom = tagged(b"BG0 ", tagged(b"MAP ", struct.pack("<II", 2, 1) + cells)) + b"END "
        layers = parse_layout(rom, 0)
        self.assertEqual(layers[0]["data"], cells)
        self.assertEqual(layers[0]["width"], 2)
        self.assertEqual(layers[0]["map_offset"], 8)
        with self.assertRaises(ResourceError):
            parse_layout(rom[:-4], 0)

    def test_tile_flip_palette_bank_and_missing_references(self):
        try:
            import numpy
            import PIL
        except ImportError:
            self.skipTest("image dependencies optional")
        vram = b"\x01" + bytes(0xFFFF)
        known = b"\x01" * 32 + bytes(0xFFE0)
        palette = bytearray(512)
        struct.pack_into("<H", palette, 17 * 2, 31)
        image, missing = render_layer(vram, known, palette, struct.pack("<HH", 0x1400, 1), 2, 1)
        self.assertEqual(image.getpixel((7, 0)), (255, 0, 0, 255))
        self.assertEqual(image.getpixel((0, 0))[3], 0)
        self.assertEqual(missing, {1: 1})

    def test_animation_loop_pause_and_once(self):
        loop = expected_states([2, 3], 5)
        self.assertEqual([item["frame"] for item in loop], [0, 1, 1, 1, 0])
        once = expected_states([1, 1], 4, loop=False)
        self.assertEqual(once[-1], {"frame": 1, "counter": 0, "mode": 1})
        paused = expected_states([2], 4, paused=True)
        self.assertTrue(all(item["counter"] == 0 for item in paused))


if __name__ == "__main__":
    unittest.main()
