# SPDX-FileCopyrightText: © 2026 Shubham Gotawade
# SPDX-License-Identifier: Apache-2.0
"""
Rulewire External Clock-Drift & Edge-Jitter DPLL Stress Suite (RTL + Post-PnR GLS):
Eliminates zero-drift self-loopback bias by driving RX pins from independent,
frequency-offset external transmitters with fractional phase accumulators and
deterministic random edge jitter:

- test_d1_usb_ls_rx_clock_drift_and_jitter:
    USB 1.1 Low-Speed RX (1.500 Mbps) at +1.5% (+15,000 ppm) AND -1.5% (-15,000 ppm)
    transmitter clock mismatch + +/-1 clock (+/-16.67 ns) edge jitter across a 6-byte
    frame containing multiple 6x1 bit-stuffing runs (exceeding USB 1.1 +/-1.5% spec).
- test_d2_can_rx_clock_drift_inbit_hw_ack:
    CAN 2.0A RX (1.000 Mbps) at +1.2% (+12,000 ppm) AND -1.2% (-12,000 ppm) drift
    + +/-1 clock jitter, verifying both in-bit dominant HW ACK on valid CRC-15 frames
    and 0 ACK cycles on single-bit corrupted frames.
- test_d3_10baset_external_rx_clock_drift:
    Completely decoupled external 10BASE-T 10.000 Mbps Manchester transmitter (NOT
    on-chip loopback) driving ENG1 RX at +100 ppm, -100 ppm (IEEE 802.3 spec), and
    +1,000 ppm (10x IEEE 802.3 spec) with 7B 0x55 preamble + 0xD5 SFD + 10B payload
    + IEEE 802.3 CRC-32 FCS.
"""

import random
import sys
import zlib
from pathlib import Path

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge, RisingEdge

import test as base  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "tools"))
from p4c import compile_text, BITSTREAM_BYTES  # noqa: E402


def load_prog(name: str) -> bytes:
    p = REPO_ROOT / "programs" / name
    _, blob = compile_text(p.read_text(), name)
    assert len(blob) == BITSTREAM_BYTES
    return blob


@cocotb.test()
async def test_d1_usb_ls_rx_clock_drift_and_jitter(dut):
    """USB 1.1 LS RX at +/-1.5% (+/-15,000 ppm) clock mismatch + +/-16.67 ns jitter."""
    idle_ui = 1 << 4  # DM=ui[4]=1 (Idle J), DP=ui[5]=0
    blob = load_prog("usb_ls_rx.dsl")
    usb_pkt = bytes([0xC3, 0xFF, 0x7F, 0xFF, 0xA5, 0x3C])

    for ppm, seed in ((+15000, 101), (-15000, 202)):
        await base.reset_chip(dut, ui_idle_high=idle_ui)
        await base.load_bitstream(dut, blob, proto_ui_bits=idle_ui)
        rng = random.Random(seed)
        bit_cyc = 40.0 / (1.0 + ppm * 1e-6)  # exact fractional 60 MHz clocks/bit
        nrzi = 1
        cur_cyc = 0
        next_edge = 0.0

        async def drive_bit(b: int):
            nonlocal nrzi, cur_cyc, next_edge
            if b == 0:
                nrzi ^= 1
            await FallingEdge(dut.clk)
            dut.ui_in.value = (nrzi << 4) | ((1 - nrzi) << 5)
            next_edge += bit_cyc
            jitter = rng.choice((-1, 0, 1))
            target_cyc = max(cur_cyc + 1, int(round(next_edge)) + jitter)
            wait_n = target_cyc - cur_cyc
            await ClockCycles(dut.clk, wait_n)
            cur_cyc += wait_n

        await ClockCycles(dut.clk, 100)
        # SYNC byte 0x80 LSB-first
        for k in range(8):
            await drive_bit((0x80 >> k) & 1)
        ones = 0
        for bv in usb_pkt:
            for k in range(8):
                b = (bv >> k) & 1
                await drive_bit(b)
                if b == 1:
                    ones += 1
                    if ones == 6:
                        await drive_bit(0)  # USB 6x1 stuffed bit
                        ones = 0
                else:
                    ones = 0
        # SE0 EOP (2 bit times) -> Idle J
        await FallingEdge(dut.clk)
        dut.ui_in.value = 0
        await ClockCycles(dut.clk, int(round(2 * bit_cyc)))
        await FallingEdge(dut.clk)
        dut.ui_in.value = idle_ui
        await ClockCycles(dut.clk, 100)

        got = []
        for _ in range(len(usb_pkt)):
            _, rx_b = await base.host_spi_xfer(dut, cmd=0x02, tx_byte=0x00, proto_ui_bits=idle_ui)
            got.append(rx_b)
        assert bytes(got) == usb_pkt, (
            f"USB LS RX failed at {ppm:+d} ppm + jitter: got={bytes(got).hex()} exp={usb_pkt.hex()}"
        )
        dut._log.info(f"  USB LS RX {ppm:+d} ppm (+/-16.7 ns jitter): {bytes(got).hex()} EXACT")

    dut._log.info("PASS test_d1_usb_ls_rx_clock_drift_and_jitter (+/-1.5% + jitter verified)")


