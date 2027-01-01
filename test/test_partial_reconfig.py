# SPDX-FileCopyrightText: © 2026 Shubham Gotawade
# SPDX-License-Identifier: Apache-2.0
"""
Rulewire Hitless Per-Engine Partial Reconfiguration Suite (RTL + Post-PnR GLS):
- test_pr1: Zero-Downtime Wire Firewall Hot-Patch (126 B ENG0 slice swapped live
            while ENG1 simultaneously transmits UART on uo[3] with 0 bit errors
            and 0 glitches on uo[0] ALERT).
- test_pr2: Unbounded 3-Stage Ping-Pong Protocol Paging across ENG0 <-> ENG1
            preserving live TOK0/TOK1/HOST_RX FIFOs and pin state across stages.
- test_pr3: Slice Isolation, SPI cmd 0x09 Readback, Illegal Target 7 Clamp,
            134 B ENG0+WC0 Codec Hot-Swap, and Legacy 524 B Fallback.
"""

import sys
from pathlib import Path

import cocotb
from cocotb.triggers import ClockCycles, RisingEdge

import test as base  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "tools"))
from p4c import BITSTREAM_BYTES, compile_text  # noqa: E402

SLICE_OFFSETS = {
    1: ((0, 126),),                   # ENG0 (126 B)
    2: ((126, 252),),                 # ENG1 (126 B)
    3: ((252, 378),),                 # ENG2 (126 B)
    4: ((378, 504),),                 # ENG3 (126 B)
    5: ((0, 126), (504, 512)),        # ENG0 + WC0 (134 B)
    6: ((126, 252), (512, 520)),      # ENG1 + WC1 (134 B)
}


def extract_slice(blob: bytes, target: int) -> bytes:
    assert len(blob) == BITSTREAM_BYTES
    return b"".join(blob[lo:hi] for lo, hi in SLICE_OFFSETS[target])


def _set_host_nibble(dut, nibble: int) -> None:
    cur = int(dut.ui_in.value) & 0xF0
    dut.ui_in.value = cur | (nibble & 0x0F)


def _set_proto_bit(dut, bit_idx: int, val: int) -> None:
    cur = int(dut.ui_in.value)
    if val:
        cur |= (1 << bit_idx)
    else:
        cur &= ~(1 << bit_idx)
    dut.ui_in.value = cur


async def host_spi_xfer_live(dut, cmd: int, tx_byte: int = 0x00) -> tuple[int, int]:
    """2-byte SPI Mode 0 xfer that preserves live ui_in[7:4] protocol inputs."""
    _set_host_nibble(dut, 0x08)  # data_en=1, sclk=0, cfg_en=0
    await ClockCycles(dut.clk, 4)

    tx16 = ((cmd & 0xFF) << 8) | (tx_byte & 0xFF)
    rx16 = 0
    for i in range(15, -1, -1):
        mosi = (tx16 >> i) & 1
        _set_host_nibble(dut, 0x08 | (mosi << 2))
        await ClockCycles(dut.clk, 2)
        miso = (int(dut.uo_out.value) >> 6) & 1
        rx16 = (rx16 << 1) | miso
        _set_host_nibble(dut, 0x08 | (mosi << 2) | 0x02)  # sclk=1
        await ClockCycles(dut.clk, 3)
        _set_host_nibble(dut, 0x08 | (mosi << 2))         # sclk=0
        await ClockCycles(dut.clk, 2)

    _set_host_nibble(dut, 0x00)
    await ClockCycles(dut.clk, 4)
    return (rx16 >> 8) & 0xFF, rx16 & 0xFF


async def load_partial_slice(dut, target: int, slice_bytes: bytes) -> int:
    """Select partial target via cmd 0x09 and shift slice_bytes LSB-first without disturbing ui_in[7:4]."""
    _, prev = await host_spi_xfer_live(dut, cmd=0x09, tx_byte=target)
    _set_host_nibble(dut, 0x01)  # cfg_en=1, sclk=0
    await ClockCycles(dut.clk, 4)

    for b in slice_bytes:
        for bit_idx in range(8):
            mosi = (b >> bit_idx) & 1
            _set_host_nibble(dut, 0x01 | (mosi << 2))         # sclk=0
            await ClockCycles(dut.clk, 2)
            _set_host_nibble(dut, 0x01 | (mosi << 2) | 0x02)  # sclk=1
            await ClockCycles(dut.clk, 2)

    _set_host_nibble(dut, 0x01)
    await ClockCycles(dut.clk, 2)
    _set_host_nibble(dut, 0x00)  # cfg_en=0
    await ClockCycles(dut.clk, 4)
    return prev


