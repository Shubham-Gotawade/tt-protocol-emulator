# SPDX-FileCopyrightText: © 2026 Shubham Gotawade
# SPDX-License-Identifier: Apache-2.0
"""
Post-freeze generality cocotb suite (6 new protocols, 0 RTL edits after v1.0-rtl-freeze).
Run standalone on RTL or frozen Post-PnR GLS:
  make -C test -B COCOTB_TEST_MODULES=test_post_freeze
  PDK_ROOT=/foss/pdks make -C test -B GATES=yes PDK=ihp-sg13cmos5l FST= COCOTB_TEST_MODULES=test_post_freeze
"""

import sys
from pathlib import Path

import cocotb
from cocotb.triggers import ClockCycles, RisingEdge

# Reuse reset/bitstream/host SPI helpers from test.py
import test as base  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "tools"))
from p4c import compile_text, BITSTREAM_BYTES  # noqa: E402

# Look in programs/ first, fallback to artifacts/private_kit/post_freeze/programs/ for private pre-Jan-17 testing
def load_post_program(name: str) -> bytes:
    for d in (REPO_ROOT / "programs", REPO_ROOT / "artifacts/private_kit/post_freeze/programs"):
        p = d / name
        if p.exists():
            _, blob = compile_text(p.read_text(), name)
            assert len(blob) == BITSTREAM_BYTES
            return blob
    raise FileNotFoundError(f"Program {name} not found")


@cocotb.test()
async def test_14_hdlc_ax25_tx_5x1_stuffing_crc16(dut):
    """HDLC/AX.25 1.000 Mbps TX: 0x7E flags + hardware 5x1 stuffing + live CRC-16-CCITT."""
    await base.reset_chip(dut)
    await base.load_bitstream(dut, load_post_program("hdlc_ax25_tx.dsl"))
    assert (int(dut.uo_out.value) & 1) == 1, "HDLC must idle MARK (1)"

    payload = bytes([0xFF, 0x3A])
    samps = []

    async def sampler():
        for _ in range(3800):
            samps.append(int(dut.uo_out.value) & 1)
            await RisingEdge(dut.clk)

    t = cocotb.start_soon(sampler())
    await base.host_spi_xfer(dut, cmd=0x01, tx_byte=payload[0])
    await base.host_spi_xfer(dut, cmd=0x01, tx_byte=payload[1])
    await ClockCycles(dut.clk, 3200)
    t.cancel()

    start = samps.index(0)
    raw = []
    for k in range(56):
        cell = samps[start + k * 60 : start + (k + 1) * 60]
        assert len(set(cell)) == 1, f"HDLC bit {k} jitter"
        raw.append(cell[0])
    assert raw[:8] == [0, 1, 1, 1, 1, 1, 1, 0], f"Bad opening 0x7E flag: {raw[:8]}"
    close_idx = next(i for i in range(8, len(raw) - 8) if raw[i : i + 8] == [0, 1, 1, 1, 1, 1, 1, 0])
    destuffed, ones, stuffs = [], 0, 0
    for b in raw[8:close_idx]:
        if ones == 5:
            assert b == 0, "HDLC 5x1 bit-stuffing failure"
            stuffs += 1
            ones = 0
            continue
        destuffed.append(b)
        ones = (ones + 1) if b == 1 else 0
    assert len(destuffed) == 32 and stuffs >= 1
    got_data = bytes(sum(destuffed[i * 8 + k] << k for k in range(8)) for i in range(2))
    got_fcs = sum(destuffed[16 + k] << k for k in range(16))
    crc = 0xFFFF
    for byte in payload:
        for k in range(8):
            fb = (crc & 1) ^ ((byte >> k) & 1)
            crc = (crc >> 1) ^ (0x8408 if fb else 0)
    exp_fcs = (~crc) & 0xFFFF
    assert got_data == payload and got_fcs == exp_fcs
    dut._log.info(f"PASS test_14_hdlc_ax25_tx: data={got_data.hex()}, stuffs={stuffs}, CRC-16-CCITT=0x{got_fcs:04x}")


