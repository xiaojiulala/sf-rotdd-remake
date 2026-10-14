#!/usr/bin/env python3
"""Compare extracted streams with the ROM's actual Thumb decoder in Unicorn.

This executes just the decoder, not a full GBA emulator. Only allocation/free
are intercepted; the original decoder and its memcpy/memset execute normally.
"""
import argparse
import hashlib
import json
from pathlib import Path
import time

try:
    from .extract_rotdd import resources
except ImportError:
    from extract_rotdd import resources


CODEC_SHA256 = "bf27962359cea01f8ffd76709fe6b2ea23b8fc5e503daacb790625f198724117"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rom", type=Path)
    parser.add_argument("--out", type=Path, default=Path("out/rotdd-verification.json"))
    parser.add_argument("--limit", type=int, default=0, help="0 verifies every structurally valid compressed resource")
    args = parser.parse_args()
    if args.limit < 0:
        parser.error("limit must be nonnegative")
    from unicorn import Uc, UcError, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE
    from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC
    rom = args.rom.read_bytes()
    code_hash = hashlib.sha256(rom[0xAF28:0xB100]).hexdigest()
    if code_hash != CODEC_SHA256:
        parser.error("decoder bytes differ from the researched ROM; addresses must be checked first")
    cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    cpu.mem_map(0x08000000, 0x02000000)
    cpu.mem_write(0x08000000, rom)
    # Isolated RAM arenas, not a claim of full GBA hardware emulation.
    cpu.mem_map(0x02000000, 0x00800000)
    cpu.mem_map(0x03000000, 0x8000)

    def allocate(cpu, address, size, userdata):
        cpu.reg_write(UC_ARM_REG_R0, 0x02000000)
        cpu.reg_write(UC_ARM_REG_PC, cpu.reg_read(UC_ARM_REG_LR))

    def release(cpu, address, size, userdata):
        cpu.reg_write(UC_ARM_REG_PC, cpu.reg_read(UC_ARM_REG_LR))

    cpu.hook_add(UC_HOOK_CODE, allocate, begin=0x0800A5B4, end=0x0800A5B4)
    cpu.hook_add(UC_HOOK_CODE, release, begin=0x0800A688, end=0x0800A688)
    records, _ = resources(rom)
    compressed = [(record, data) for record, data, encoded in records if encoded is not None]
    selected = compressed[:args.limit] if args.limit else compressed
    results = []
    started = time.monotonic()
    for record, data in selected:
        cpu.mem_write(0x02000000, b"\xCD" * 0x2000)
        destination = 0x02100000
        cpu.mem_write(destination, b"\xA5" * (len(data) + 32))
        cpu.reg_write(UC_ARM_REG_SP, 0x03007000)
        cpu.reg_write(UC_ARM_REG_LR, 0x03000001)
        cpu.reg_write(UC_ARM_REG_R0, 0x08000000 + record["source_offset"])
        cpu.reg_write(UC_ARM_REG_R1, destination)
        cpu.reg_write(UC_ARM_REG_R2, record["compressed_size"])
        result = {"rom_offset": record["rom_offset"], "tag": record["tag"],
                  "decoded_size": len(data), "sha256": record["sha256"]}
        try:
            address = 0x0800AF29 if record["codec"] == "rle" else 0x0800AF85
            cpu.emu_start(address, 0x03000000, timeout=10_000_000,
                          count=max(100_000, len(data) * 80 + 10_000))
            if cpu.reg_read(UC_ARM_REG_PC) != 0x03000000:
                raise ValueError("decoder did not return within execution limit")
            actual = bytes(cpu.mem_read(destination, len(data)))
            guard = bytes(cpu.mem_read(destination + len(data), 32))
            if actual != data:
                raise ValueError("output differs from ROM machine code")
            if guard != b"\xA5" * 32:
                raise ValueError("ROM decoder wrote beyond predicted output")
            result["status"] = "byte_exact_match"
        except (UcError, ValueError) as exc:
            result.update(status="failed", reason=str(exc))
        results.append(result)
    # No real CHAC stream was found in this ROM. Check the recovered RLE
    # function with independent literal/repeat fixtures instead.
    fixtures = []
    for encoded, expected in ((b"\x82AB\x03C", b"ABCCC"),
                              (b"\x01X\x83ABC\x02Y", b"XABCYY")):
        cpu.mem_write(0x09F00000, encoded)
        cpu.mem_write(0x02100000, b"\xA5" * (len(expected) + 32))
        cpu.reg_write(UC_ARM_REG_SP, 0x03007000)
        cpu.reg_write(UC_ARM_REG_LR, 0x03000001)
        cpu.reg_write(UC_ARM_REG_R0, 0x09F00000)
        cpu.reg_write(UC_ARM_REG_R1, 0x02100000)
        cpu.reg_write(UC_ARM_REG_R2, len(encoded))
        try:
            cpu.emu_start(0x0800AF29, 0x03000000, timeout=1_000_000, count=100_000)
            actual = bytes(cpu.mem_read(0x02100000, len(expected) + 32))
            match = cpu.reg_read(UC_ARM_REG_PC) == 0x03000000 and actual == expected + b"\xA5" * 32
            fixtures.append({"codec": "rle", "encoded_hex": encoded.hex(), "matched": match})
        except UcError as exc:
            fixtures.append({"codec": "rle", "encoded_hex": encoded.hex(), "matched": False, "reason": str(exc)})
    passed = sum(row["status"] == "byte_exact_match" for row in results)
    report = {"rom_sha256": hashlib.sha256(rom).hexdigest(), "codec_sha256": code_hash,
              "method": "isolated ROM Thumb execution; allocation/free stubbed; original memcpy/memset",
              "total_compressed_resources": len(compressed), "checked": len(results),
              "matched": passed, "seconds": round(time.monotonic() - started, 3), "results": results,
              "synthetic_fixtures": fixtures,
              "limitations": "Verifies decompression only, not palette rendering, frame timing or game-scene usage."}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"ROM decoder comparison: {passed}/{len(results)} byte-exact matches ({report['seconds']}s)")
    print(f"Report: {args.out}")
    print(f"RLE machine-code fixtures: {sum(row['matched'] for row in fixtures)}/{len(fixtures)} matches")
    return 0 if passed == len(results) and results and all(row["matched"] for row in fixtures) else 1


if __name__ == "__main__":
    raise SystemExit(main())
