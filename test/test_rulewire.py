# SPDX-FileCopyrightText: © 2026 Shubham Gotawade
# SPDX-License-Identifier: Apache-2.0
"""
Rulewire Flagship Verification Suite (test_r1 .. test_r7 — RTL + Post-PnR GLS):
  - test_r1: 10.000 Mbps Full-Duplex 10BASE-T TX -> RX On-Chip Loopback (Manchester HW DPLL +
             1-cycle byte_eq SFD 0xD5 + IEEE CRC-32 + Live Rule Profiler pin_trace mode=2)
  - test_r2: USB 1.1 Low-Speed RX (1.5000 Mbps NRZI HW DPLL + 6x1 RX Destuffer + SYNC 0x80)
  - test_r3: CAN 2.0A 1.000 Mbps RX + 5-Same Destuffer + Live CRC-15 + 1-Cycle In-Bit HW ACK
  - test_r4: I2C Target with 1-Cycle 7-Bit Address Match (byte_eq) + Hardware SCL Clock Stretching
  - test_r5: SPI Flash Target (0x9F JEDEC ID Opcode Match via 1-Cycle byte_eq)
  - test_r6: Fractional NCO 921,600 Baud UART TX + Full 16-Byte Host FIFO Burst
  - test_r7: Autonomous In-Line Wire Firewall ("Breakpoint on a Wire" + auto_trig_flag0 Profiler)
"""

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
async def test_r1_ethernet_10baset_tx_rx_loopback_and_profiler(dut):
    """10.000 Mbps 10BASE-T TX -> RX on-chip loopback (Manchester DPLL + byte_eq SFD + Rule Profiler)."""
    await base.reset_chip(dut)
    await base.load_bitstream(dut, load_prog("ethernet_10baset_loopback.dsl"))

    payload = b"RULEW"
    # Wire ENG0 TX+ (uo[0]) -> ENG1 IN0 (ui[6]) and ENG0 TP_IDL (uo[2]) -> ENG1 IN1 (ui[7])
    stop_loop = False

    async def wire_loop():
        while not stop_loop:
            await FallingEdge(dut.clk)
            uo = int(dut.uo_out.value)
            tx_p = uo & 1
            tp_idl = (uo >> 2) & 1
            cur_ui = int(dut.ui_in.value) & 0x3F
            dut.ui_in.value = cur_ui | (tx_p << 6) | (tp_idl << 7)

    t = cocotb.start_soon(wire_loop())
    for b in payload:
        await base.host_spi_xfer(dut, cmd=0x01, tx_byte=b)
    await ClockCycles(dut.clk, 1200)
    stop_loop = True
    t.cancel()

    got = []
    for _ in range(len(payload) + 4):
        _, rx_b = await base.host_spi_xfer(dut, cmd=0x02, tx_byte=0x00)
        got.append(rx_b)
    got_bytes = bytes(got)
    exp_fcs = zlib.crc32(payload) & 0xFFFFFFFF
    got_fcs = int.from_bytes(got_bytes[len(payload):], "little")
    assert got_bytes[:len(payload)] == payload, f"10BASE-T RX payload mismatch: {got_bytes[:8]!r}"
    assert got_fcs == exp_fcs, f"10BASE-T RX FCS mismatch: 0x{got_fcs:08x} vs 0x{exp_fcs:08x}"

    # Verify Live Rule Profiler pin_trace (trace_src=2) captured non-zero {e1_state,e1_rule,e0_state,e0_rule}
    status, _ = await base.host_spi_xfer(dut, cmd=0x00, tx_byte=0x00)
    assert (status >> 6) & 1, f"pin_trace profiler should be done, status=0x{status:02x}"
    prof_words = []
    for _ in range(512):
        _, lo = await base.host_spi_xfer(dut, cmd=0x04, tx_byte=0x00)
        _, hi = await base.host_spi_xfer(dut, cmd=0x04, tx_byte=0x00)
        prof_words.append(lo | (hi << 8))
    unique_states = len(set(prof_words))
    assert unique_states >= 4, f"Expected live Rule Profiler activity, saw only {unique_states} unique words"
    dut._log.info(
        f"PASS test_r1_10baset_loopback: RX={payload!r} + FCS=0x{got_fcs:08x} + Rule Profiler ({unique_states} states)"
    )