@cocotb.test()
async def test_15_ps2_open_drain_hw_odd_parity(dut):
    """PS/2 Open-Drain Device TX repurposing wire_codec (crc_poly=0x01) as a HW odd-parity generator."""
    await base.reset_chip(dut)
    await base.load_bitstream(dut, load_post_program("ps2_device_tx.dsl"))

    for scancode in (0x1C, 0xF0, 0xFF):
        await base.host_spi_xfer(dut, cmd=0x01, tx_byte=scancode)
        prev_clk = 1
        bits = []
        for _ in range(7500):
            assert (int(dut.uio_out.value) & 0x03) == 0, "PS/2 open-drain violation!"
            oe = int(dut.uio_oe.value) & 0x03
            data = 0 if (oe & 1) else 1
            clk  = 0 if (oe & 2) else 1
            if prev_clk == 1 and clk == 0:
                bits.append(data)
            prev_clk = clk
            await RisingEdge(dut.clk)
            if len(bits) == 11:
                break
        await ClockCycles(dut.clk, 600)
        assert len(bits) == 11 and bits[0] == 0 and bits[10] == 1
        got = sum(bits[1 + i] << i for i in range(8))
        exp_par = 1 ^ (bin(scancode).count("1") & 1)
        assert got == scancode and bits[9] == exp_par, f"PS/2 mismatch: 0x{got:02x} par={bits[9]} vs {exp_par}"
    dut._log.info("PASS test_15_ps2_open_drain_hw_odd_parity (0x1C, 0xF0, 0xFF)")


@cocotb.test()
async def test_16_dmx512_tx_break_mab_slots(dut):
    """DMX512-A 250.000 kbaud TX: exact 92.0 us BREAK + 12.0 us MAB + 8N2 lighting slots."""
    await base.reset_chip(dut)
    await base.load_bitstream(dut, load_post_program("dmx512_tx.dsl"))

    slots = bytes([0x00, 0xFF, 0x7F])
    samps = []

    async def sampler():
        for _ in range(17000):
            samps.append(int(dut.uo_out.value) & 1)
            await RisingEdge(dut.clk)

    t = cocotb.start_soon(sampler())
    for b in slots:
        await base.host_spi_xfer(dut, cmd=0x01, tx_byte=b)
    await ClockCycles(dut.clk, 15500)
    t.cancel()

    brk_s = samps.index(0)
    i = brk_s
    while samps[i] == 0: i += 1
    brk_len = i - brk_s
    mab_s = i
    while samps[i] == 1: i += 1
    mab_len = i - mab_s
    assert brk_len == 5520 and mab_len == 720, f"DMX BREAK/MAB mismatch: {brk_len}, {mab_len}"
    pos = i
    got = []
    for _ in range(3):
        assert samps[pos + 120] == 0
        v = sum((1 << k) for k in range(8) if samps[pos + (k + 1) * 240 + 120])
        assert samps[pos + 9 * 240 + 120] == 1 and samps[pos + 10 * 240 + 120] == 1
        got.append(v)
        pos += 12 * 240
    assert bytes(got) == slots
    dut._log.info(f"PASS test_16_dmx512_tx_break_mab_slots: BREAK=92.0us, MAB=12.0us, slots={[hex(x) for x in got]}")


