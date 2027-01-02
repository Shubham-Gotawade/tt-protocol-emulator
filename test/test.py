# SPDX-FileCopyrightText: © 2026 Shubham Gotawade
# SPDX-License-Identifier: Apache-2.0
"""cocotb 2.x RTL + Gate-Level verification suite for Micro-P4 v1.0 Quad ASIC (12 tests)."""

import random
import sys
import zlib
from pathlib import Path

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, RisingEdge

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "tools"))
from p4c import compile_text, BITSTREAM_BYTES  # noqa: E402
from sim import ChipSim  # noqa: E402

PROG_DIR = REPO_ROOT / "programs"
UART_BIT_CYCLES = 521  # 60 MHz / 115200 baud

UI_CFG_EN  = 1 << 0
UI_SCLK    = 1 << 1
UI_MOSI    = 1 << 2
UI_DATA_EN = 1 << 3


def compile_program(name: str) -> bytes:
    _, blob = compile_text((PROG_DIR / name).read_text(), name)
    assert len(blob) == BITSTREAM_BYTES
    return blob


async def reset_chip(dut, ui_idle_high=0):
    clock = Clock(dut.clk, 16666, unit="ps")  # ~60 MHz
    cocotb.start_soon(clock.start())
    dut.ena.value = 1
    dut.ui_in.value = ui_idle_high
    dut.uio_in.value = 0xFF
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 12)
    assert int(dut.uio_oe.value) == 0, "All uio_oe[7:0] must be 0 in reset"
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 5)


async def load_bitstream(dut, blob: bytes, proto_ui_bits: int = 0):
    base = proto_ui_bits & 0xF0
    dut.ui_in.value = base | UI_CFG_EN
    await ClockCycles(dut.clk, 4)

    for byte_val in blob:
        for bit_i in range(8):
            bit = (byte_val >> bit_i) & 1
            mosi = UI_MOSI if bit else 0
            dut.ui_in.value = base | UI_CFG_EN | mosi
            await ClockCycles(dut.clk, 3)
            dut.ui_in.value = base | UI_CFG_EN | mosi | UI_SCLK
            await ClockCycles(dut.clk, 3)

    dut.ui_in.value = base | UI_CFG_EN
    await ClockCycles(dut.clk, 6)
    assert int(dut.uio_oe.value) == 0, "All uio_oe[7:0] must stay 0 during cfg_en"
    dut.ui_in.value = base
    await ClockCycles(dut.clk, 6)


async def host_spi_xfer(dut, cmd: int, tx_byte: int = 0, proto_ui_bits: int = 0):
    base = proto_ui_bits & 0xF0
    dut.ui_in.value = base | UI_DATA_EN
    await ClockCycles(dut.clk, 5)

    tx_word = ((cmd & 0xFF) << 8) | (tx_byte & 0xFF)
    rx_word = 0

    for i in range(15, -1, -1):
        bit = (tx_word >> i) & 1
        mosi = UI_MOSI if bit else 0
        dut.ui_in.value = base | UI_DATA_EN | mosi
        await ClockCycles(dut.clk, 4)
        miso = (int(dut.uo_out.value) >> 6) & 1
        rx_word = (rx_word << 1) | miso
        dut.ui_in.value = base | UI_DATA_EN | mosi | UI_SCLK
        await ClockCycles(dut.clk, 4)

    dut.ui_in.value = base | UI_DATA_EN
    await ClockCycles(dut.clk, 5)
    dut.ui_in.value = base
    await ClockCycles(dut.clk, 5)
    return (rx_word >> 8) & 0xFF, rx_word & 0xFF