@cocotb.test()
async def test_d2_can_rx_clock_drift_inbit_hw_ack(dut):
    """CAN 2.0A 1 Mbps RX + in-bit HW ACK at +/-1.2% (+/-12,000 ppm) drift + jitter."""
    await base.reset_chip(dut)
    dut.uio_in.value = 0xFF
    await base.load_bitstream(dut, load_prog("can_rx_inbit_ack.dsl"))

    def can_crc15(bits):
        crc = 0
        for b in bits:
            fb = ((crc >> 14) & 1) ^ b
            crc = ((crc << 1) ^ (0x4599 if fb else 0)) & 0x7FFF
        return crc

    async def drive_can_drift(b0: int, b1: int, ppm: int, seed: int, corrupt_crc: bool = False):
        rng = random.Random(seed)
        bit_cyc = 60.0 / (1.0 + ppm * 1e-6)
        data_bits = [(b0 >> (7 - i)) & 1 for i in range(8)] + [(b1 >> (7 - i)) & 1 for i in range(8)]
        crc = can_crc15([0] + data_bits) ^ (1 if corrupt_crc else 0)
        crc_bits = [(crc >> (14 - i)) & 1 for i in range(15)]

        wbits, last, run = [], None, 0
        for b in [0] + data_bits + crc_bits:
            wbits.append(b)
            run = (run + 1) if b == last else 1
            last = b
            if run == 5:
                sb = 1 - b
                wbits.append(sb)
                last, run = sb, 1
        # CRC delimiter (1) + ACK slot (1) + ACK delim (1) + EOF
        wbits.extend([1, 1, 1, 1, 1, 1])

        ack_cycles = 0
        cur_cyc = 0
        next_edge = 0.0
        dut.uio_in.value = 0xFF
        await ClockCycles(dut.clk, 100)

        for wb in wbits:
            next_edge += bit_cyc
            jitter = rng.choice((-1, 0, 1))
            target_cyc = max(cur_cyc + 1, int(round(next_edge)) + jitter)
            n_cyc = target_cyc - cur_cyc
            for _ in range(n_cyc):
                assert (int(dut.uio_out.value) & 0x01) == 0, "CAN open-drain violation!"
                oe0 = int(dut.uio_oe.value) & 1
                if oe0:
                    ack_cycles += 1
                bus = wb & (0 if oe0 else 1)
                dut.uio_in.value = 0xFE | bus
                await RisingEdge(dut.clk)
            cur_cyc += n_cyc

        dut.uio_in.value = 0xFF
        await ClockCycles(dut.clk, 80)
        uo = int(dut.uo_out.value)
        return ack_cycles, (uo >> 3) & 1, (uo >> 4) & 1

    for ppm, seed in ((+12000, 303), (-12000, 404)):
        ack_g, ok_g, err_g = await drive_can_drift(0xF8, 0x03, ppm, seed, corrupt_crc=False)
        assert ack_g >= 35 and ok_g == 1 and err_g == 0, (
            f"CAN good frame failed at {ppm:+d} ppm: ack={ack_g}, ok={ok_g}, err={err_g}"
        )
        ack_b, ok_b, err_b = await drive_can_drift(0xF8, 0x03, ppm, seed + 1, corrupt_crc=True)
        assert ack_b == 0 and ok_b == 0 and err_b == 1, (
            f"CAN corrupt frame wrongly ACKed at {ppm:+d} ppm: ack={ack_b}, ok={ok_b}, err={err_b}"
        )
        dut._log.info(f"  CAN 2.0A {ppm:+d} ppm (+/-16.7 ns jitter): valid->HW_ACK({ack_g} cyc), corrupt->0 ACK")

    dut._log.info("PASS test_d2_can_rx_clock_drift_inbit_hw_ack (+/-1.2% + jitter verified)")