@cocotb.test()
async def test_17_nec_ir_pulse_distance(dut):
    """NEC IR Remote pulse-distance TX (fixed mark, 1:1 vs 1:3 space ratio)."""
    await base.reset_chip(dut)
    await base.load_bitstream(dut, load_post_program("nec_ir_tx.dsl"))

    cmd_bytes = bytes([0x5A, 0xA5])
    runs = []
    cur_v, cur_n = 0, 0

    async def sampler():
        nonlocal cur_v, cur_n
        for _ in range(4600):
            v = int(dut.uo_out.value) & 1
            if v == cur_v:
                cur_n += 1
            else:
                runs.append((cur_v, cur_n))
                cur_v, cur_n = v, 1
            await RisingEdge(dut.clk)

    t = cocotb.start_soon(sampler())
    await base.host_spi_xfer(dut, cmd=0x01, tx_byte=cmd_bytes[0])
    await base.host_spi_xfer(dut, cmd=0x01, tx_byte=cmd_bytes[1])
    await ClockCycles(dut.clk, 4100)
    t.cancel()

    pulses = runs[1:]
    assert pulses[0] == (1, 480) and pulses[1] == (0, 180) and pulses[-1] == (1, 60)
    pairs = pulses[2:-1]
    assert len(pairs) == 32
    bits = [1 if pairs[i + 1][1] == 180 else 0 for i in range(0, 32, 2)]
    got = bytes(sum(bits[b * 8 + k] << k for k in range(8)) for b in range(2))
    assert got == cmd_bytes
    dut._log.info(f"PASS test_17_nec_ir_pulse_distance: decoded={got.hex()}")


@cocotb.test()
async def test_18_spi_slave_target_mode(dut):
    """Reactive SPI Target / Slave Mode 0 responding to external CS_n & 2 MHz SCLK."""
    await base.reset_chip(dut)
    dut.uio_in.value = 0xFF  # CS_n (uio_in[0] = BIDIR0) idle HIGH
    await base.load_bitstream(dut, load_post_program("spi_slave.dsl"))

    miso_tx, mosi_rx = 0xC3, 0x5A
    await base.host_spi_xfer(dut, cmd=0x01, tx_byte=miso_tx)
    await ClockCycles(dut.clk, 10)

    # Assert external CS_n LOW on uio_in[0]
    dut.uio_in.value = 0xFE
    miso_cap = 0
    for bit_i in range(7, -1, -1):
        mosi_bit = (mosi_rx >> bit_i) & 1
        # SCLK=ui[4]=0, MOSI=ui[5]=mosi_bit
        dut.ui_in.value = (mosi_bit << 5)
        await ClockCycles(dut.clk, 15)
        # Rising SCLK edge: master samples MISO on uo[0]
        dut.ui_in.value = (1 << 4) | (mosi_bit << 5)
        miso_cap = (miso_cap << 1) | (int(dut.uo_out.value) & 1)
        await ClockCycles(dut.clk, 15)
    dut.ui_in.value = 0
    await ClockCycles(dut.clk, 10)
    dut.uio_in.value = 0xFF
    await ClockCycles(dut.clk, 15)

    _, got_mosi = await base.host_spi_xfer(dut, cmd=0x02, tx_byte=0x00)
    assert got_mosi == mosi_rx and miso_cap == miso_tx, (
        f"SPI Slave mismatch: got_mosi=0x{got_mosi:02x}, miso=0x{miso_cap:02x}"
    )
    dut._log.info(f"PASS test_18_spi_slave_target_mode: MOSI_rx=0x{got_mosi:02x}, MISO_tx=0x{miso_cap:02x}")


