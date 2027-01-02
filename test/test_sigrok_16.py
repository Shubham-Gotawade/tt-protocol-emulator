# SPDX-FileCopyrightText: © 2026 Shubham Gotawade
# SPDX-License-Identifier: Apache-2.0
"""
Captures 16 IEEE 1364 .vcd waveforms DIRECTLY from real Rulewire Verilog RTL pins
(src/*.v @ genuine 60.0 MHz) into artifacts/private_kit/vcd_rtl/ for independent
third-party sigrok-cli (libsigrokdecode) verification across 13 decoder stacks.
"""

import sys
from pathlib import Path

import cocotb
from cocotb.triggers import ClockCycles, RisingEdge

import test as base  # noqa: E402

REPO_ROOT = next(d for d in Path(__file__).resolve().parents if (d / "src").is_dir())
sys.path.insert(0, str(REPO_ROOT / "tools"))
from p4c import compile_text, BITSTREAM_BYTES  # noqa: E402

OUT_DIR = REPO_ROOT / "build" / "vcd_rtl"


def load_prog(name: str) -> bytes:
    for d in (REPO_ROOT / "programs", REPO_ROOT / "artifacts/private_kit/post_freeze/programs"):
        p = d / name
        if p.exists():
            _, blob = compile_text(p.read_text(), name)
            assert len(blob) == BITSTREAM_BYTES
            return blob
    raise FileNotFoundError(name)


def write_vcd_10ns(vcd_path: Path, signals: list, samples: list):
    """Write standard IEEE 1364 VCD on a 10ns (100 MHz) timebase from real 60.0 MHz RTL ticks."""
    vcd_path.parent.mkdir(parents=True, exist_ok=True)
    ids = [chr(33 + i) for i in range(len(signals))]
    with vcd_path.open("w") as f:
        f.write("$timescale 10ns $end\n")
        f.write("$scope module rulewire_rtl $end\n")
        for sym, name in zip(ids, signals):
            f.write(f"$var wire 1 {sym} {name} $end\n")
        f.write("$upscope $end\n$enddefinitions $end\n")
        prev = None
        last_t = -1
        for cyc, vec in enumerate(samples):
            t10 = round(cyc * (100.0 / 60.0))
            if prev is None:
                f.write("#0\n$dumpvars\n")
                for sym, v in zip(ids, vec):
                    f.write(f"{v & 1}{sym}\n")
                f.write("$end\n")
                prev = vec
                last_t = 0
            elif vec != prev:
                if t10 <= last_t:
                    t10 = last_t + 1
                f.write(f"#{t10}\n")
                for sym, v, pv in zip(ids, vec, prev):
                    if v != pv:
                        f.write(f"{v & 1}{sym}\n")
                prev = vec
                last_t = t10
        end_t = max(last_t + 20, round(len(samples) * (100.0 / 60.0)))
        f.write(f"#{end_t}\n")