@cocotb.test()
async def test_d3_10baset_external_rx_clock_drift(dut):
    """Decoupled external 10BASE-T Manchester TX -> ENG1 RX at +100, -100, and +1,000 ppm."""
    await base.reset_chip(dut)
    await base.load_bitstream(dut, load_prog("ethernet_10baset_loopback.dsl"))

    # Keep ENG0 completely idle (never push to HOST_TX); drive ENG1 RX externally on ui[6] (TX+) & ui[7] (TP_IDL)
    payload = b"DRIFT_10BT"
    fcs = zlib.crc32(payload) & 0xFFFFFFFF
    frame_bytes = bytes([0x55] * 7 + [0xD5]) + payload + fcs.to_bytes(4, "little")

    for ppm in (+100, -100, +1000):
        half_cyc = 3.0 / (1.0 + ppm * 1e-6)  # nominal 3.000 clocks/half-bit (6.000 clocks/bit @ 10 Mbps)
        cur_cyc = 0
        next_edge = 0.0

        # Idle TP_IDL high before frame
        await FallingEdge(dut.clk)
        dut.ui_in.value = (int(dut.ui_in.value) & 0x3F) | (1 << 7)
        await ClockCycles(dut.clk, 60)

        # Transmit IEEE 802.3 Manchester frame (LSB-first: 0 -> high-to-low, 1 -> low-to-high)
        for bv in frame_bytes:
            for k in range(8):
                b = (bv >> k) & 1
                # First half = ~b, second half = b (mid-bit transition into b)
                for level in (1 - b, b):
                    await FallingEdge(dut.clk)
                    dut.ui_in.value = (int(dut.ui_in.value) & 0x3F) | (level << 6)
                    next_edge += half_cyc
                    target_cyc = max(cur_cyc + 1, int(round(next_edge)))
                    wait_n = target_cyc - cur_cyc
                    await ClockCycles(dut.clk, wait_n)
                    cur_cyc += wait_n

        # Assert TP_IDL (ui[7]=1) to terminate frame cleanly
        await FallingEdge(dut.clk)
        dut.ui_in.value = (int(dut.ui_in.value) & 0x3F) | (1 << 7)
        await ClockCycles(dut.clk, 80)

        got = []
        for _ in range(len(payload) + 4):
            _, rx_b = await base.host_spi_xfer(dut, cmd=0x02, tx_byte=0x00, proto_ui_bits=(1 << 7))
            got.append(rx_b)
        got_bytes = bytes(got)
        got_fcs = int.from_bytes(got_bytes[len(payload):], "little")
        assert got_bytes[:len(payload)] == payload, (
            f"10BASE-T external RX payload mismatch at {ppm:+d} ppm: {got_bytes!r}"
        )
        assert got_fcs == fcs, (
            f"10BASE-T external RX FCS mismatch at {ppm:+d} ppm: 0x{got_fcs:08x} vs 0x{fcs:08x}"
        )
        dut._log.info(f"  10BASE-T external RX {ppm:+d} ppm: payload={payload!r} + FCS=0x{got_fcs:08x} EXACT")

    dut._log.info("PASS test_d3_10baset_external_rx_clock_drift (+100/-100/+1000 ppm verified)")