@cocotb.test()
async def test_r2_usb_ls_rx_dpll_6x1_destuffer(dut):
    """USB 1.1 Low-Speed 1.5000 Mbps RX (NRZI HW DPLL + 6x1 RX Destuffer + byte_eq SYNC 0x80)."""
    idle_ui = 1 << 4  # DM=ui[4]=1 (Idle J), DP=ui[5]=0
    await base.reset_chip(dut, ui_idle_high=idle_ui)
    await base.load_bitstream(dut, load_prog("usb_ls_rx.dsl"), proto_ui_bits=idle_ui)

    usb_pkt = bytes([0xC3, 0xFF, 0x7F, 0xA5])
    nrzi = 1

    async def drive_bit(b):
        nonlocal nrzi
        if b == 0:
            nrzi ^= 1
        dut.ui_in.value = (nrzi << 4) | ((1 - nrzi) << 5)
        await ClockCycles(dut.clk, 40)

    await ClockCycles(dut.clk, 80)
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
    dut.ui_in.value = 0  # SE0
    await ClockCycles(dut.clk, 80)
    dut.ui_in.value = idle_ui
    await ClockCycles(dut.clk, 80)

    got = []
    for _ in range(len(usb_pkt)):
        _, rx_b = await base.host_spi_xfer(dut, cmd=0x02, tx_byte=0x00, proto_ui_bits=idle_ui)
        got.append(rx_b)
    assert bytes(got) == usb_pkt, f"USB LS RX mismatch: {bytes(got).hex()} vs {usb_pkt.hex()}"
    dut._log.info(f"PASS test_r2_usb_ls_rx: 1.500 Mbps NRZI DPLL + 6x1 destuffed={bytes(got).hex()}")


@cocotb.test()
async def test_r3_can_rx_destuff_crc15_inbit_hw_ack(dut):
    """CAN 2.0A 1.000 Mbps RX + 5-Same Destuffer + Live CRC-15 + 1-Cycle In-Bit HW ACK."""
    await base.reset_chip(dut)
    dut.uio_in.value = 0xFF
    await base.load_bitstream(dut, load_prog("can_rx_inbit_ack.dsl"))

    def can_crc15(bits):
        crc = 0
        for b in bits:
            fb = ((crc >> 14) & 1) ^ b
            crc = ((crc << 1) ^ (0x4599 if fb else 0)) & 0x7FFF
        return crc

    async def drive_can(b0, b1, corrupt_crc=False):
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
        wbits.extend([1, 1, 1, 1, 1, 1])

        ack_cycles = 0
        dut.uio_in.value = 0xFF
        await ClockCycles(dut.clk, 100)
        for wb in wbits:
            for _ in range(60):
                assert (int(dut.uio_out.value) & 0x01) == 0, "CAN open-drain violation!"
                oe0 = int(dut.uio_oe.value) & 1
                if oe0:
                    ack_cycles += 1
                bus = wb & (0 if oe0 else 1)
                dut.uio_in.value = 0xFE | bus
                await RisingEdge(dut.clk)
        dut.uio_in.value = 0xFF
        await ClockCycles(dut.clk, 60)
        uo = int(dut.uo_out.value)
        return ack_cycles, (uo >> 3) & 1, (uo >> 4) & 1

    ack_g, ok_g, err_g = await drive_can(0xF8, 0x03, corrupt_crc=False)
    assert ack_g >= 35 and ok_g == 1 and err_g == 0, f"CAN good frame failed: ack={ack_g}, ok={ok_g}, err={err_g}"

    ack_b, ok_b, err_b = await drive_can(0xF8, 0x03, corrupt_crc=True)
    assert ack_b == 0 and ok_b == 0 and err_b == 1, f"CAN corrupt frame wrongly ACKed: ack={ack_b}, ok={ok_b}, err={err_b}"
    dut._log.info(f"PASS test_r3_can_rx_inbit_ack: valid->HW_ACK({ack_g} cyc), corrupt->NO_ACK!")