async def receive_uart_byte(dut, bit_mask=1, timeout=6000):
    for _ in range(timeout):
        if (int(dut.uo_out.value) & bit_mask) == 0:
            break
        await RisingEdge(dut.clk)
    else:
        raise AssertionError("Timed out waiting for UART start bit")

    await ClockCycles(dut.clk, UART_BIT_CYCLES // 2)
    assert (int(dut.uo_out.value) & bit_mask) == 0, "UART start bit glitch"

    val = 0
    for bit_i in range(8):
        await ClockCycles(dut.clk, UART_BIT_CYCLES)
        if int(dut.uo_out.value) & bit_mask:
            val |= (1 << bit_i)

    await ClockCycles(dut.clk, UART_BIT_CYCLES)
    assert (int(dut.uo_out.value) & bit_mask) != 0, "UART stop bit must be 1"
    return val


async def drive_uart_byte(dut, byte_val: int, ui_pin_mask: int = 1 << 4):
    dut.ui_in.value = 0
    await ClockCycles(dut.clk, UART_BIT_CYCLES)
    for i in range(8):
        dut.ui_in.value = ui_pin_mask if ((byte_val >> i) & 1) else 0
        await ClockCycles(dut.clk, UART_BIT_CYCLES)
    dut.ui_in.value = ui_pin_mask
    await ClockCycles(dut.clk, UART_BIT_CYCLES)


@cocotb.test()
async def test_1_reset_and_hot_reload(dut):
    """Prove clean reset, Program A -> rst_n -> Program B hot reload, and safe uio_oe."""
    await reset_chip(dut)
    await load_bitstream(dut, compile_program("uart_tx.dsl"))
    assert (int(dut.uo_out.value) & 0x07) == 0b001, "UART TX must idle with out0=1"

    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 10)
    assert int(dut.uio_oe.value) == 0
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 4)

    await load_bitstream(dut, compile_program("spi_mode0.dsl"))
    assert (int(dut.uo_out.value) & 0x07) == 0b100, "SPI Mode 0 must idle with CS_n(out2)=1"
    dut._log.info("PASS test_1_reset_and_hot_reload")


@cocotb.test()
async def test_2_uart_tx(dut):
    """Load uart_tx.dsl, push 'HI' over Host SPI, decode 115200-baud serial output."""
    await reset_chip(dut)
    await load_bitstream(dut, compile_program("uart_tx.dsl"))

    await host_spi_xfer(dut, cmd=0x01, tx_byte=0x48)
    b0 = await receive_uart_byte(dut)
    await host_spi_xfer(dut, cmd=0x01, tx_byte=0x49)
    b1 = await receive_uart_byte(dut)

    assert chr(b0) + chr(b1) == "HI", f"Expected 'HI', got 0x{b0:02x}, 0x{b1:02x}"
    for _ in range(400):
        await RisingEdge(dut.clk)
        assert (int(dut.uo_out.value) & 1) == 1, "Spurious UART start bit after TX FIFO drained"
    dut._log.info("PASS test_2_uart_tx: decoded 'HI' + clean idle")


@cocotb.test()
async def test_3_uart_rx_and_glitch_reject(dut):
    """Load uart_rx.dsl, inject short start glitch + valid 0xA5 frame, read back via Host SPI."""
    rx_idle = 1 << 4
    await reset_chip(dut, ui_idle_high=rx_idle)
    await load_bitstream(dut, compile_program("uart_rx.dsl"), proto_ui_bits=rx_idle)

    dut.ui_in.value = 0
    await ClockCycles(dut.clk, 20)
    dut.ui_in.value = rx_idle
    await ClockCycles(dut.clk, 400)
    assert ((int(dut.uo_out.value) >> 7) & 1) == 0, "Glitch should not push RX byte"

    await drive_uart_byte(dut, 0xA5, ui_pin_mask=rx_idle)
    await ClockCycles(dut.clk, 50)
    assert ((int(dut.uo_out.value) >> 7) & 1) == 1, "HOST_RX_VALID should be 1"

    _, got = await host_spi_xfer(dut, cmd=0x02, tx_byte=0x00, proto_ui_bits=rx_idle)
    assert got == 0xA5, f"Expected 0xA5, got 0x{got:02x}"
    dut._log.info(f"PASS test_3_uart_rx_and_glitch_reject: 0x{got:02x}")


