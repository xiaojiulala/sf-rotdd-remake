#!/usr/bin/env python3
"""Verify animation counters against the original sprite update function.

The renderer and position updater are stubbed; the ROM's counter, frame
advance, pause and loop/one-shot logic execute without modification.
"""
import argparse
import hashlib
import json
from pathlib import Path
import struct


TIMING_HASH = "7d7acaa0afcc6c798a04acda7274d141992994400dd2ede8c2d5fc914dfa687f"


def expected_states(durations, calls, loop=True, paused=False):
    frame = counter = 0
    mode = 3 if loop else 2
    result = []
    for _ in range(calls):
        if mode in (2, 3):
            if not paused:
                counter += 1
            if counter >= durations[frame]:
                counter = 0
                frame += 1
                if frame >= len(durations):
                    if mode == 3:
                        frame = 0
                    else:
                        frame = len(durations) - 1
                        mode = 1
        result.append({"frame": frame, "counter": counter, "mode": mode})
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rom", type=Path)
    parser.add_argument("--out", type=Path, default=Path("out/rotdd/animation-verification.json"))
    args = parser.parse_args()
    rom = args.rom.read_bytes()
    if hashlib.sha256(rom[0x1834C:0x183F8]).hexdigest() != TIMING_HASH:
        parser.error("sprite update code differs from researched ROM")
    from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE
    from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R2, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC
    cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    cpu.mem_map(0x08000000, 0x02000000)
    cpu.mem_write(0x08000000, rom)
    cpu.mem_map(0x02000000, 0x1000)
    cpu.mem_map(0x03000000, 0x8000)
    durations = []

    def draw(cpu, address, size, userdata):
        frame = cpu.reg_read(UC_ARM_REG_R2)
        cpu.reg_write(UC_ARM_REG_R0, durations[frame])
        cpu.reg_write(UC_ARM_REG_PC, cpu.reg_read(UC_ARM_REG_LR))

    def position(cpu, address, size, userdata):
        cpu.reg_write(UC_ARM_REG_PC, cpu.reg_read(UC_ARM_REG_LR))

    cpu.hook_add(UC_HOOK_CODE, draw, begin=0x0801859C, end=0x0801859C)
    cpu.hook_add(UC_HOOK_CODE, position, begin=0x08018908, end=0x08018908)
    cases = [([2, 3, 1], 12, True, False), ([2, 3, 1], 12, False, False),
             ([2, 3], 5, True, True), ([0, 2], 6, True, False)]
    results = []
    for durations, calls, loop, paused in cases:
        obj = bytearray(0x40)
        struct.pack_into("<h", obj, 4, len(durations))
        struct.pack_into("<h", obj, 6, durations[0])
        struct.pack_into("<I", obj, 0x14, 3 if loop else 2)
        struct.pack_into("<I", obj, 0x18, 1)
        struct.pack_into("<I", obj, 0x34, int(paused))
        cpu.mem_write(0x02000000, bytes(obj))
        actual = []
        for _ in range(calls):
            cpu.reg_write(UC_ARM_REG_SP, 0x03007000)
            cpu.reg_write(UC_ARM_REG_LR, 0x03000001)
            cpu.reg_write(UC_ARM_REG_R0, 0x02000000)
            cpu.emu_start(0x0801834D, 0x03000000, timeout=1_000_000, count=10_000)
            if cpu.reg_read(UC_ARM_REG_PC) != 0x03000000:
                raise RuntimeError("sprite update failed to return")
            state = bytes(cpu.mem_read(0x02000000, 0x40))
            actual.append({"frame": struct.unpack_from("<h", state, 0xA)[0],
                           "counter": struct.unpack_from("<h", state, 8)[0],
                           "mode": struct.unpack_from("<I", state, 0x14)[0]})
        expected = expected_states(durations, calls, loop, paused)
        results.append({"durations": durations, "calls": calls, "loop": loop, "paused": paused,
                        "matched": actual == expected, "actual": actual, "expected": expected})
    report = {"rom_sha256": hashlib.sha256(rom).hexdigest(), "sprite_update_sha256": TIMING_HASH,
              "unit_verified": "sprite_update_calls", "seconds_per_tick_verified": False,
              "method": "ROM function 0x0801834C; rendering/position callbacks stubbed",
              "results": results}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    passed = sum(case["matched"] for case in results)
    print(f"Animation counter verification: {passed}/{len(results)} matched; real-time call frequency remains unverified")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