@cocotb.test()
async def test_19_dual_codec_rx_crc16_and_pp_bidir(dut):
    """Autonomous 3-engine RX + u_wc1 Live CRC-16 Checker (crc_zero) + ENG2 pp_bidir=1 push-pull."""
    rx_idle = 1 << 4
    await base.reset_chip(dut, ui_idle_high=rx_idle)
    await base.load_bitstream(dut, load_post_program("uart_rx_crc16_verify.dsl"), proto_ui_bits=rx_idle)

    def crc16_ibm_init0(data: bytes) -> int:
        crc = 0
        for b in data:
            for k in range(8):
                fb = (crc & 1) ^ ((b >> k) & 1)
                crc = (crc >> 1) ^ (0xA001 if fb else 0)
        return crc & 0xFFFF

    msg = b"JS"
    c16 = crc16_ibm_init0(msg)
    good_frame = msg + bytes([c16 & 0xFF, (c16 >> 8) & 0xFF])
    bad_frame  = msg + bytes([(c16 & 0xFF) ^ 0x01, (c16 >> 8) & 0xFF])

    # 1. Drive valid frame -> expect CRC_OK (uo[3]=1), CRC_ERR (uo[4]=0), ENG2 push-pull uio[4]=1 (oe=1, out=1)
    for b in good_frame:
        await base.drive_uart_byte(dut, b, ui_pin_mask=rx_idle)
    await ClockCycles(dut.clk, 7200)
    uo_g = int(dut.uo_out.value)
    assert ((uo_g >> 3) & 1) == 1 and ((uo_g >> 4) & 1) == 0, f"Good CRC failed: uo=0x{uo_g:02x}"
    assert ((int(dut.uio_oe.value) >> 4) & 1) == 1 and ((int(dut.uio_out.value) >> 4) & 1) == 1, "ENG2 pp_bidir failed"

    # 2. Drive corrupted frame -> expect CRC_OK (uo[3]=0), CRC_ERR (uo[4]=1), ENG2 push-pull uio[4]=0
    for b in bad_frame:
        await base.drive_uart_byte(dut, b, ui_pin_mask=rx_idle)
    await ClockCycles(dut.clk, 7200)
    uo_b = int(dut.uo_out.value)
    assert ((uo_b >> 3) & 1) == 0 and ((uo_b >> 4) & 1) == 1, f"Bad CRC not detected: uo=0x{uo_b:02x}"
    assert ((int(dut.uio_out.value) >> 4) & 1) == 0, "ENG2 pp_bidir should clear on bad CRC"
    dut._log.info("PASS test_19_dual_codec_rx_crc16_and_pp_bidir (u_wc1 + crc_zero + pp_bidir=1 verified!)")


@cocotb.test()
async def test_20_jtag_tap_master_shift_dr(dut):
    """IEEE 1149.1 JTAG TAP Master: full state traversal + 8-bit full-duplex TDI/TDO Shift-DR."""
    await base.reset_chip(dut)
    await base.load_bitstream(dut, load_post_program("jtag_master.dsl"))

    tap_trans = {
        "TLR": ("RTI", "TLR"), "RTI": ("RTI", "SEL_DR"),
        "SEL_DR": ("CAP_DR", "SEL_IR"), "CAP_DR": ("SHF_DR", "EX1_DR"),
        "SHF_DR": ("SHF_DR", "EX1_DR"), "EX1_DR": ("PAU_DR", "UPD_DR"),
        "PAU_DR": ("PAU_DR", "EX2_DR"), "EX2_DR": ("SHF_DR", "UPD_DR"),
        "UPD_DR": ("RTI", "SEL_DR"),
    }
    tdi_send, target_id = 0xA7, 0x5C
    tap = "RTI"
    dr_shift, dr_updated, tdo_out, prev_tck = 0, None, 0, 0
    visited = [tap]

    async def jtag_target():
        nonlocal tap, dr_shift, dr_updated, tdo_out, prev_tck
        for _ in range(950):
            uo = int(dut.uo_out.value)
            tdi, tck, tms = (uo & 1), ((uo >> 1) & 1), ((uo >> 2) & 1)
            if prev_tck == 0 and tck == 1:
                if tap == "CAP_DR":
                    dr_shift = target_id
                elif tap == "SHF_DR":
                    dr_shift = (dr_shift >> 1) | (tdi << 7)
                elif tap == "UPD_DR":
                    dr_updated = dr_shift
                tap = tap_trans[tap][tms]
                visited.append(tap)
            elif prev_tck == 1 and tck == 0:
                tdo_out = dr_shift & 1
                dut.ui_in.value = (int(dut.ui_in.value) & ~0x10) | (tdo_out << 4)
            prev_tck = tck
            await RisingEdge(dut.clk)

    t = cocotb.start_soon(jtag_target())
    await base.host_spi_xfer(dut, cmd=0x01, tx_byte=tdi_send)
    await ClockCycles(dut.clk, 720)
    t.cancel()

    _, got_tdo = await base.host_spi_xfer(dut, cmd=0x02, tx_byte=0x00)
    exp_path = ["RTI", "RTI", "SEL_DR", "CAP_DR"] + ["SHF_DR"] * 8 + ["EX1_DR", "UPD_DR", "RTI"]
    assert visited == exp_path, f"JTAG TAP path mismatch: {visited}"
    assert dr_updated == tdi_send, f"JTAG DR update mismatch: 0x{dr_updated:02x} vs 0x{tdi_send:02x}"
    assert got_tdo == target_id, f"JTAG TDO capture mismatch: 0x{got_tdo:02x} vs 0x{target_id:02x}"
    dut._log.info(f"PASS test_20_jtag_tap_master_shift_dr: DR_out=0x{dr_updated:02x}, TDO_in=0x{got_tdo:02x}")