@cocotb.test()
async def test_r4_i2c_target_addr_match_clock_stretch(dut):
    """I2C Target with 1-Cycle 7-Bit Address Match (byte_eq) + Hardware SCL Clock Stretching."""
    await base.reset_chip(dut)
    dut.uio_in.value = 0xFF
    await base.load_bitstream(dut, load_prog("i2c_target_stretch.dsl"))

    async def send_i2c_addr(addr_byte):
        sda_m, scl_m = 1, 1

        async def run_cyc(n):
            st, ack = 0, False
            for _ in range(n):
                assert (int(dut.uio_out.value) & 0x03) == 0, "I2C open-drain violation!"
                oe = int(dut.uio_oe.value) & 0x03
                bs = sda_m & (0 if (oe & 1) else 1)
                bc = scl_m & (0 if (oe & 2) else 1)
                if scl_m == 1 and bc == 0:
                    st += 1
                if oe & 1:
                    ack = True
                dut.uio_in.value = 0xFC | (bc << 1) | bs
                await RisingEdge(dut.clk)
            return st, ack

        await run_cyc(50)
        sda_m = 0; await run_cyc(60)
        scl_m = 0; await run_cyc(60)
        for k in range(8):
            sda_m = (addr_byte >> (7 - k)) & 1; await run_cyc(40)
            scl_m = 1; await run_cyc(80)
            scl_m = 0; await run_cyc(40)
        sda_m = 1; await run_cyc(40)
        scl_m = 1; st, ack = await run_cyc(450)
        scl_m = 0; await run_cyc(80)
        sda_m = 0; await run_cyc(40)
        scl_m = 1; await run_cyc(40)
        sda_m = 1; await run_cyc(40)
        return st, ack

    st_hit, ack_hit = await send_i2c_addr(0xA4)
    _, rx_a4 = await base.host_spi_xfer(dut, cmd=0x02, tx_byte=0x00)
    assert st_hit >= 180 and ack_hit and rx_a4 == 0xA4, f"I2C 0xA4 failed: st={st_hit}, ack={ack_hit}, rx=0x{rx_a4:02x}"

    st_miss, ack_miss = await send_i2c_addr(0x42)
    assert st_miss == 0 and not ack_miss, f"I2C non-matching 0x42 wrongly ACKed: st={st_miss}, ack={ack_miss}"
    dut._log.info(f"PASS test_r4_i2c_target_stretch: 0xA4 ACK + SCL stretch ({st_hit} cyc), 0x42 NACK")


@cocotb.test()
async def test_r5_spi_flash_target_jedec_id(dut):
    """SPI Flash Target responding to 0x9F (Read JEDEC ID) matched in 1 cycle via byte_eq."""
    await base.reset_chip(dut)
    dut.uio_in.value = 0xFF
    await base.load_bitstream(dut, load_prog("spi_flash_target.dsl"))

    jedec = [0xEF, 0x40, 0x18]
    for b in jedec:
        await base.host_spi_xfer(dut, cmd=0x01, tx_byte=b)

    async def spi_cmd(opcode, n_read):
        dut.uio_in.value = 0xFF  # CS_n=1
        dut.ui_in.value = 0
        await ClockCycles(dut.clk, 20)
        dut.uio_in.value = 0xFE  # CS_n=0
        await ClockCycles(dut.clk, 15)

        async def xfer(mb):
            miso = 0
            for k in range(8):
                b = (mb >> (7 - k)) & 1
                dut.ui_in.value = (b << 5)
                await ClockCycles(dut.clk, 15)
                dut.ui_in.value = (1 << 4) | (b << 5)
                await ClockCycles(dut.clk, 15)
                miso = (miso << 1) | (int(dut.uo_out.value) & 1)
            return miso

        await xfer(opcode)
        out = [await xfer(0x00) for _ in range(n_read)]
        dut.ui_in.value = 0
        dut.uio_in.value = 0xFF
        await ClockCycles(dut.clk, 20)
        return out

    got_03 = await spi_cmd(0x03, 3)
    assert got_03 == [0, 0, 0], f"Non-0x9F opcode returned {got_03}"
    got_9f = await spi_cmd(0x9F, 3)
    assert got_9f == jedec, f"0x9F JEDEC ID mismatch: {[hex(x) for x in got_9f]}"
    dut._log.info(f"PASS test_r5_spi_flash_target: 0x03->silent, 0x9F->JEDEC {[hex(x) for x in got_9f]}")