@cocotb.test()
async def test_4_spi_modes_0_to_3(dut):
    """Verify full-duplex SPI Master across all 4 CPOL/CPHA modes."""
    await reset_chip(dut)
    cases = [
        ("spi_mode0.dsl", 0, 0, 0xA5, 0x3C),
        ("spi_mode1.dsl", 0, 1, 0x5A, 0xC3),
        ("spi_mode2.dsl", 1, 0, 0x9E, 0x71),
        ("spi_mode3.dsl", 1, 1, 0xD2, 0x4B),
    ]
    for fname, cpol, cpha, mosi_b, miso_b in cases:
        await load_bitstream(dut, compile_program(fname))
        miso_bit = (miso_b >> 7) & 1
        proto_bits = (1 << 4) if miso_bit else 0
        await host_spi_xfer(dut, cmd=0x01, tx_byte=mosi_b, proto_ui_bits=proto_bits)

        prev_sclk, slave_in, bits, idx = cpol, 0, 0, 7
        for _ in range(320):
            uo = int(dut.uo_out.value)
            mosi, sclk, cs_n = (uo >> 0) & 1, (uo >> 1) & 1, (uo >> 2) & 1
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
                    miso_bit = (miso_b >> idx) & 1
                    if cpha == 1:
                        idx = max(0, idx - 1)
            prev_sclk = sclk
            dut.ui_in.value = (1 << 4) if miso_bit else 0
            await RisingEdge(dut.clk)

        _, rx_got = await host_spi_xfer(dut, cmd=0x02, tx_byte=0x00)
        assert bits == 8 and slave_in == mosi_b, f"{fname}: MOSI expected 0x{mosi_b:02x}, got 0x{slave_in:02x}"
        assert rx_got == miso_b, f"{fname}: MISO expected 0x{miso_b:02x}, got 0x{rx_got:02x}"
        dut._log.info(f"PASS {fname}: MOSI=0x{slave_in:02x}, MISO=0x{rx_got:02x}")


@cocotb.test()
async def test_5_i2c_master_open_drain(dut):
    """Verify I2C START + 0xA6 + ACK(0) + STOP and electrical open-drain safety."""
    await reset_chip(dut)
    await load_bitstream(dut, compile_program("i2c_master.dsl"))
    await host_spi_xfer(dut, cmd=0x01, tx_byte=0xA6)

    psda, pscl = 1, 1
    saw_start = saw_stop = False
    ibits = []
    ack_on = ack_done = False

    for _ in range(7000):
        assert (int(dut.uio_out.value) & 0x03) == 0, "Open-drain violation: uio_out[1:0] drove HIGH!"
        oe = int(dut.uio_oe.value) & 0x03
        msda = 0 if (oe & 1) else 1
        mscl = 0 if (oe & 2) else 1
        sda = msda & (0 if ack_on else 1)
        scl = mscl

        if pscl and scl and psda and not sda:
            saw_start = True
        if pscl and scl and not psda and sda:
            saw_stop = True
        if not pscl and scl and saw_start and not saw_stop and len(ibits) < 8:
            ibits.append(sda)
        if pscl and not scl and saw_start:
            if len(ibits) == 8 and not ack_on and not ack_done:
                ack_on = True
            elif ack_on:
                ack_on, ack_done = False, True

        psda, pscl = sda, scl
        dut.uio_in.value = 0xFC | (scl << 1) | sda
        await RisingEdge(dut.clk)

    val = sum(b << (7 - i) for i, b in enumerate(ibits))
    _, ack = await host_spi_xfer(dut, cmd=0x02, tx_byte=0x00)
    assert saw_start and saw_stop, f"I2C framing failed: start={saw_start}, stop={saw_stop}"
    assert val == 0xA6 and ack == 0, f"I2C mismatch: byte=0x{val:02x}, ack={ack}"
    dut._log.info(f"PASS test_5_i2c_master_open_drain: START + 0x{val:02x} + ACK({ack}) + STOP")


