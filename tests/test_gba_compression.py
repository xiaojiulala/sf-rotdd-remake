import unittest

from tools.gba_compression import DecodeError, decompress
from tools.rom_inventory import pointer_references, scan


def header(kind, size):
    return bytes([kind]) + size.to_bytes(3, "little")


class CompressionTests(unittest.TestCase):
    def test_lz_overlapping_copy(self):
        stream = header(0x10, 8) + b"\x40A\x40\x00"
        block = decompress(stream)
        self.assertEqual(block.data, b"A" * 8)
        self.assertEqual(block.consumed, len(stream))

    def test_literal_stream_and_nonzero_offset(self):
        stream = header(0x10, 3) + b"\x00ABC"
        self.assertEqual(decompress(b"xxxx" + stream, 4).data, b"ABC")

    def test_rle_mixed_runs(self):
        stream = header(0x30, 7) + b"\x01AB\x82C"
        self.assertEqual(decompress(stream).data, b"ABCCCCC")

    def test_huffman_word_order(self):
        stream = header(0x28, 4) + b"\x01\xc0AB" + (0x60000000).to_bytes(4, "little")
        block = decompress(stream)
        self.assertEqual(block.data, b"ABBA")
        self.assertEqual(block.consumed, 12)

    def test_huffman_nibble_order(self):
        stream = header(0x24, 2) + b"\x01\xc0\x03\x0c" + (0x60000000).to_bytes(4, "little")
        self.assertEqual(decompress(stream).data, b"\xc3\x3c")

    def test_huffman_internal_nodes_and_word_boundary(self):
        # A=0, B=10, C=11. Right child is an internal node.
        tree = b"\x02\x80A\xc0BC"
        stream = header(0x28, 40) + tree + b"\0" * 8
        self.assertEqual(decompress(stream).data, b"A" * 40)
        stream = header(0x28, 4) + tree + (0x58000000).to_bytes(4, "little")
        self.assertEqual(decompress(stream).data, b"ABCA")

    def test_invalid_streams(self):
        streams = [
            b"", b"\x10", header(0x10, 0), header(0x11, 4),
            header(0x10, 3) + b"\x80\x00\x00",  # reference before output
            header(0x10, 3) + b"\x00AB",  # truncated literal
            header(0x10, 3) + b"\x40A\x00\x00",  # output overflow
            header(0x30, 2) + b"\x80A",  # oversized run
            header(0x30, 3) + b"\x02AB",  # truncated run
            header(0x28, 4) + b"\x01\xffAB" + b"\0" * 4,  # bad tree
            header(0x24, 4) + b"\x01\xc0\x10B" + b"\0" * 4,  # bad symbol
            header(0x28, 4) + b"\x01\xc0AB\0",  # truncated bitstream
        ]
        for stream in streams:
            with self.subTest(stream=stream), self.assertRaises(DecodeError):
                decompress(stream)
        with self.assertRaises(DecodeError):
            decompress(header(0x10, 100), max_size=10)
        with self.assertRaises(DecodeError):
            decompress(b"1234", -1)

    def test_scan_retains_zero_data_and_unaligned_option(self):
        stream = header(0x30, 32) + b"\x9d\0"
        rom = b"x" + stream
        self.assertEqual(len(scan(rom)[0]), 0)
        blocks, _, _, stopped = scan(rom, alignment=1)
        self.assertFalse(stopped)
        self.assertEqual(blocks[0][0], 1)
        self.assertEqual(blocks[0][1].data, bytes(32))

    def test_mirrored_pointer_references(self):
        rom = b"".join(address.to_bytes(4, "little") for address in
                       (0x08000010, 0x0A000010, 0x0C000010, 0x02000010))
        self.assertEqual(pointer_references(rom, {16})[16],
                         ["0x00000000", "0x00000004", "0x00000008"])


if __name__ == "__main__":
    unittest.main()
