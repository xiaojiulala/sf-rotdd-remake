"""Bounded GBA BIOS stream decoders; no image/content heuristics.

Reference for the wire formats: https://mgba-emu.github.io/gbatek/
These decode standard BIOS streams, not game-specific archive formats.
"""
from dataclasses import dataclass


class DecodeError(ValueError):
    pass


FORMATS = {0x10: "lz77", 0x24: "huffman4", 0x28: "huffman8", 0x30: "rle"}


@dataclass(frozen=True)
class Block:
    data: bytes
    consumed: int
    format: str


def decompress(rom, offset=0, max_size=0x40000):
    if offset < 0 or offset + 4 > len(rom):
        raise DecodeError("truncated header")
    kind = rom[offset]
    if kind not in FORMATS:
        raise DecodeError("unsupported compression header")
    size = int.from_bytes(rom[offset + 1:offset + 4], "little")
    if not 0 < size <= max_size:
        raise DecodeError("output size outside limit")
    pos = offset + 4
    out = bytearray()

    def take(n):
        nonlocal pos
        if pos + n > len(rom):
            raise DecodeError("truncated stream")
        value = rom[pos:pos + n]
        pos += n
        return value

    if kind == 0x10:
        while len(out) < size:
            flags = take(1)[0]
            for bit in range(7, -1, -1):
                if len(out) == size:
                    break
                if flags & (1 << bit):
                    a, b = take(2)
                    count = (a >> 4) + 3
                    distance = ((a & 15) << 8 | b) + 1
                    if distance > len(out):
                        raise DecodeError("back-reference before output")
                    if len(out) + count > size:
                        raise DecodeError("back-reference exceeds declared output")
                    for _ in range(count):
                        out.append(out[-distance])
                else:
                    out.extend(take(1))
    elif kind == 0x30:
        while len(out) < size:
            control = take(1)[0]
            count = (control & 127) + (3 if control & 128 else 1)
            if len(out) + count > size:
                raise DecodeError("run exceeds declared output")
            if control & 128:
                out.extend(take(1) * count)
            else:
                out.extend(take(count))
    else:
        bits = kind & 15
        # Tree size includes the size byte; root is the following byte.
        tree_start = pos
        tree_size = (take(1)[0] + 1) * 2
        tree_end = tree_start + tree_size
        take(tree_size - 1)
        root = tree_start + 1

        # Validate every reachable branch, even if this sample never uses it.
        visited = set()

        def validate(node_pos):
            if node_pos in visited:
                return
            visited.add(node_pos)
            node = rom[node_pos]
            children = (node_pos & ~1) + ((node & 63) + 1) * 2
            if children <= node_pos or children + 1 >= tree_end:
                raise DecodeError("Huffman child outside tree")
            for side, flag in ((0, 128), (1, 64)):
                child = children + side
                if node & flag:
                    if rom[child] >= 1 << bits:
                        raise DecodeError("Huffman symbol outside bit depth")
                else:
                    validate(child)

        validate(root)
        node_pos = root
        pending = None
        while len(out) < size:
            word = int.from_bytes(take(4), "little")
            for shift in range(31, -1, -1):
                side = (word >> shift) & 1
                node = rom[node_pos]
                child = (node_pos & ~1) + ((node & 63) + 1) * 2 + side
                if not node & (64 if side else 128):
                    node_pos = child
                    continue
                symbol = rom[child]
                node_pos = root
                if bits == 8:
                    out.append(symbol)
                elif pending is None:
                    pending = symbol
                else:
                    out.append(pending | symbol << 4)
                    pending = None
                if len(out) == size:
                    break
    return Block(bytes(out), pos - offset, FORMATS[kind])