@cocotb.test()
async def test_6_zero_cpu_uart_to_spi_bridge(dut):
    """Autonomous Dual-Engine Bridge: Engine 0 UART RX -> TOK0 FIFO -> Engine 1 SPI TX."""
    rx_idle = 1 << 4
    await reset_chip(dut, ui_idle_high=rx_idle)
    await load_bitstream(dut, compile_program("uart_to_spi_bridge.dsl"), proto_ui_bits=rx_idle)

    spi_captured = 0
    spi_bits = 0
    prev_sclk = 0

    async def spi_sniffer():
        nonlocal spi_captured, spi_bits, prev_sclk
        for _ in range(7000):
            uo = int(dut.uo_out.value)
            mosi, sclk, cs_n = (uo >> 3) & 1, (uo >> 4) & 1, (uo >> 5) & 1
            if cs_n == 0 and prev_sclk == 0 and sclk == 1:
                spi_captured = ((spi_captured << 1) | mosi) & 0xFF
                spi_bits += 1
            prev_sclk = sclk
            await RisingEdge(dut.clk)

    sniffer = cocotb.start_soon(spi_sniffer())
    await drive_uart_byte(dut, 0x6D, ui_pin_mask=rx_idle)
    await ClockCycles(dut.clk, 500)
    sniffer.cancel()

    assert spi_bits == 8 and spi_captured == 0x6D, f"Bridge failed: bits={spi_bits}, got=0x{spi_captured:02x}"
    dut._log.info(f"PASS test_6_zero_cpu_uart_to_spi_bridge: UART(0x6D) -> TOK0 -> SPI(0x{spi_captured:02x})")


@cocotb.test()
async def test_7_priority_and_lockstep_fuzz(dut):
    """Prove lowest-index rule priority tiebreak + seeded random SPI fuzzing vs golden model."""
    await reset_chip(dut)

    prio_dsl = """
engine 0:
  config init_out = 0
  state IDLE:
    on tx_valid & tmr_zero -> out0=1, shift=load_tx, goto DONE
    on tx_valid            -> out0=0, shift=load_tx, goto DONE
  state DONE:
    on always -> goto DONE
"""
    _, blob = compile_text(prio_dsl, "prio_tie.dsl")
    await load_bitstream(dut, blob)
    await host_spi_xfer(dut, cmd=0x01, tx_byte=0x55)
    await ClockCycles(dut.clk, 10)
    assert (int(dut.uo_out.value) & 1) == 1, "Priority encoder failed: rule 0 must beat rule 1"

    rng = random.Random(20261229)
    eng_spi, chip_spi, spi_blob = compile_text((PROG_DIR / "spi_mode0.dsl").read_text(), "spi_mode0.dsl", return_chip=True)
    await load_bitstream(dut, spi_blob)
    gsim = ChipSim(eng_spi, chip_spi)

    for _ in range(16):
        mosi_b = rng.randrange(0, 256)
        miso_b = rng.randrange(0, 256)

        gsim.push_host_tx(mosi_b)
        g_psclk, g_sin, g_idx = 0, 0, 7
        g_miso = (miso_b >> 7) & 1
        for _ in range(300):
            gm, gs, gcs = gsim.eng[0].out
            if gcs == 0:
                if g_psclk == 0 and gs == 1:
                    g_sin = ((g_sin << 1) | gm) & 0xFF
                elif g_psclk == 1 and gs == 0:
                    g_idx = max(0, g_idx - 1)
                    g_miso = (miso_b >> g_idx) & 1
            g_psclk = gs
            gsim.tick(eng0_pins=(g_miso, 0, 1, 1))
        g_rx = gsim.pop_host_rx()
        assert g_sin == mosi_b and g_rx == miso_b

        miso_bit = (miso_b >> 7) & 1
        await host_spi_xfer(dut, cmd=0x01, tx_byte=mosi_b, proto_ui_bits=(1 << 4) if miso_bit else 0)
        psclk, sin, idx = 0, 0, 7
        for _ in range(280):
            uo = int(dut.uo_out.value)
            m, s, cs = (uo >> 0) & 1, (uo >> 1) & 1, (uo >> 2) & 1
            if cs == 0:
                if psclk == 0 and s == 1:
                    sin = ((sin << 1) | m) & 0xFF
                elif psclk == 1 and s == 0:
                    idx = max(0, idx - 1)
                    miso_bit = (miso_b >> idx) & 1
            psclk = s
            dut.ui_in.value = (1 << 4) if miso_bit else 0
            await RisingEdge(dut.clk)
        _, rx_got = await host_spi_xfer(dut, cmd=0x02, tx_byte=0x00)
        assert sin == g_sin and rx_got == g_rx

    dut._log.info("PASS test_7_priority_and_lockstep_fuzz (priority + 16 random SPI frames)")


