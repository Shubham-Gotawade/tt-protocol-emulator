#!/usr/bin/env python3
"""selftest.py — Fast zero-dependency compiler + golden simulator regression suite."""

import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from p4c import CompileError, compile_text, BITSTREAM_BYTES  # noqa: E402
from sim import ChipSim  # noqa: E402

PROGS = ROOT / "programs"


def test_compile_all():
    files = sorted(PROGS.glob("*.dsl"))
    assert len(files) >= 4, "Expected .dsl programs in programs/"
    for f in files:
        engs, chip, blob = compile_text(f.read_text(), f.name, return_chip=True)
        assert len(blob) == BITSTREAM_BYTES
    print(f"PASS compile_all ({len(files)} programs -> {BITSTREAM_BYTES} B each)")


def test_negative_safety():
    bad_cases = [
        ("OD-HAZARD", "engine 0:\n  state S:\n    on always -> oe0=pull, goto S\n"),
        ("OE-MASK", "chip pin_oe_mask = 0xFE\nengine 0:\n  config od_mode = 1\n  state S:\n    on always -> oe0=pull, goto S\n"),
        ("UNREACHABLE", "engine 0:\n  state A:\n    on always -> goto A\n  state B:\n    on always -> goto B\n"),
        ("SHADOWED", "engine 0:\n  state A:\n    on always -> out0=1, goto A\n    on tx_valid -> out0=0, goto A\n"),
        ("PAD-TIMING", "engine 0:\n  config tmr_a = 1\n  state A:\n    on always -> tmr=A, goto A\n"),
        ("CODEC-LANE", "engine 2:\n  config crc_width = 8\n  state A:\n    on always -> goto A\n"),
    ]
    for tag, src in bad_cases:
        try:
            compile_text(src, f"bad_{tag}.dsl")
            raise AssertionError(f"Expected CompileError [{tag}]")
        except CompileError as e:
            assert tag in str(e), f"Expected [{tag}] in error, got: {e}"
    print(f"PASS negative_safety ({len(bad_cases)}/{len(bad_cases)} hazards rejected)")


def test_ethernet_golden():
    engs, chip, _ = compile_text((PROGS / "ethernet_10baset_tx.dsl").read_text(), "eth", return_chip=True)
    sim = ChipSim(engs, chip)
    payload = b"Hi!"
    for b in payload:
        sim.push_host_tx(b)
    trace = []
    for _ in range(500):
        sim.tick()
        wo = sim.wire_out(0)
        if wo[2] == 0:
            trace.append((wo[0], wo[1]))
    # 3 payload bytes (24 bits) + 32-bit FCS = 56 bits * 6 cycles = 336 active cycles
    assert len(trace) == 56 * 6, f"Expected 336 active Manchester cycles, got {len(trace)}"
    bits = []
    for i in range(56):
        h0 = trace[i * 6 : i * 6 + 3]
        h1 = trace[i * 6 + 3 : i * 6 + 6]
        assert len(set(h0)) == 1 and len(set(h1)) == 1, f"Half-bit jitter at bit {i}"
        assert h0[0] == (1 - h0[0][1], h0[0][1]) and h0[0] != h1[0], f"Bad diff pair at bit {i}"
        bits.append(0 if h0[0] == (1, 0) else 1)
    got_bytes = bytes(sum(bits[b * 8 + k] << k for k in range(8)) for b in range(3))
    got_fcs = sum(bits[24 + k] << k for k in range(32))
    exp_fcs = zlib.crc32(payload) & 0xFFFFFFFF
    assert got_bytes == payload and got_fcs == exp_fcs, f"Eth mismatch: {got_bytes!r}, fcs=0x{got_fcs:08x} vs 0x{exp_fcs:08x}"
    print(f"PASS golden_ethernet_10baset_tx (payload={payload!r}, CRC-32=0x{got_fcs:08x})")