@cocotb.test()
async def test_r6_fractional_nco_921600_and_16b_fifo(dut):
    """Fractional NCO 921,600 baud UART TX + full 16-byte autonomous HOST_TX FIFO burst."""
    await base.reset_chip(dut)
    await base.load_bitstream(dut, load_prog("uart_nco_921600_tx.dsl"))

    msg16 = b"RULEWIRE_60MHZ!!"
    wave = []
    stop_cap = False

    async def sampler():
        while not stop_cap:
            wave.append(int(dut.uo_out.value) & 1)
            await RisingEdge(dut.clk)

    t = cocotb.start_soon(sampler())
    for b in msg16:
        await base.host_spi_xfer(dut, cmd=0x01, tx_byte=b)
    await ClockCycles(dut.clk, 12000)
    stop_cap = True
    t.cancel()

    dec, pos, bf = [], 0, 60_000_000.0 / 921_600.0
    while pos < len(wave) - 700:
        if wave[pos] == 0:
            v = sum(wave[int(round(pos + (k + 1.5) * bf))] << k for k in range(8))
            assert wave[int(round(pos + 9.5 * bf))] == 1, "Stop bit framing error"
            dec.append(v)
            pos = int(round(pos + 9.8 * bf))
        else:
            pos += 1
    assert bytes(dec) == msg16, f"NCO 921.6k UART mismatch: {bytes(dec)!r}"
    dut._log.info(f"PASS test_r6_fractional_nco_921600: 16B burst {bytes(dec)!r} @ 921,600 baud exact")


@cocotb.test()
async def test_r7_wire_firewall_breakpoint_on_a_wire(dut):
    """Autonomous In-Line Wire Firewall dropping forbidden 0xDE + auto_trig_flag0 Rule Profiler breakpoint."""
    idle_ui = 1 << 4
    await base.reset_chip(dut, ui_idle_high=idle_ui)
    await base.load_bitstream(dut, load_prog("wire_firewall.dsl"), proto_ui_bits=idle_ui)

    tx_out = []
    alert_seen = False
    stop_cap = False

    async def monitor():
        nonlocal alert_seen
        while not stop_cap:
            uo = int(dut.uo_out.value)
            tx_out.append((uo >> 3) & 1)
            if uo & 1:
                alert_seen = True
            await RisingEdge(dut.clk)

    t = cocotb.start_soon(monitor())
    await ClockCycles(dut.clk, 200)
    for bv in (0x4F, 0xDE, 0x4B):  # 'O', forbidden 0xDE, 'K'
        dut.ui_in.value = 0
        await ClockCycles(dut.clk, 521)
        for k in range(8):
            dut.ui_in.value = ((bv >> k) & 1) << 4
            await ClockCycles(dut.clk, 521)
        dut.ui_in.value = idle_ui
        await ClockCycles(dut.clk, 1000)
    await ClockCycles(dut.clk, 7000)
    stop_cap = True
    t.cancel()

    fw, p = [], 0
    while p < len(tx_out) - 5500:
        if tx_out[p] == 0:
            fw.append(sum(tx_out[p + int((k + 1.5) * 521)] << k for k in range(8)))
            p += int(9.8 * 521)
        else:
            p += 1
    assert alert_seen and bytes(fw) == b"OK", f"Firewall failed: alert={alert_seen}, out={bytes(fw)!r}"

    status, _ = await base.host_spi_xfer(dut, cmd=0x00, tx_byte=0x00, proto_ui_bits=idle_ui)
    assert (status >> 6) & 1, f"auto_trig_flag0 wire breakpoint failed to trigger pin_trace: status=0x{status:02x}"
    dut._log.info(f"PASS test_r7_wire_firewall: [4F, DE, 4B] -> dropped 0xDE (ALERT+breakpoint!), forwarded {bytes(fw)!r}")
