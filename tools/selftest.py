#!/usr/bin/env python3
"""End-to-end golden verification of compiler, static safety checker, and all protocols."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from p4c import CompileError, compile_text
from sim import ChipSim

PROG = Path(__file__).resolve().parent.parent / "programs"


def load(name):
    return compile_text((PROG / name).read_text(), name)


# 1. UART TX -> RX loopback
eng_tx, _ = load("uart_tx.dsl")
eng_rx, _ = load("uart_rx.dsl")
stx, srx = ChipSim(eng_tx), ChipSim(eng_rx)
for b in (0x48, 0x49, 0xA5, 0x00, 0xFF):
    stx.push_host_tx(b)
    for _ in range(6000):
        wire = stx.eng[0].out[0]
        stx.tick()
        srx.tick(eng0_pins=(wire, 0, 1, 1))
    got = srx.pop_host_rx()
    assert got == b, f"UART mismatch: expected 0x{b:02x}, got {got}"
print("PASS [1/4]: UART TX -> UART RX golden loopback (5 bytes)")

# 2. SPI Modes 0..3 full-duplex
for fname, cpol, cpha, mosi_b, miso_b in [
    ("spi_mode0.dsl", 0, 0, 0xA5, 0x3C),
    ("spi_mode1.dsl", 0, 1, 0x5A, 0xC3),
    ("spi_mode2.dsl", 1, 0, 0x9E, 0x71),
    ("spi_mode3.dsl", 1, 1, 0xD2, 0x4B),
]:
    eng, _ = load(fname)
    sim = ChipSim(eng)
    sim.push_host_tx(mosi_b)
    prev_sclk, slave_in, bits, idx = cpol, 0, 0, 7
    miso = (miso_b >> 7) & 1
    for _ in range(400):
        mosi, sclk, cs_n = sim.eng[0].out
        if cs_n == 0:
            edge = ("rise" if sclk else "fall") if sclk != prev_sclk else None
            lead, trail = ("rise", "fall") if cpol == 0 else ("fall", "rise")
            samp, shft = (lead, trail) if cpha == 0 else (trail, lead)
            if edge == samp:
                slave_in = ((slave_in << 1) | mosi) & 0xFF
                bits += 1
            elif edge == shft:
                if cpha == 0:
                    idx = max(0, idx - 1)
                miso = (miso_b >> idx) & 1
                if cpha == 1:
                    idx = max(0, idx - 1)
            elif cpha == 0 and bits == 0:
                miso = (miso_b >> 7) & 1
        prev_sclk = sclk
        sim.tick(eng0_pins=(miso, 0, 1, 1))
    rx_got = sim.pop_host_rx()
    assert bits == 8 and slave_in == mosi_b and rx_got == miso_b
print("PASS [2/4]: SPI Master Modes 0, 1, 2, 3 full-duplex")

# 3. I2C Master START + 8-bit + ACK + STOP
eng_i2c, _ = load("i2c_master.dsl")
sim_i2c = ChipSim(eng_i2c)
sim_i2c.push_host_tx(0xA6)
psda, pscl, start, stop, ibits, ack_on, ack_done = 1, 1, False, False, [], False, False
for _ in range(8000):
    msda, mscl = int(not sim_i2c.eng[0].oe[0]), int(not sim_i2c.eng[0].oe[1])
    sda, scl = msda & (0 if ack_on else 1), mscl
    if pscl and scl and psda and not sda:
        start = True
    if pscl and scl and not psda and sda:
        stop = True
    if not pscl and scl and start and not stop and len(ibits) < 8:
        ibits.append(sda)
    if pscl and not scl and start:
        if len(ibits) == 8 and not ack_on and not ack_done:
            ack_on = True
        elif ack_on:
            ack_on, ack_done = False, True
    psda, pscl = sda, scl
    sim_i2c.tick(eng0_pins=(0, 0, sda, scl))
val = sum(b << (7 - i) for i, b in enumerate(ibits))
ack = sim_i2c.pop_host_rx()
assert start and stop and val == 0xA6 and ack == 0
print(f"PASS [3/4]: I2C Master START + 0x{val:02x} + ACK({ack}) + STOP")

# 4. Zero-CPU Bridge (UART RX -> Token FIFO -> SPI Mode 0) + 4 Static Safety Checks
eng_br, _ = load("uart_to_spi_bridge.dsl")
sbr, ssrc = ChipSim(eng_br), ChipSim(eng_tx)
ssrc.push_host_tx(0x6D)
psclk, scap, sbits = 0, 0, 0
for _ in range(7000):
    uwire = ssrc.eng[0].out[0]
    ssrc.tick()
    mosi, sclk, cs_n = sbr.eng[1].out
    if cs_n == 0 and not psclk and sclk:
        scap = ((scap << 1) | mosi) & 0xFF
        sbits += 1
    psclk = sclk
    sbr.tick(eng0_pins=(uwire, 0, 1, 1))
assert sbits == 8 and scap == 0x6D

for tag, bad in [
    ("OD-HAZARD", "engine 0:\n  config tmr_a = 10\n  state IDLE:\n    on always -> oe0=pull, goto IDLE\n"),
    ("UNREACHABLE", "engine 0:\n  config tmr_a = 10\n  state IDLE:\n    on always -> goto IDLE\n  state DEAD:\n    on always -> goto IDLE\n"),
    ("SHADOWED", "engine 0:\n  config tmr_a = 10\n  state IDLE:\n    on always -> goto IDLE\n    on tmr_zero -> goto IDLE\n"),
    ("PAD-TIMING", "engine 0:\n  config tmr_a = 1\n  state IDLE:\n    on always -> tmr=A, goto IDLE\n"),
]:
    try:
        compile_text(bad, f"bad_{tag}.dsl")
        raise AssertionError(f"Missed {tag}")
    except CompileError as e:
        assert tag in str(e)
print("PASS [4/4]: Zero-CPU UART->SPI Bridge (0x6d) + 4/4 Static Safety Hazards Rejected")