@cocotb.test()
async def test_dump_16_real_verilog_vcds_for_sigrok(dut):
    """Run 16 real-time 60 MHz protocols on Rulewire Verilog RTL and export VCDs for sigrok-cli."""

    # --- A. 13 TX / Master protocols driven directly via Host SPI ---
    tx_cases = [
        ("rtl_uart_tx.vcd",         "uart_tx.dsl",            b"HI",                 12500, ["tx"],
         lambda d: (int(d.uo_out.value) & 1,)),
        ("rtl_uart_nco_921600.vcd", "uart_nco_921600_tx.dsl", b"RULEWIRE_60MHZ!!",   13200, ["tx"],
         lambda d: (int(d.uo_out.value) & 1,)),
        ("rtl_spi_mode0.vcd",       "spi_mode0.dsl",          b"\xA5",                650, ["mosi", "sclk", "cs"],
         lambda d: (int(d.uo_out.value) & 1, (int(d.uo_out.value) >> 1) & 1, (int(d.uo_out.value) >> 2) & 1)),
        ("rtl_i2c_master.vcd",      "i2c_master.dsl",         b"\xA6",               7000, ["sda", "scl"],
         lambda d: (0 if (int(d.uio_oe.value) & 1) else 1, 0 if (int(d.uio_oe.value) & 2) else 1)),
        ("rtl_jtag_master.vcd",     "jtag_master.dsl",        b"\xA7",               1100, ["tdi", "tck", "tms"],
         lambda d: (int(d.uo_out.value) & 1, (int(d.uo_out.value) >> 1) & 1, (int(d.uo_out.value) >> 2) & 1)),
        ("rtl_i2s_audio.vcd",       "i2s_audio_tx.dsl",       b"\xA5\x3C\xF1\x28", 2200, ["sd", "sck", "ws"],
         lambda d: (int(d.uo_out.value) & 1, (int(d.uo_out.value) >> 1) & 1, (int(d.uo_out.value) >> 2) & 1)),
        ("rtl_usb_ls.vcd",          "usb_ls_tx.dsl",          b"\xFF",               1600, ["dm", "dp", "se0"],
         lambda d: (int(d.uo_out.value) & 1, (int(d.uo_out.value) >> 1) & 1, (int(d.uo_out.value) >> 2) & 1)),
        ("rtl_dmx512.vcd",          "dmx512_tx.dsl",          b"\x00\xFF\x7F",    16800, ["dmx"],
         lambda d: (int(d.uo_out.value) & 1,)),
        ("rtl_midi_tx.vcd",         "midi_tx.dsl",            b"\x90\x3C\x7F",    64000, ["midi"],
         lambda d: (int(d.uo_out.value) & 1,)),
        ("rtl_modbus_rtu.vcd",      "modbus_rtu_tx.dsl",      b"\x01\x03\x02\x12\x34", 11500, ["tx"],
         lambda d: (int(d.uo_out.value) & 1,)),
        ("rtl_ps2_tx.vcd",          "ps2_device_tx.dsl",      b"\x1C\xF0",         13500, ["data", "clk"],
         lambda d: (0 if (int(d.uio_oe.value) & 1) else 1, 0 if (int(d.uio_oe.value) & 2) else 1)),
        ("rtl_ws2812b.vcd",         "ws2812b.dsl",            b"\xAA\x55\xF0",     5800, ["din"],
         lambda d: (int(d.uo_out.value) & 1,)),
        ("rtl_wiegand26.vcd",       "wiegand26_tx.dsl",       b"\x2B\x94\xE1",    11500, ["d0", "d1"],
         lambda d: (int(d.uo_out.value) & 1, (int(d.uo_out.value) >> 1) & 1)),
    ]

    for vcd_name, prog, payload, cycs, sigs, sample_fn in tx_cases:
        await base.reset_chip(dut)
        dut.uio_in.value = 0xFF
        await base.load_bitstream(dut, load_prog(prog))
        await ClockCycles(dut.clk, 20)

        samps = []

        async def sampler():
            for _ in range(cycs):
                samps.append(sample_fn(dut))
                await RisingEdge(dut.clk)

        t = cocotb.start_soon(sampler())
        for b in payload:
            await base.host_spi_xfer(dut, cmd=0x01, tx_byte=b)
        await ClockCycles(dut.clk, max(100, cycs - len(payload) * 100))
        while len(samps) < cycs:
            await RisingEdge(dut.clk)
        t.cancel()

        out_p = OUT_DIR / vcd_name
        write_vcd_10ns(out_p, sigs, samps)
        dut._log.info(f"EXPORTED RTL VCD: {out_p.name:26s} ({len(samps):5d} cyc, {out_p.stat().st_size:5d} B)")

    # --- B. Interactive #14: SPI Flash Target (0x9F JEDEC ID via 1-cycle byte_eq) ---
    await base.reset_chip(dut)
    dut.uio_in.value = 0xFF
    await base.load_bitstream(dut, load_prog("spi_flash_target.dsl"))
    for b in (0xEF, 0x40, 0x18):
        await base.host_spi_xfer(dut, cmd=0x01, tx_byte=b)

    samps = []
    stop_flag = False

    async def spi_cap():
        while not stop_flag:
            ui = int(dut.ui_in.value)
            uio_i = int(dut.uio_in.value)
            uo = int(dut.uo_out.value)
            samps.append((uio_i & 1, (ui >> 4) & 1, (ui >> 5) & 1, uo & 1))
            await RisingEdge(dut.clk)

    t = cocotb.start_soon(spi_cap())
    dut.uio_in.value = 0xFF
    dut.ui_in.value = 0
    await ClockCycles(dut.clk, 30)
    dut.uio_in.value = 0xFE  # CS_n=0
    await ClockCycles(dut.clk, 20)
    for mb in (0x9F, 0x00, 0x00, 0x00):
        for k in range(8):
            bit = (mb >> (7 - k)) & 1
            dut.ui_in.value = bit << 5
            await ClockCycles(dut.clk, 15)
            dut.ui_in.value = (1 << 4) | (bit << 5)
            await ClockCycles(dut.clk, 15)
    dut.ui_in.value = 0
    await ClockCycles(dut.clk, 15)
    dut.uio_in.value = 0xFF  # CS_n=1
    await ClockCycles(dut.clk, 30)
    stop_flag = True
    t.cancel()
    write_vcd_10ns(OUT_DIR / "rtl_spi_flash_target.vcd", ["cs", "clk", "mosi", "miso"], samps)
    dut._log.info(f"EXPORTED RTL VCD: rtl_spi_flash_target.vcd   ({len(samps):5d} cyc)")

    # --- C. Interactive #15: I2C Master Sensor Read (START + 0xA7 + ACK + 0x6D + NACK + STOP) ---
    await base.reset_chip(dut)
    dut.uio_in.value = 0xFF
    await base.load_bitstream(dut, load_prog("i2c_master_read.dsl"))
    samps = []
    prev_sda, prev_scl, started, clk_idx, slave_sda = 1, 1, False, 0, 1
    sensor_byte = 0x6D

    async def i2c_rd_sensor():
        nonlocal prev_sda, prev_scl, started, clk_idx, slave_sda
        for _ in range(15000):
            oe = int(dut.uio_oe.value) & 3
            m_sda = 0 if (oe & 1) else 1
            m_scl = 0 if (oe & 2) else 1
            bs = m_sda & slave_sda
            bc = m_scl
            dut.uio_in.value = 0xFC | (bc << 1) | bs
            samps.append((bs, bc))
            if prev_scl and bc and prev_sda and not bs:
                started = True
            if started and not prev_scl and bc:
                clk_idx += 1
            if started and prev_scl and not bc:
                if clk_idx == 8:
                    slave_sda = 0
                elif 9 <= clk_idx <= 16:
                    slave_sda = (sensor_byte >> (16 - clk_idx)) & 1
                else:
                    slave_sda = 1
            prev_sda, prev_scl = bs, bc
            await RisingEdge(dut.clk)

    t = cocotb.start_soon(i2c_rd_sensor())
    await base.host_spi_xfer(dut, cmd=0x01, tx_byte=0xA7)
    await ClockCycles(dut.clk, 14600)
    t.cancel()
    write_vcd_10ns(OUT_DIR / "rtl_i2c_master_read.vcd", ["sda", "scl"], samps)
    dut._log.info(f"EXPORTED RTL VCD: rtl_i2c_master_read.vcd    ({len(samps):5d} cyc)")

    # --- D. Interactive #16: I2C Target 7-bit Address Match (0x52) + SCL Clock Stretch ---
    await base.reset_chip(dut)
    dut.uio_in.value = 0xFF
    await base.load_bitstream(dut, load_prog("i2c_target_stretch.dsl"))
    samps = []
    sda_m, scl_m = 1, 1

    async def step_i2c(n):
        for _ in range(n):
            oe = int(dut.uio_oe.value) & 3
            bs = sda_m & (0 if (oe & 1) else 1)
            bc = scl_m & (0 if (oe & 2) else 1)
            dut.uio_in.value = 0xFC | (bc << 1) | bs
            samps.append((bs, bc))
            await RisingEdge(dut.clk)

    await step_i2c(60)
    sda_m = 0; await step_i2c(60)
    scl_m = 0; await step_i2c(60)
    for k in range(8):
        sda_m = (0xA4 >> (7 - k)) & 1; await step_i2c(40)
        scl_m = 1; await step_i2c(80)
        scl_m = 0; await step_i2c(40)
    sda_m = 1; await step_i2c(40)
    scl_m = 1; await step_i2c(450)  # Observe target ACK + ~225-cyc SCL clock stretch!
    scl_m = 0; await step_i2c(80)
    sda_m = 0; await step_i2c(40)
    scl_m = 1; await step_i2c(40)
    sda_m = 1; await step_i2c(60)
    write_vcd_10ns(OUT_DIR / "rtl_i2c_target_stretch.vcd", ["sda", "scl"], samps)
    dut._log.info(f"EXPORTED RTL VCD: rtl_i2c_target_stretch.vcd ({len(samps):5d} cyc)")