@cocotb.test()
async def test_21_modbus_rtu_tx_hw_crc16(dut):
    """RS-485 Modbus RTU TX (500.000 kbaud 8N1) with automatic hardware CRC-16/MODBUS append."""
    await base.reset_chip(dut)
    await base.load_bitstream(dut, load_post_program("modbus_rtu_tx.dsl"))

    pdu = bytes([0x01, 0x03, 0x00, 0x10])
    samps = []

    async def sampler():
        for _ in range(9500):
            samps.append(int(dut.uo_out.value) & 1)
            await RisingEdge(dut.clk)

    t = cocotb.start_soon(sampler())
    for b in pdu:
        await base.host_spi_xfer(dut, cmd=0x01, tx_byte=b)
    await ClockCycles(dut.clk, 8200)
    t.cancel()

    pos = samps.index(0)
    got = []
    for _ in range(len(pdu) + 2):
        assert samps[pos + 60] == 0, "Modbus start bit error"
        v = sum((1 << k) for k in range(8) if samps[pos + (k + 1) * 120 + 60])
        assert samps[pos + 9 * 120 + 60] == 1, "Modbus stop bit error"
        got.append(v)
        pos += 10 * 120

    crc = 0xFFFF
    for b in pdu:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ (0xA001 if (crc & 1) else 0)
    exp = pdu + bytes([crc & 0xFF, (crc >> 8) & 0xFF])
    assert bytes(got) == exp, f"Modbus mismatch: {bytes(got).hex()} vs {exp.hex()}"
    dut._log.info(f"PASS test_21_modbus_rtu_tx_hw_crc16: frame={bytes(got).hex()} (CRC-16/MODBUS=0x{crc:04x})")


@cocotb.test()
async def test_22_i2s_digital_audio_tx(dut):
    """Philips I2S Stereo Digital Audio TX (1.500 MHz BCLK, exact 1-BCLK WS lead)."""
    await base.reset_chip(dut)
    await base.load_bitstream(dut, load_post_program("i2s_audio_tx.dsl"))

    samples = [0xA5, 0x3C, 0xF1, 0x28]
    prev_bclk, prev_ws, active_ws = 0, 1, None
    cur_bits, decoded = [], []

    async def i2s_rx():
        nonlocal prev_bclk, prev_ws, active_ws, cur_bits
        for _ in range(2600):
            uo = int(dut.uo_out.value)
            sd, bclk, ws = (uo & 1), ((uo >> 1) & 1), ((uo >> 2) & 1)
            if prev_bclk == 0 and bclk == 1:
                if active_ws is not None:
                    cur_bits.append(sd)
                if ws != prev_ws:
                    if active_ws is not None and len(cur_bits) == 8:
                        decoded.append((active_ws, sum(b << (7 - i) for i, b in enumerate(cur_bits))))
                    active_ws = ws
                    cur_bits = []
                prev_ws = ws
            prev_bclk = bclk
            await RisingEdge(dut.clk)

    t = cocotb.start_soon(i2s_rx())
    for b in samples:
        await base.host_spi_xfer(dut, cmd=0x01, tx_byte=b)
    await ClockCycles(dut.clk, 1900)
    t.cancel()

    assert decoded == [(0, 0xA5), (1, 0x3C), (0, 0xF1), (1, 0x28)], f"I2S stereo mismatch: {decoded}"
    dut._log.info(f"PASS test_22_i2s_digital_audio_tx: stereo={[(('L' if c == 0 else 'R'), hex(v)) for c, v in decoded]}")


