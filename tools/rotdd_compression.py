"""Shining Force ROTDD's custom codecs, recovered from the AF5J ROM.

LZSS: Thumb function 0x0800AF84; byte-RLE: 0x0800AF28.
Both receive source, destination and compressed byte count in r0/r1/r2.
"""
from dataclasses import dataclass


class ResourceError(ValueError):
    pass


@dataclass(frozen=True)
class Decoded:
    data: bytes
    consumed: int
    literals: int = 0
    references: int = 0


def lzss(data, max_output=0x400000):
    """LSB-first flags, 1=literal; 12-bit absolute ring index, length + 3.

The ROM initializes only bytes 0..4077 to zero. References to the remaining
initial bytes are rejected until those bytes have actually been written.
"""
    ring = bytearray(4096)
    initialized = bytearray(b"\x01" * 4078 + b"\x00" * 18)
    write = 4078
    pos = flags = literals = references = 0
    out = bytearray()
    while pos < len(data):
        flags >>= 1
        if not flags & 0x100:
            flags = data[pos] | 0xFF00
            pos += 1
            if pos == len(data):
                raise ResourceError("control byte without token")
        if flags & 1:
            count = 1
            value = data[pos]
            pos += 1
            literals += 1
        else:
            if pos + 2 > len(data):
                raise ResourceError("truncated LZSS reference")
            a, b = data[pos:pos + 2]
            pos += 2
            read = a | ((b & 0xF0) << 4)
            count = (b & 15) + 3
            references += 1
        if len(out) + count > max_output:
            raise ResourceError("output exceeds limit")
        for index in range(count):
            if not flags & 1:
                address = (read + index) & 4095
                if not initialized[address]:
                    raise ResourceError("reference to uninitialized dictionary byte")
                value = ring[address]
            out.append(value)
            ring[write] = value
            initialized[write] = 1
            write = (write + 1) & 4095
    return Decoded(bytes(out), pos, literals, references)


def rle(data, max_output=0x400000):
    """High control bit=literal run; otherwise repeat next byte, count & 127."""
    out = bytearray()
    pos = 0
    while pos < len(data):
        control = data[pos]
        pos += 1
        count = control & 127
        if not count:
            raise ResourceError("zero-length RLE run")
        if len(out) + count > max_output:
            raise ResourceError("output exceeds limit")
        if control & 128:
            if pos + count > len(data):
                raise ResourceError("truncated RLE literals")
            out.extend(data[pos:pos + count])
            pos += count
        else:
            if pos == len(data):
                raise ResourceError("truncated RLE repeat")
            out.extend(bytes([data[pos]]) * count)
            pos += 1
    return Decoded(bytes(out), pos)
