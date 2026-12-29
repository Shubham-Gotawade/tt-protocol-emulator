# SPDX-FileCopyrightText: © 2026 Shubham Gotawade
# SPDX-License-Identifier: Apache-2.0
"""cocotb 2.x RTL + Gate-Level verification suite for Micro-P4 Dual Match-Action ASIC."""

import random
import sys
from pathlib import Path

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, RisingEdge

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "tools"))
from p4c import compile_text  # noqa: E402
from sim import ChipSim       # noqa: E402

PROG_DIR = REPO_ROOT / "programs"
UART_BIT_CYCLES = 521  # 60 MHz / 115200 baud

UI_CFG_EN  = 1 << 0
UI_SCLK    = 1 << 1
UI_MOSI    = 1 << 2
UI_DATA_EN = 1 << 3


def compile_program(name: str) -> bytes:
    _, blob = compile_text((PROG_DIR / name).read_text(), name)
    assert len(blob) == 208
    return blob


async def reset_chip(dut, ui_idle_high=0):
    clock = Clock(dut.clk, 16666, unit="ps")  # ~60 MHz (even period for cocotb 2.x)
    cocotb.start_soon(clock.start())
    dut.ena.value = 1
    dut.ui_in.value = ui_idle_high
    dut.uio_in.value = 0x0F
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 12)
    assert (int(dut.uio_oe.value) & 0x0F) == 0, "uio_oe[3:0] must be 0 in reset"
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
            await ClockCycles(dut.clk, 4)
            dut.ui_in.value = base | UI_CFG_EN | mosi | UI_SCLK
            await ClockCycles(dut.clk, 4)

    dut.ui_in.value = base | UI_CFG_EN
    await ClockCycles(dut.clk, 6)
    assert (int(dut.uio_oe.value) & 0x0F) == 0, "uio_oe[3:0] must stay 0 during cfg_en"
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
    assert (int(dut.uio_oe.value) & 0x0F) == 0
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
    dut._log.info("PASS test_2_uart_tx: decoded 'HI'")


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
        dut.uio_in.value = 0x0C | (scl << 1) | sda
        await RisingEdge(dut.clk)

    val = sum(b << (7 - i) for i, b in enumerate(ibits))
    _, ack = await host_spi_xfer(dut, cmd=0x02, tx_byte=0x00)
    assert saw_start and saw_stop, f"I2C framing failed: start={saw_start}, stop={saw_stop}"
    assert val == 0xA6 and ack == 0, f"I2C mismatch: byte=0x{val:02x}, ack={ack}"
    dut._log.info(f"PASS test_5_i2c_master_open_drain: START + 0x{val:02x} + ACK({ack}) + STOP")


@cocotb.test()
async def test_6_zero_cpu_uart_to_spi_bridge(dut):
    """Autonomous Dual-Engine Bridge: Engine 0 UART RX -> Token FIFO -> Engine 1 SPI TX."""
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
    dut._log.info(f"PASS test_6_zero_cpu_uart_to_spi_bridge: UART(0x6D) -> Token FIFO -> SPI(0x{spi_captured:02x})")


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
    eng_spi, spi_blob = compile_text((PROG_DIR / "spi_mode0.dsl").read_text(), "spi_mode0.dsl")
    await load_bitstream(dut, spi_blob)
    gsim = ChipSim(eng_spi)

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
    assert high_runs == [48, 24, 48, 48, 24, 48, 24, 24] and decoded == 0xB4, f"WS2812B mismatch: runs={high_runs}, got=0x{decoded:02x}"
    dut._log.info(f"PASS test_8_ws2812b_pulse_width: 0x{decoded:02x} (high pulse cycles={high_runs})")
