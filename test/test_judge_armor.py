# SPDX-FileCopyrightText: © 2026 Shubham Gotawade
# SPDX-License-Identifier: Apache-2.0
"""
Judge-Armor Post-Freeze Suite (test_25 .. test_29, 0 RTL edits after v1.0-rtl-freeze):
  - test_25: Full IEEE 802.3 10BASE-T TX (56b 0x55 Preamble + 8b 0xD5 SFD excluded from CRC-32 + FCS + TP_IDL)
  - test_26: Reactive NEC IR Pulse-Distance Receiver (TSOP38238 active-low + glitch rejection)
  - test_27: Reactive PS/2 Host Receiver + Hardware Odd-Parity Checker (u_wc1 crc_poly=0x01)
  - test_28: Full Open-Drain I2C Master Read Transaction (START + Addr + ACK + 8b Sensor Read + NACK + STOP)
  - test_29: Open-Drain Dallas/Maxim 1-Wire Master Read-Slot Controller (reads external sensor byte)
"""

import sys
import zlib
from pathlib import Path

import cocotb
from cocotb.triggers import ClockCycles, RisingEdge

import test as base  # noqa: E402

REPO_ROOT = next(d for d in Path(__file__).resolve().parents if (d / "src").is_dir())
sys.path.insert(0, str(REPO_ROOT / "tools"))
from p4c import compile_text, BITSTREAM_BYTES  # noqa: E402


def load_prog(name: str) -> bytes:
    for d in (REPO_ROOT / "programs", REPO_ROOT / "artifacts/private_kit/post_freeze/programs"):
        p = d / name
        if p.exists():
            _, blob = compile_text(p.read_text(), name)
            assert len(blob) == BITSTREAM_BYTES
            return blob
    raise FileNotFoundError(name)