async def send_uart_byte(dut, bit_idx: int, byte_val: int, bit_cycles: int = 521) -> None:
    """Drive 8N1 UART frame onto ui_in[bit_idx] while preserving host SPI nibble."""
    _set_proto_bit(dut, bit_idx, 0)  # start
    await ClockCycles(dut.clk, bit_cycles)
    for i in range(8):
        _set_proto_bit(dut, bit_idx, (byte_val >> i) & 1)
        await ClockCycles(dut.clk, bit_cycles)
    _set_proto_bit(dut, bit_idx, 1)  # stop
    await ClockCycles(dut.clk, bit_cycles + 20)


async def capture_uart_bytes(dut, uo_bit: int, count: int, bit_cycles: int = 521, timeout_cycles: int = 60000) -> bytes:
    """Decode count 8N1 UART bytes from uo_out[uo_bit] concurrently."""
    got = bytearray()
    elapsed = 0
    while len(got) < count and elapsed < timeout_cycles:
        await RisingEdge(dut.clk)
        elapsed += 1
        if ((int(dut.uo_out.value) >> uo_bit) & 1) == 0:
            # Start bit detected; sample middle of bit 0
            await ClockCycles(dut.clk, bit_cycles + bit_cycles // 2)
            elapsed += bit_cycles + bit_cycles // 2
            val = 0
            for i in range(8):
                b = (int(dut.uo_out.value) >> uo_bit) & 1
                val |= (b << i)
                await ClockCycles(dut.clk, bit_cycles)
                elapsed += bit_cycles
            stop_b = (int(dut.uo_out.value) >> uo_bit) & 1
            assert stop_b == 1, f"UART framing error on uo[{uo_bit}]: stop bit was 0 (byte=0x{val:02x})"
            got.append(val)
    return bytes(got)


@cocotb.test()
async def test_pr1_zero_downtime_firewall_hot_patch(dut):
    """Hot-patch ENG0 firewall blocklist (0xDE -> 0xAD) while ENG1 transmits live UART with 0 glitches."""
    fw_base_dsl = (REPO_ROOT / "programs" / "wire_firewall.dsl").read_text()
    fw_patched_dsl = fw_base_dsl.replace("config match_val = 0xDE", "config match_val = 0xAD")
    assert fw_patched_dsl != fw_base_dsl

    _, blob_base = compile_text(fw_base_dsl, "wire_firewall.dsl")
    _, blob_patch = compile_text(fw_patched_dsl, "wire_firewall_patch.dsl")
    eng0_patch_slice = extract_slice(blob_patch, 1)
    assert len(eng0_patch_slice) == 126

    idle_ui = 1 << 4  # ENG0 UART RX idle high on ui[4]
    await base.reset_chip(dut, ui_idle_high=idle_ui)
    await base.load_bitstream(dut, blob_base, proto_ui_bits=idle_ui)
    await ClockCycles(dut.clk, 20)

    # Start concurrent UART decoder on ENG1 TX (uo[3]) expecting 4 forwarded bytes:
    # Phase A: 'O'(0x4F) forwarded, 0xDE dropped (ALERT=1), 'U'(0x55) forwarded WHILE ENG0 hot-swaps!
    # Phase C: 0xDE now forwarded, 0xAD dropped, '!'(0x21) forwarded!
    rx_task = cocotb.start_soon(capture_uart_bytes(dut, uo_bit=3, count=4, bit_cycles=521, timeout_cycles=90000))

    # Phase A: pre-patch traffic
    await send_uart_byte(dut, 4, 0x4F)  # 'O' -> forwarded
    await send_uart_byte(dut, 4, 0xDE)  # forbidden -> dropped + uo[0] ALERT latches 1
    await ClockCycles(dut.clk, 40)
    assert (int(dut.uo_out.value) & 1) == 1, "Expected ENG0 ALERT uo[0]==1 after 0xDE"

    # Send 0x55 ('U'): ENG0 pushes it into TOK0 and ENG1 immediately begins transmitting it on uo[3]
    await send_uart_byte(dut, 4, 0x55)

    # Phase B: LIVE HITLESS HOT-PATCH of ENG0 (126 B) while ENG1 is mid-frame transmitting 0x55!
    # Monitor uo[0] (ALERT) and uio_oe[1:0] every cycle to prove zero glitches and strict Hi-Z.
    glitch_seen = False
    oe_leak_seen = False
    expected_alert = int(dut.uo_out.value) & 1
    monitoring = True

    async def watch_isolation():
        nonlocal glitch_seen, oe_leak_seen
        while monitoring:
            await RisingEdge(dut.clk)
            if int(dut.ui_in.value) & 1:  # cfg_en high during partial load
                if (int(dut.uo_out.value) & 1) != expected_alert:
                    glitch_seen = True
                if (int(dut.uio_oe.value) & 0x03) != 0:
                    oe_leak_seen = True

    mon_task = cocotb.start_soon(watch_isolation())
    prev_target = await load_partial_slice(dut, target=1, slice_bytes=eng0_patch_slice)
    monitoring = False
    mon_task.cancel()

    assert prev_target == 0, f"Expected initial cfg_target=0, got {prev_target}"
    assert not glitch_seen, "Glitch detected on ENG0 uo[0] during live partial reconfig!"
    assert not oe_leak_seen, "ENG0 uio_oe[1:0] was non-zero during live partial reconfig!"

    # Phase C: post-patch traffic (0xDE is now ALLOWED, 0xAD is now BLOCKED!)
    await send_uart_byte(dut, 4, 0xDE)  # now allowed -> forwarded
    await send_uart_byte(dut, 4, 0xAD)  # now forbidden -> dropped
    await send_uart_byte(dut, 4, 0x21)  # '!' -> forwarded

    forwarded = await rx_task
    expected = bytes([0x4F, 0x55, 0xDE, 0x21])
    assert forwarded == expected, f"Zero-downtime hot-patch mismatch: got {forwarded.hex()} vs {expected.hex()}"
    dut._log.info(
        f"PASS test_pr1_firewall_hot_patch: forwarded={forwarded.hex()} (0x55 intact during 126B live swap, 0 glitches)"
    )


@cocotb.test()
async def test_pr2_unbounded_multistage_pingpong_paging(dut):
    """3-stage ping-pong protocol paged live across ENG0 <-> ENG1 with zero FIFO flush."""
    # Stage 1 (ENG0): pop host_tx -> verify 0xA1 -> push tok0, raise uo[0]=1
    stage1_dsl = """
engine 0:
  config dir = lsb
  config rx_dst_fifo = tok0
  config match_val = 0xA1
  config match_mask = 0xFF
  config init_out = 0

  state IDLE:
    on tx_valid -> shift=load_tx, goto CHK
  state CHK:
    on byte_eq  -> shift=push_rx, out0=1, goto DONE
    on !byte_eq -> goto IDLE
  state DONE:
    on !tx_valid -> goto DONE
"""
    # Stage 2 (ENG1): pop tok0 -> verify 0xA1 -> push tok1, raise uo[3]=1
    stage2_dsl = """
engine 1:
  config dir = lsb
  config tx_src_fifo = tok0
  config rx_dst_fifo = tok1
  config match_val = 0xA1
  config match_mask = 0xFF
  config init_out = 0

  state IDLE:
    on tx_valid -> shift=load_tx, goto CHK
  state CHK:
    on byte_eq  -> shift=push_rx, out0=1, goto DONE
    on !byte_eq -> goto IDLE
  state DONE:
    on !tx_valid -> goto DONE
"""
    # Stage 3 (ENG0 hot-swapped in while ENG1 holds state & tok1 holds 0xA1!):
    # pop tok1 -> verify 0xA1 -> push host_rx, set uo[0]=0, uo[1]=1
    stage3_dsl = """
engine 0:
  config dir = lsb
  config tx_src_fifo = tok1
  config match_val = 0xA1
  config match_mask = 0xFF
  config init_out = 0

  state IDLE:
    on tx_valid -> shift=load_tx, goto CHK
  state CHK:
    on byte_eq  -> shift=push_rx, out1=1, goto DONE
    on !byte_eq -> goto IDLE
  state DONE:
    on !tx_valid -> goto DONE
"""
    _, b1 = compile_text(stage1_dsl, "stage1.dsl")
    _, b2 = compile_text(stage2_dsl, "stage2.dsl")
    _, b3 = compile_text(stage3_dsl, "stage3.dsl")

    await base.reset_chip(dut)
    await base.load_bitstream(dut, b1)  # Full load: ENG0 = Stage 1, ENG1 = empty

    # Push 0xA1 into host_tx; Stage 1 validates and queues it into tok0
    await host_spi_xfer_live(dut, cmd=0x01, tx_byte=0xA1)
    await ClockCycles(dut.clk, 20)
    assert (int(dut.uo_out.value) & 1) == 1, "Stage 1 did not complete on ENG0"
    status, _ = await host_spi_xfer_live(dut, cmd=0x00, tx_byte=0x00)
    assert (status >> 3) & 1, f"Expected tok0_valid=1 before paging Stage 2, status=0x{status:02x}"

    # Hot-load Stage 2 into ENG1 (126 B) while tok0 retains 0xA1 and ENG0 stays live!
    await load_partial_slice(dut, target=2, slice_bytes=extract_slice(b2, 2))
    await ClockCycles(dut.clk, 20)
    assert ((int(dut.uo_out.value) >> 3) & 1) == 1, "Stage 2 did not complete on ENG1"
    assert (int(dut.uo_out.value) & 1) == 1, "ENG0 lost live state during ENG1 partial load!"
    status, _ = await host_spi_xfer_live(dut, cmd=0x00, tx_byte=0x00)
    assert (status >> 2) & 1, f"Expected tok1_valid=1 before paging Stage 3, status=0x{status:02x}"

    # Hot-swap Stage 3 into ENG0 (126 B) while tok1 retains 0xA1 and ENG1 holds uo[3]=1!
    await load_partial_slice(dut, target=1, slice_bytes=extract_slice(b3, 1))
    await ClockCycles(dut.clk, 20)
    assert ((int(dut.uo_out.value) >> 3) & 1) == 1, "ENG1 lost live state during ENG0 partial load!"
    assert ((int(dut.uo_out.value) >> 1) & 1) == 1, "Stage 3 did not complete on ENG0"

    # Pop final output from HOST_RX
    _, rx_val = await host_spi_xfer_live(dut, cmd=0x02, tx_byte=0x00)
    assert rx_val == 0xA1, f"3-stage ping-pong result mismatch: got 0x{rx_val:02x}, expected 0xA1"
    dut._log.info("PASS test_pr2_pingpong_paging: 3 live stages executed ENG0->ENG1->ENG0, token=0xA1 intact")


@cocotb.test()
async def test_pr3_slice_isolation_codec_and_legacy_fallback(dut):
    """Verify cmd 0x09 readback, illegal target 7 clamp, 134 B ENG0+WC0 swap, and legacy target 0."""
    fw_base_dsl = (REPO_ROOT / "programs" / "wire_firewall.dsl").read_text()
    fw_alt_dsl = fw_base_dsl.replace("config match_val = 0xDE", "config match_val = 0x77")
    _, blob_base = compile_text(fw_base_dsl, "fw_base.dsl")
    _, blob_alt = compile_text(fw_alt_dsl, "fw_alt.dsl")

    idle_ui = 1 << 4
    await base.reset_chip(dut, ui_idle_high=idle_ui)
    await base.load_bitstream(dut, blob_base, proto_ui_bits=idle_ui)

    # Verify cmd 0x09 readback chain and illegal target 7 -> 0 safety clamp
    _, p0 = await host_spi_xfer_live(dut, cmd=0x09, tx_byte=2)
    _, p1 = await host_spi_xfer_live(dut, cmd=0x09, tx_byte=5)
    _, p2 = await host_spi_xfer_live(dut, cmd=0x09, tx_byte=7)
    _, p3 = await host_spi_xfer_live(dut, cmd=0x09, tx_byte=0)
    assert (p0, p1, p2, p3) == (0, 2, 5, 0), f"Unexpected cmd 0x09 readback sequence: {(p0, p1, p2, p3)}"

    # Exercise target=5 (134 B ENG0 + WC0 slice) while ENG1 transmits 0x3C live!
    rx_task = cocotb.start_soon(capture_uart_bytes(dut, uo_bit=3, count=2, bit_cycles=521, timeout_cycles=60000))
    await send_uart_byte(dut, 4, 0x3C)
    slice_e0_wc0 = extract_slice(blob_alt, 5)
    assert len(slice_e0_wc0) == 134
    await load_partial_slice(dut, target=5, slice_bytes=slice_e0_wc0)

    # Post-swap: 0x77 is blocked, 0xDE now passes through!
    await send_uart_byte(dut, 4, 0x77)
    await send_uart_byte(dut, 4, 0xDE)
    got = await rx_task
    assert got == bytes([0x3C, 0xDE]), f"134 B ENG0+WC0 hot-swap mismatch: {got.hex()}"

    # Return to target=0 and confirm full 524 B legacy load works cleanly
    _, prev_before_full = await host_spi_xfer_live(dut, cmd=0x09, tx_byte=0)
    assert prev_before_full == 5
    await base.load_bitstream(dut, blob_base, proto_ui_bits=idle_ui)
    dut._log.info("PASS test_pr3_slice_isolation_and_fallback: cmd 0x09, clamp 7->0, 134B swap, legacy 524B OK")