def test_usb_ls_golden():
    engs, chip, _ = compile_text((PROGS / "usb_ls_tx.dsl").read_text(), "usb", return_chip=True)
    sim = ChipSim(engs, chip)
    payload = bytes([0xFF, 0xA5])  # 0xFF forces USB 6-ones bit-stuffing!
    for b in payload:
        sim.push_host_tx(b)
    samples = []
    saw_se0 = 0
    for _ in range(2500):
        sim.tick()
        wo = sim.wire_out(0)
        if wo[0] == 0 and wo[1] == 0:
            saw_se0 += 1
        samples.append((wo[0], wo[1]))
    assert saw_se0 == 80, f"Expected 80-cycle SE0 EOP (2 bit times), got {saw_se0}"
    # Decode NRZI + destuff from first transition/start (cycle 1 = first bit driven)
    # Find SE0 start index
    se0_start = next(i for i, s in enumerate(samples) if s == (0, 0))
    # First driven bit starts on cycle 2 (IDLE->START->DATA); count exact 40-cycle bit cells backwards from SE0
    num_wire_bits = (se0_start - 1) // 40
    bit_start = se0_start - num_wire_bits * 40
    prev_state = 1  # init_nrzi=1 (J-state)
    raw_bits = []
    for k in range(num_wire_bits):
        s = samples[bit_start + k * 40 + 20][0]
        raw_bits.append(1 if s == prev_state else 0)
        prev_state = s
    # Destuff USB 6-ones
    destuffed = []
    ones = 0
    stuffs = 0
    for b in raw_bits:
        if ones == 6:
            assert b == 0, "USB bit-stuff violation: expected stuffed 0 after 6 ones"
            stuffs += 1
            ones = 0
            continue
        destuffed.append(b)
        ones = (ones + 1) if b == 1 else 0
    assert stuffs >= 1, "Expected at least one USB stuff bit for 0xFF"
    assert len(destuffed) == 32, f"Expected 16 data + 16 CRC bits, got {len(destuffed)}"
    got_data = bytes(sum(destuffed[i * 8 + k] << k for k in range(8)) for i in range(2))
    got_crc = sum(destuffed[16 + k] << k for k in range(16))
    # Reference USB CRC-16
    crc = 0xFFFF
    for byte in payload:
        for k in range(8):
            fb = (crc & 1) ^ ((byte >> k) & 1)
            crc = (crc >> 1) ^ (0xA001 if fb else 0)
    exp_crc = (~crc) & 0xFFFF
    assert got_data == payload and got_crc == exp_crc, f"USB mismatch: {got_data.hex()} crc=0x{got_crc:04x} vs 0x{exp_crc:04x}"
    print(f"PASS golden_usb_ls_tx (payload={payload.hex()}, stuffs={stuffs}, CRC-16=0x{got_crc:04x}, SE0={saw_se0} cyc)")




def test_can_golden():
    engs, chip, _ = compile_text((PROGS / "can_tx.dsl").read_text(), "can", return_chip=True)
    sim = ChipSim(engs, chip)
    payload = bytes([0x00, 0xA5])  # 0x00 forces CAN 5-identical-bit stuffing!
    for b in payload:
        sim.push_host_tx(b)
    samps = []
    for _ in range(3000):
        sim.tick()
        samps.append(sim.wire_out(0)[0])
    sof = samps.index(0)
    raw = []
    for k in range(40):
        cell = samps[sof + k * 60 : sof + (k + 1) * 60]
        assert len(set(cell)) == 1, f"CAN bit {k} timing jitter"
        raw.append(cell[0])
    destuffed, run_len, last_b, stuffs, pos = [], 0, None, 0, 0
    while len(destuffed) < 31:
        b = raw[pos]
        pos += 1
        if run_len == 5:
            assert b == (1 - last_b), "CAN bit-stuffing violation"
            stuffs += 1
            last_b, run_len = b, 1
            continue
        destuffed.append(b)
        run_len = (run_len + 1) if b == last_b else 1
        last_b = b
    assert raw[pos] == 1 and stuffs >= 1
    got_data = bytes(sum(destuffed[i * 8 + k] << (7 - k) for k in range(8)) for i in range(2))
    got_crc = sum(destuffed[16 + k] << (14 - k) for k in range(15))
    crc = 0
    for byte in payload:
        for k in range(8):
            fb = ((crc >> 14) & 1) ^ ((byte >> (7 - k)) & 1)
            crc = ((crc << 1) ^ (0x4599 if fb else 0)) & 0x7FFF
    assert got_data == payload and got_crc == crc
    print(f"PASS golden_can_tx (payload={payload.hex()}, stuffs={stuffs}, CRC-15=0x{got_crc:04x})")


def test_golden_fuzz_128():
    import random
    rng = random.Random(20270118)
    engs, chip, _ = compile_text((PROGS / "ethernet_10baset_tx.dsl").read_text(), "eth", return_chip=True)
    for _ in range(128):
        b = rng.randrange(0, 256)
        sim = ChipSim(engs, chip)
        sim.push_host_tx(b)
        tr = []
        for _ in range(300):
            sim.tick()
            wo = sim.wire_out(0)
            if wo[2] == 0:
                tr.append((wo[0], wo[1]))
        assert len(tr) == 240
        bits = [0 if tr[i * 6] == (1, 0) else 1 for i in range(40)]
        got_b = sum(bits[k] << k for k in range(8))
        got_fcs = sum(bits[8 + k] << k for k in range(32))
        assert got_b == b and got_fcs == (zlib.crc32(bytes([b])) & 0xFFFFFFFF)
    print("PASS golden_fuzz_128 (128 randomized 10BASE-T frames + CRC-32 verified)")


if __name__ == "__main__":
    test_compile_all()
    test_negative_safety()
    test_ethernet_golden()
    test_usb_ls_golden()
    test_can_golden()
    test_golden_fuzz_128()
    print("=== ALL SELFTESTS PASSED ===")