@cocotb.test()
async def test_8_ws2812b_pulse_width(dut):
    """Post-silicon generality demo: WS2812B 800 kHz pulse-width protocol (0 RTL edits)."""
    await reset_chip(dut)
    await load_bitstream(dut, compile_program("ws2812b.dsl"))
    high_runs = []
    cur_high = 0

    async def pulse_sampler():
        nonlocal cur_high
        for _ in range(1100):
            p = int(dut.uo_out.value) & 1
            if p == 1:
                cur_high += 1
            elif cur_high > 0:
                high_runs.append(cur_high)
                cur_high = 0
            await RisingEdge(dut.clk)

    sampler = cocotb.start_soon(pulse_sampler())
    await host_spi_xfer(dut, cmd=0x01, tx_byte=0xB4)
    await ClockCycles(dut.clk, 750)
    sampler.cancel()

    decoded = 0
    for h in high_runs:
        decoded = (decoded << 1) | (1 if h > 35 else 0)
    assert high_runs == [48, 24, 48, 48, 24, 48, 24, 24] and decoded == 0xB4
    dut._log.info(f"PASS test_8_ws2812b_pulse_width: 0x{decoded:02x} (high pulse cycles={high_runs})")


@cocotb.test()
async def test_9_ethernet_10baset_tx_and_pin_trace(dut):
    """10.000 Mbps IEEE 802.3 10BASE-T Manchester TX + live HW CRC-32 FCS + triggered Pin-Trace readout."""
    await reset_chip(dut)
    await load_bitstream(dut, compile_program("ethernet_10baset_tx.dsl"))

    # Confirm idle is TP_IDL (uo[2]=1, TX+=0, TX-=0)
    assert (int(dut.uo_out.value) & 0x07) == 0b100, "10BASE-T must idle in TP_IDL"

    payload = b"J"  # Single-byte frame -> 8 data + 32 FCS = 40 bits * 6 cyc = 240 active cycles
    active_samples = []

    async def eth_sampler():
        for _ in range(600):
            uo = int(dut.uo_out.value) & 0x07
            if (uo & 4) == 0:
                active_samples.append((uo & 1, (uo >> 1) & 1))
            await RisingEdge(dut.clk)

    sampler = cocotb.start_soon(eth_sampler())
    await host_spi_xfer(dut, cmd=0x01, tx_byte=payload[0])
    await ClockCycles(dut.clk, 360)
    sampler.cancel()

    assert len(active_samples) == 40 * 6, f"Expected 240 active cycles (40 bits @ 6 cyc/bit), got {len(active_samples)}"
    bits = []
    for i in range(40):
        h0 = active_samples[i * 6 : i * 6 + 3]
        h1 = active_samples[i * 6 + 3 : i * 6 + 6]
        assert len(set(h0)) == 1 and len(set(h1)) == 1, f"Manchester half-bit glitch at bit {i}"
        assert h0[0] in ((1, 0), (0, 1)) and h1[0] == (1 - h0[0][0], 1 - h0[0][1])
        bits.append(0 if h0[0] == (1, 0) else 1)

    got_byte = sum(bits[k] << k for k in range(8))
    got_fcs = sum(bits[8 + k] << k for k in range(32))
    exp_fcs = zlib.crc32(payload) & 0xFFFFFFFF
    assert got_byte == payload[0] and got_fcs == exp_fcs, (
        f"10BASE-T mismatch: byte=0x{got_byte:02x}, fcs=0x{got_fcs:08x} vs 0x{exp_fcs:08x}"
    )

    # Verify hardware Pin-Trace analyzer triggered automatically and captured active Manchester transitions
    st, ts_lo = await host_spi_xfer(dut, cmd=0x05)
    _, ts_hi = await host_spi_xfer(dut, cmd=0x06)
    assert (st >> 6) & 1 == 1, f"Expected trace_done=1 in status=0x{st:02x}"
    trig_ts = (ts_hi << 8) | ts_lo
    assert trig_ts > 0, "Expected non-zero trigger timestamp"

    trace_words = []
    for _ in range(512):
        _, lo = await host_spi_xfer(dut, cmd=0x04)
        _, hi = await host_spi_xfer(dut, cmd=0x04)
        trace_words.append((hi << 8) | lo)
    # 512x16 SRAM trace: trigger is at index 256; pre-trigger [220:255] shows TP_IDL (bit 4=1), post [260:320] active TX (bit 4=0)
    pre_idle = sum(1 for w in trace_words[220:255] if ((w >> 4) & 1) == 1)
    post_act = sum(1 for w in trace_words[260:320] if ((w >> 4) & 1) == 0)
    assert pre_idle >= 25 and post_act >= 40, f"Pin-trace pre/post mismatch: pre_idle={pre_idle}, post_act={post_act}"
    dut._log.info(
        f"PASS test_9_ethernet_10baset_tx_and_pin_trace: 10.000 Mbps byte=0x{got_byte:02x}, "
        f"CRC-32=0x{got_fcs:08x}, trace_ts={trig_ts}, pre_idle={pre_idle}, post_act={post_act}"
    )