@cocotb.test()
async def test_23_midi_31250_tx(dut):
    """MIDI 1.0 TX at exact 31,250.00 baud (1,920.000 cycles/bit @ 60 MHz, 0.0000% baud error)."""
    await base.reset_chip(dut)
    await base.load_bitstream(dut, load_post_program("midi_tx.dsl"))

    midi_msg = bytes([0x90, 0x3C, 0x7F])  # Note-On Ch1, Middle C, Max Velocity
    samps = []

    async def sampler():
        for _ in range(62000):
            samps.append(int(dut.uo_out.value) & 1)
            await RisingEdge(dut.clk)

    t = cocotb.start_soon(sampler())
    for b in midi_msg:
        await base.host_spi_xfer(dut, cmd=0x01, tx_byte=b)
    await ClockCycles(dut.clk, 60000)
    t.cancel()

    pos = samps.index(0)
    got = []
    for _ in range(3):
        assert samps[pos + 960] == 0
        v = sum((1 << k) for k in range(8) if samps[pos + (k + 1) * 1920 + 960])
        assert samps[pos + 9 * 1920 + 960] == 1
        got.append(v)
        pos += 10 * 1920
        while pos < len(samps) and samps[pos] == 1:
            pos += 1
    assert bytes(got) == midi_msg, f"MIDI mismatch: {bytes(got).hex()}"
    dut._log.info(f"PASS test_23_midi_31250_tx: Note-On={bytes(got).hex()} (0.0000% baud error)")


@cocotb.test()
async def test_24_wiegand26_dual_pulse_rfid(dut):
    """Wiegand RFID dual-rail active-low one-hot pulse TX (D0/D1 mutual exclusion verified)."""
    await base.reset_chip(dut)
    await base.load_bitstream(dut, load_post_program("wiegand26_tx.dsl"))

    card_id = bytes([0x2B, 0x94, 0xE1])
    bits = []
    prev = (1, 1)

    async def sampler():
        nonlocal prev
        for _ in range(7200):
            uo = int(dut.uo_out.value)
            d0, d1 = (uo & 1), ((uo >> 1) & 1)
            assert not (d0 == 0 and d1 == 0), "Wiegand illegal simultaneous D0+D1 low!"
            if prev == (1, 1) and (d0, d1) == (0, 1):
                bits.append(0)
            elif prev == (1, 1) and (d0, d1) == (1, 0):
                bits.append(1)
            prev = (d0, d1)
            await RisingEdge(dut.clk)

    t = cocotb.start_soon(sampler())
    for b in card_id:
        await base.host_spi_xfer(dut, cmd=0x01, tx_byte=b)
    await ClockCycles(dut.clk, 6500)
    t.cancel()

    assert len(bits) == 24, f"Expected 24 Wiegand pulses, got {len(bits)}"
    got = bytes(sum(bits[i * 8 + k] << (7 - k) for k in range(8)) for i in range(3))
    assert got == card_id, f"Wiegand mismatch: {got.hex()} vs {card_id.hex()}"
    dut._log.info(f"PASS test_24_wiegand26_dual_pulse_rfid: 24-bit card={got.hex()} (0 illegal states)")