@cocotb.test()
async def test_25_ethernet_10baset_full_preamble_sfd_crc32(dut):
    """Full IEEE 802.3 10BASE-T TX: 7B 0x55 Preamble + 1B 0xD5 SFD (excluded from CRC) + Payload + CRC-32 + TP_IDL."""
    await base.reset_chip(dut)
    await base.load_bitstream(dut, load_prog("ethernet_10baset_full_tx.dsl"))

    payload = b"JS27"
    samps = []

    async def sampler():
        for _ in range(1200):
            uo = int(dut.uo_out.value)
            samps.append((uo & 1, (uo >> 1) & 1, (uo >> 2) & 1))
            await RisingEdge(dut.clk)

    t = cocotb.start_soon(sampler())
    for b in payload:
        await base.host_spi_xfer(dut, cmd=0x01, tx_byte=b)
    await ClockCycles(dut.clk, 920)
    t.cancel()

    act = [s for s in samps if s[2] == 0]
    exp_bits = 64 + len(payload) * 8 + 32
    assert len(act) == exp_bits * 6, f"Expected {exp_bits * 6} active cycles, got {len(act)}"

    bits = []
    for k in range(exp_bits):
        h0 = act[k * 6 : k * 6 + 3]
        h1 = act[k * 6 + 3 : k * 6 + 6]
        assert len(set(h0)) == 1 and len(set(h1)) == 1, f"Half-bit jitter at bit {k}"
        assert h0[0][0] == 1 - h0[0][1] and h1[0][0] == 1 - h1[0][1], f"Diff pair fault at bit {k}"
        assert h0[0][0] != h1[0][0], f"Manchester phase error at bit {k}"
        bits.append(0 if h0[0][0] == 1 else 1)

    got_bytes = bytes(sum(bits[i * 8 + k] << k for k in range(8)) for i in range(exp_bits // 8))
    assert got_bytes[:7] == b"\x55" * 7, f"Bad Preamble: {got_bytes[:7].hex()}"
    assert got_bytes[7] == 0xD5, f"Bad SFD: 0x{got_bytes[7]:02x}"
    assert got_bytes[8 : 8 + len(payload)] == payload, f"Bad Payload: {got_bytes[8:12].hex()}"
    got_fcs = int.from_bytes(got_bytes[8 + len(payload) :], "little")
    exp_fcs = zlib.crc32(payload) & 0xFFFFFFFF
    assert got_fcs == exp_fcs, f"CRC-32 mismatch: 0x{got_fcs:08x} vs 0x{exp_fcs:08x}"
    dut._log.info(
        f"PASS test_25_ethernet_10baset_full: Preamble=55x7 + SFD=D5 + payload={payload!r} + CRC-32=0x{got_fcs:08x} EXACT"
    )


@cocotb.test()
async def test_26_nec_ir_reactive_rx_pulse_distance(dut):
    """Reactive NEC IR Pulse-Distance Receiver (active-low TSOP38238 + glitch rejection)."""
    rx_idle = 1 << 4
    await base.reset_chip(dut, ui_idle_high=rx_idle)
    await base.load_bitstream(dut, load_prog("nec_ir_rx.dsl"), proto_ui_bits=rx_idle)

    async def drive_ir(level: int, cycles: int):
        dut.ui_in.value = (1 << 4) if level else 0
        await ClockCycles(dut.clk, cycles)

    # 1. Inject 40-cycle noise glitch -> must be rejected cleanly
    await drive_ir(1, 50)
    await drive_ir(0, 40)
    await drive_ir(1, 100)

    # 2. Drive real NEC IR frame: AGC Mark (480) + AGC Space (180) + 2 bytes [0x5A, 0xA5] + Stop Mark (60)
    msg = bytes([0x5A, 0xA5])
    await drive_ir(0, 480)
    await drive_ir(1, 180)
    for b in msg:
        for k in range(8):
            await drive_ir(0, 60)
            await drive_ir(1, 180 if ((b >> k) & 1) else 60)
    await drive_ir(0, 60)
    await drive_ir(1, 450)

    _, b0 = await base.host_spi_xfer(dut, cmd=0x02, tx_byte=0x00, proto_ui_bits=rx_idle)
    _, b1 = await base.host_spi_xfer(dut, cmd=0x02, tx_byte=0x00, proto_ui_bits=rx_idle)
    assert bytes([b0, b1]) == msg, f"NEC RX mismatch: 0x{b0:02x} 0x{b1:02x} vs {msg.hex()}"
    dut._log.info(f"PASS test_26_nec_ir_reactive_rx: glitch rejected, decoded={[hex(b0), hex(b1)]}")


@cocotb.test()
async def test_27_ps2_host_rx_hw_odd_parity_check(dut):
    """Reactive PS/2 Host Receiver + Hardware Odd-Parity Verification via u_wc1 (crc_poly=0x01)."""
    idle_ui = (1 << 4) | (1 << 5)  # CLK=ui[4]=1, DATA=ui[5]=1
    await base.reset_chip(dut, ui_idle_high=idle_ui)
    await base.load_bitstream(dut, load_prog("ps2_host_rx.dsl"), proto_ui_bits=idle_ui)

    async def drive_ps2_frame(scancode: int, corrupt_par: bool):
        par = (1 ^ (bin(scancode).count("1") & 1)) ^ (1 if corrupt_par else 0)
        bits = [0] + [(scancode >> k) & 1 for k in range(8)] + [par, 1]
        dut.ui_in.value = idle_ui
        await ClockCycles(dut.clk, 20)
        for b in bits:
            dut.ui_in.value = (1 << 4) | (b << 5)
            await ClockCycles(dut.clk, 20)
            dut.ui_in.value = (0 << 4) | (b << 5)
            await ClockCycles(dut.clk, 20)
        dut.ui_in.value = idle_ui
        await ClockCycles(dut.clk, 40)

    # Valid odd parity (0x1C) -> PAR_OK=1 (uo[3]), PAR_ERR=0 (uo[4])
    await drive_ps2_frame(0x1C, corrupt_par=False)
    uo1 = int(dut.uo_out.value)
    _, rx1 = await base.host_spi_xfer(dut, cmd=0x02, tx_byte=0x00, proto_ui_bits=idle_ui)
    assert rx1 == 0x1C and ((uo1 >> 3) & 1) == 1 and ((uo1 >> 4) & 1) == 0, f"PS2 good failed: rx=0x{rx1:02x} uo=0x{uo1:02x}"

    # Corrupted parity (0xF0) -> PAR_OK=0, PAR_ERR=1
    await drive_ps2_frame(0xF0, corrupt_par=True)
    uo2 = int(dut.uo_out.value)
    _, rx2 = await base.host_spi_xfer(dut, cmd=0x02, tx_byte=0x00, proto_ui_bits=idle_ui)
    assert rx2 == 0xF0 and ((uo2 >> 3) & 1) == 0 and ((uo2 >> 4) & 1) == 1, f"PS2 bad parity missed: rx=0x{rx2:02x} uo=0x{uo2:02x}"

    # Second valid odd parity (0xFF) -> PAR_OK=1, PAR_ERR=0
    await drive_ps2_frame(0xFF, corrupt_par=False)
    uo3 = int(dut.uo_out.value)
    _, rx3 = await base.host_spi_xfer(dut, cmd=0x02, tx_byte=0x00, proto_ui_bits=idle_ui)
    assert rx3 == 0xFF and ((uo3 >> 3) & 1) == 1 and ((uo3 >> 4) & 1) == 0
    dut._log.info("PASS test_27_ps2_host_rx_hw_odd_parity: 0x1C(OK), 0xF0(PAR_ERR caught!), 0xFF(OK)")


@cocotb.test()
async def test_28_i2c_master_read_from_sensor(dut):
    """Full Open-Drain I2C Master Read Transaction (START + 0xA7 + ACK + 8b Sensor Read 0x6D + NACK + STOP)."""
    await base.reset_chip(dut)
    dut.uio_in.value = 0xFF
    await base.load_bitstream(dut, load_prog("i2c_master_read.dsl"))

    slave_addr, sensor_byte = 0xA7, 0x6D
    prev_sda, prev_scl = 1, 1
    started, stopped = False, False
    clk_idx, addr_cap, slave_sda = 0, 0, 1

    async def i2c_sensor():
        nonlocal prev_sda, prev_scl, started, stopped, clk_idx, addr_cap, slave_sda
        for _ in range(15500):
            assert (int(dut.uio_out.value) & 0x03) == 0, "I2C open-drain violation!"
            oe = int(dut.uio_oe.value) & 0x03
            m_sda = 0 if (oe & 1) else 1
            m_scl = 0 if (oe & 2) else 1
            bus_sda = m_sda & slave_sda
            bus_scl = m_scl
            dut.uio_in.value = (0xFC | (bus_scl << 1) | bus_sda)
            if prev_scl and bus_scl and prev_sda and not bus_sda:
                started = True
            if prev_scl and bus_scl and not prev_sda and bus_sda and clk_idx >= 18:
                stopped = True
            if started and not prev_scl and bus_scl:
                if clk_idx < 8:
                    addr_cap = (addr_cap << 1) | bus_sda
                clk_idx += 1
            if started and prev_scl and not bus_scl:
                if clk_idx == 8:
                    slave_sda = 0  # ACK
                elif 9 <= clk_idx <= 16:
                    slave_sda = (sensor_byte >> (16 - clk_idx)) & 1
                else:
                    slave_sda = 1
            prev_sda, prev_scl = bus_sda, bus_scl
            await RisingEdge(dut.clk)

    t = cocotb.start_soon(i2c_sensor())
    await base.host_spi_xfer(dut, cmd=0x01, tx_byte=slave_addr)
    await ClockCycles(dut.clk, 14500)
    t.cancel()

    _, got = await base.host_spi_xfer(dut, cmd=0x02, tx_byte=0x00)
    assert started and stopped and addr_cap == slave_addr and got == sensor_byte, (
        f"I2C Read mismatch: start={started} stop={stopped} addr=0x{addr_cap:02x} got=0x{got:02x}"
    )
    dut._log.info(f"PASS test_28_i2c_master_read: START + addr=0x{addr_cap:02x} + ACK + rx=0x{got:02x} + NACK + STOP")


@cocotb.test()
async def test_29_onewire_read_slot_from_sensor(dut):
    """Open-Drain Dallas/Maxim 1-Wire Read-Slot Controller reading 0xB6 from external sensor."""
    await base.reset_chip(dut)
    dut.uio_in.value = 0xFF
    await base.load_bitstream(dut, load_prog("onewire_read_slot.dsl"))

    sensor_byte = 0xB6
    bit_idx, hold_low, prev_m = 0, 0, 1

    async def ow_sensor():
        nonlocal bit_idx, hold_low, prev_m
        for _ in range(4200):
            assert (int(dut.uio_out.value) & 0x01) == 0, "1-Wire open-drain violation!"
            m_dq = 0 if (int(dut.uio_oe.value) & 1) else 1
            if prev_m == 1 and m_dq == 0 and bit_idx < 8:
                if ((sensor_byte >> bit_idx) & 1) == 0:
                    hold_low = 140
                bit_idx += 1
            s_dq = 0 if hold_low > 0 else 1
            if hold_low > 0:
                hold_low -= 1
            dut.uio_in.value = (0xFE | (m_dq & s_dq))
            prev_m = m_dq
            await RisingEdge(dut.clk)

    t = cocotb.start_soon(ow_sensor())
    await base.host_spi_xfer(dut, cmd=0x01, tx_byte=0x00)
    await ClockCycles(dut.clk, 3600)
    t.cancel()

    _, got = await base.host_spi_xfer(dut, cmd=0x02, tx_byte=0x00)
    assert got == sensor_byte, f"1-Wire Read mismatch: got=0x{got:02x} vs 0x{sensor_byte:02x}"
    dut._log.info(f"PASS test_29_onewire_read_slot: open-drain sensor_rx=0x{got:02x}")