@cocotb.test()
async def test_10_usb_ls_tx_nrzi_stuffing_crc16(dut):
    """USB 1.1 Low-Speed TX: 1.5000 Mbps NRZI + 6-ones hardware bit-stuffing + CRC-16 + SE0 EOP."""
    await reset_chip(dut)
    await load_bitstream(dut, compile_program("usb_ls_tx.dsl"))

    # Idle must be J-state (uo[1:0] = 2'b01, SE0=0)
    assert (int(dut.uo_out.value) & 0x07) == 0b001, f"USB LS must idle in J-state, got {int(dut.uo_out.value)&7:03b}"

    payload = bytes([0xFF])  # 8 consecutive ones forces USB 6-ones bit-stuffing!
    samples = []

    async def usb_sampler():
        for _ in range(1800):
            uo = int(dut.uo_out.value) & 0x07
            samples.append((uo & 1, (uo >> 1) & 1))
            await RisingEdge(dut.clk)

    sampler = cocotb.start_soon(usb_sampler())
    await host_spi_xfer(dut, cmd=0x01, tx_byte=payload[0])
    await ClockCycles(dut.clk, 1300)
    sampler.cancel()

    se0_indices = [i for i, s in enumerate(samples) if s == (0, 0)]
    assert len(se0_indices) == 80, f"Expected exact 80-cycle SE0 EOP, got {len(se0_indices)}"
    se0_start = se0_indices[0]

    # Count back 40-cycle bit cells from SE0 start to find the exact transmitted wire bitstream
    # (1 data byte + 2 CRC bytes = 24 unstuffed bits + >=1 stuff bit)
    # Locate first K-state transition (since 0xFF starts with 6 ones in J, bit 6 is stuffed 0 -> K transition!)
    first_k = next(i for i, s in enumerate(samples[:se0_start]) if s == (0, 1))
    # First K-state is right after the 6 leading J-state ones (6 * 40 = 240 cycles earlier)
    frame_start = first_k - 6 * 40
    assert (se0_start - frame_start) % 40 == 0, f"Frame duration not multiple of 40 cycles: {se0_start - frame_start}"
    nbits = (se0_start - frame_start) // 40

    prev_s = 1
    raw_bits = []
    for k in range(nbits):
        s = samples[frame_start + k * 40 + 20][0]
        raw_bits.append(1 if s == prev_s else 0)
        prev_s = s

    destuffed, ones, stuffs = [], 0, 0
    for b in raw_bits:
        if ones == 6:
            assert b == 0, "USB bit-stuffing failure: expected 0 after 6 ones"
            stuffs += 1
            ones = 0
            continue
        destuffed.append(b)
        ones = (ones + 1) if b == 1 else 0

    assert stuffs >= 1 and len(destuffed) == 24, f"Expected >=1 stuff & 24 bits, got stuffs={stuffs}, len={len(destuffed)}"
    got_byte = sum(destuffed[k] << k for k in range(8))
    got_crc = sum(destuffed[8 + k] << k for k in range(16))

    crc = 0xFFFF
    for k in range(8):
        fb = (crc & 1) ^ ((payload[0] >> k) & 1)
        crc = (crc >> 1) ^ (0xA001 if fb else 0)
    exp_crc = (~crc) & 0xFFFF
    assert got_byte == payload[0] and got_crc == exp_crc, (
        f"USB LS mismatch: byte=0x{got_byte:02x}, crc=0x{got_crc:04x} vs 0x{exp_crc:04x}"
    )
    dut._log.info(f"PASS test_10_usb_ls_tx_nrzi_stuffing_crc16: 0x{got_byte:02x}, stuffs={stuffs}, CRC-16=0x{got_crc:04x}, SE0=80 cyc")


@cocotb.test()
async def test_11_onewire_open_drain_master(dut):
    """Dallas/Maxim 1-Wire Master open-drain pulse-width write (0 RTL edits)."""
    await reset_chip(dut)
    await load_bitstream(dut, compile_program("onewire_master.dsl"))

    low_runs = []
    cur_low = 0

    async def ow_sampler():
        nonlocal cur_low
        for _ in range(4000):
            assert (int(dut.uio_out.value) & 0x01) == 0, "1-Wire open-drain violation!"
            oe = int(dut.uio_oe.value) & 0x01
            if oe == 1:
                cur_low += 1
            elif cur_low > 0:
                low_runs.append(cur_low)
                cur_low = 0
            await RisingEdge(dut.clk)

    sampler = cocotb.start_soon(ow_sampler())
    await host_spi_xfer(dut, cmd=0x01, tx_byte=0xA5)  # LSB-first: 1,0,1,0,0,1,0,1
    await ClockCycles(dut.clk, 3500)
    sampler.cancel()

    assert len(low_runs) == 8, f"Expected 8 1-Wire slots, got {low_runs}"
    decoded = sum((1 if r < 100 else 0) << i for i, r in enumerate(low_runs))
    assert decoded == 0xA5, f"1-Wire mismatch: got 0x{decoded:02x}, runs={low_runs}"
    dut._log.info(f"PASS test_11_onewire_open_drain_master: 0x{decoded:02x}, low_cycles={low_runs}")


@cocotb.test()
async def test_12_quad_concurrent_and_pin_ownership_guard(dut):
    """Prove all 4 engines run simultaneously + hardware pin_oe_mask blocks unauthorized drives & latches oe_fault."""
    rx_idle = 1 << 4
    await reset_chip(dut, ui_idle_high=rx_idle)
    await load_bitstream(dut, compile_program("quad_concurrent.dsl"), proto_ui_bits=rx_idle)

    spi_captured, spi_bits, prev_sclk = 0, 0, 0
    eng2_toggles, prev_e2 = 0, 0
    eng3_pulses, prev_e3 = 0, 0

    async def monitor():
        nonlocal spi_captured, spi_bits, prev_sclk, eng2_toggles, prev_e2, eng3_pulses, prev_e3
        for _ in range(7000):
            uo = int(dut.uo_out.value)
            oe = int(dut.uio_oe.value)
            mosi, sclk, cs_n = (uo >> 3) & 1, (uo >> 4) & 1, (uo >> 5) & 1
            if cs_n == 0 and prev_sclk == 0 and sclk == 1:
                spi_captured = ((spi_captured << 1) | mosi) & 0xFF
                spi_bits += 1
            prev_sclk = sclk
            e2 = (oe >> 4) & 1
            e3 = (oe >> 6) & 1
            if e2 != prev_e2:
                eng2_toggles += 1
            if prev_e3 == 0 and e3 == 1:
                eng3_pulses += 1
            prev_e2, prev_e3 = e2, e3
            await RisingEdge(dut.clk)

    mon = cocotb.start_soon(monitor())
    await drive_uart_byte(dut, 0xC3, ui_pin_mask=rx_idle)
    await ClockCycles(dut.clk, 500)
    mon.cancel()

    assert spi_bits == 8 and spi_captured == 0xC3, f"Quad bridge failed: bits={spi_bits}, got=0x{spi_captured:02x}"
    assert eng2_toggles >= 10, f"Engine 2 should toggle independently, got {eng2_toggles}"
    assert eng3_pulses >= 1, f"Engine 3 should react to ENG0 shared_flag[0], got {eng3_pulses}"

    # Part B: Hardware Pin-Ownership Guard fault isolation test
    fault_dsl = """
chip pin_oe_mask = 0xFE
engine 0:
  config od_mode = 1
  config allow_oe_fault = 1
  state S0:
    on always -> oe0=pull, goto S0
"""
    _, fblob = compile_text(fault_dsl, "oe_fault_test.dsl")
    await load_bitstream(dut, fblob)
    await ClockCycles(dut.clk, 10)
    assert (int(dut.uio_oe.value) & 0x01) == 0, "Hardware pin_oe_mask failed to block uio_oe[0]!"
    st_before, _ = await host_spi_xfer(dut, cmd=0x00)
    assert (st_before >> 7) & 1 == 1, f"Expected sticky oe_fault=1, status=0x{st_before:02x}"
    dut._log.info(
        f"PASS test_12_quad_concurrent_and_pin_ownership_guard: "
        f"4-eng bridge=0x{spi_captured:02x}, eng2_toggles={eng2_toggles}, eng3_sync={eng3_pulses}, oe_fault=1"
    )


@cocotb.test()
async def test_13_can_tx_stuffing_crc15(dut):
    """CAN 2.0A 1.000 Mbps TX: 5-identical hardware bit-stuffing + live CRC-15 + delimiter."""
    await reset_chip(dut)
    await load_bitstream(dut, compile_program("can_tx.dsl"))
    assert (int(dut.uo_out.value) & 0x01) == 1, "CAN TX must idle recessive (1)"

    payload = bytes([0x00, 0xA5])
    samples = []

    async def can_sampler():
        for _ in range(3200):
            samples.append(int(dut.uo_out.value) & 0x01)
            await RisingEdge(dut.clk)

    sampler = cocotb.start_soon(can_sampler())
    await host_spi_xfer(dut, cmd=0x01, tx_byte=payload[0])
    await host_spi_xfer(dut, cmd=0x01, tx_byte=payload[1])
    await ClockCycles(dut.clk, 2600)
    sampler.cancel()

    sof = samples.index(0)
    raw = []
    for k in range(40):
        cell = samples[sof + k * 60 : sof + (k + 1) * 60]
        assert len(set(cell)) == 1, f"CAN bit {k} jitter in RTL/GLS"
        raw.append(cell[0])

    destuffed, run_len, last_b, stuffs, pos = [], 0, None, 0, 0
    while len(destuffed) < 31:
        b = raw[pos]
        pos += 1
        if run_len == 5:
            assert b == (1 - last_b), f"CAN stuff violation at bit {pos-1}"
            stuffs += 1
            last_b, run_len = b, 1
            continue
        destuffed.append(b)
        run_len = (run_len + 1) if b == last_b else 1
        last_b = b

    assert raw[pos] == 1 and stuffs >= 1, f"CAN delimiter/stuff error: delim={raw[pos]}, stuffs={stuffs}"
    got_data = bytes(sum(destuffed[i * 8 + k] << (7 - k) for k in range(8)) for i in range(2))
    got_crc = sum(destuffed[16 + k] << (14 - k) for k in range(15))

    crc = 0
    for byte in payload:
        for k in range(8):
            fb = ((crc >> 14) & 1) ^ ((byte >> (7 - k)) & 1)
            crc = ((crc << 1) ^ (0x4599 if fb else 0)) & 0x7FFF

    assert got_data == payload and got_crc == crc, (
        f"CAN mismatch: data={got_data.hex()} crc=0x{got_crc:04x} vs 0x{crc:04x}"
    )
    dut._log.info(f"PASS test_13_can_tx_stuffing_crc15: 1.000 Mbps data={got_data.hex()}, stuffs={stuffs}, CRC-15=0x{got_crc:04x}")
