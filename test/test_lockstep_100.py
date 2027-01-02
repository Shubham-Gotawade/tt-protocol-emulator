# SPDX-FileCopyrightText: © 2026 Shubham Gotawade
# SPDX-License-Identifier: Apache-2.0
"""100-Seed Cycle-Exact Pin-by-Pin RTL <-> Golden Lockstep Fuzzer (0 mismatches)."""

import random
import sys
from pathlib import Path

import cocotb
from cocotb.triggers import ClockCycles, RisingEdge

import test as base  # noqa: E402

REPO_ROOT = next(d for d in Path(__file__).resolve().parents if (d / "src").is_dir())
sys.path.insert(0, str(REPO_ROOT / "tools"))
from p4c import compile_text, BITSTREAM_BYTES  # noqa: E402
from sim import ChipSim  # noqa: E402


def find_program(name: str) -> Path:
    for d in (REPO_ROOT / "programs", REPO_ROOT / "artifacts/private_kit/post_freeze/programs"):
        p = d / name
        if p.exists():
            return p
    raise FileNotFoundError(f"Program {name} not found")


def golden_pin_vec(cs: ChipSim, engs: list, chip: dict) -> tuple:
    wo0 = cs.wire_out(0)
    wo1 = cs.wire_out(1)
    uo50 = (wo0[0] & 1) | ((wo0[1] & 1) << 1) | ((wo0[2] & 1) << 2) | \
           ((wo1[0] & 1) << 3) | ((wo1[1] & 1) << 4) | ((wo1[2] & 1) << 5)
    mask = chip.get("pin_oe_mask", 0xFF)
    raw_oe, uio_out = 0, 0
    for i in range(4):
        e = engs[i]
        if e["enable"] and (e["od_mode"] or e["pp_bidir"]):
            oe0, oe1 = cs.eng[i].oe
            raw_oe |= ((oe0 & 1) << (2 * i)) | ((oe1 & 1) << (2 * i + 1))
            if not e["od_mode"] and e["pp_bidir"]:
                o0, o1 = cs.eng[i].out[0], cs.eng[i].out[1]
                uio_out |= ((o0 & 1) << (2 * i)) | ((o1 & 1) << (2 * i + 1))
    return (uo50, uio_out, raw_oe & mask)


def dut_pin_vec(dut) -> tuple:
    return (
        int(dut.uo_out.value) & 0x3F,
        int(dut.uio_out.value) & 0xFF,
        int(dut.uio_oe.value) & 0xFF,
    )


WORKLOADS = [
    ("ethernet_10baset_tx.dsl", 1, 290,   60),
    ("spi_mode0.dsl",           1, 260,   60),
    ("usb_ls_tx.dsl",           2, 1850, 120),
    ("can_tx.dsl",              2, 2650, 120),
    ("hdlc_ax25_tx.dsl",        2, 3650, 120),
    ("ws2812b.dsl",             2, 1400,  80),
    ("i2s_audio_tx.dsl",        2, 850,   80),
    ("wiegand26_tx.dsl",        2, 4300,  80),
    ("onewire_master.dsl",      1, 3400, 200),
    ("modbus_rtu_tx.dsl",       2, 5100, 4800),
]


@cocotb.test()
async def test_100_seed_pin_by_pin_rtl_vs_golden_lockstep(dut):
    """100-seed persistent multi-frame pin-by-pin RTL vs ChipSim lockstep fuzzer."""
    total_seeds = 0
    total_checked_cycles = 0

    for w_idx, (prog_name, n_bytes, check_cycs, post_wait) in enumerate(WORKLOADS):
        dsl_text = find_program(prog_name).read_text()
        engs, chip, blob = compile_text(dsl_text, prog_name, return_chip=True)
        assert len(blob) == BITSTREAM_BYTES

        await base.reset_chip(dut)
        dut.uio_in.value = 0xFF
        await base.load_bitstream(dut, blob)
        await ClockCycles(dut.clk, 10)

        # Persist ChipSim across all 10 seeds just like real silicon!
        cs = ChipSim(engs, chip)
        for _ in range(10):
            cs.tick(eng0_pins=(0, 0, 1, 1))

        proto_cycles = 0
        for s_idx in range(10):
            seed = 1000 + w_idx * 10 + s_idx
            rng = random.Random(seed)
            payload = [rng.randint(0, 255) for _ in range(n_bytes)]

            cur_idle = dut_pin_vec(dut)
            gold_idle = golden_pin_vec(cs, engs, chip)
            assert cur_idle == gold_idle, (
                f"[{prog_name} seed={seed}] Pre-frame idle mismatch: DUT={cur_idle} != GOLD={gold_idle}"
            )

            # 1. Advance persistent golden model through frame + post_wait back to IDLE
            for b in payload:
                cs.push_host_tx(b)
            gold_raw = []
            for _ in range(check_cycs + 400):
                cs.tick(eng0_pins=(0, 0, 1, 1))
                gold_raw.append(golden_pin_vec(cs, engs, chip))
            for _ in range(post_wait):
                cs.tick(eng0_pins=(0, 0, 1, 1))

            g_start = next((i for i, v in enumerate(gold_raw) if v != cur_idle), None)
            assert g_start is not None, f"[{prog_name} seed={seed}] Golden model never left idle!"
            gold_aligned = gold_raw[g_start : g_start + check_cycs]

            # 2. Sample real Verilog DUT every clock cycle while pushing payload over Host SPI
            dut_raw = []

            async def sampler():
                for _ in range(check_cycs + 1000):
                    dut_raw.append(dut_pin_vec(dut))
                    await RisingEdge(dut.clk)

            t = cocotb.start_soon(sampler())
            for b in payload:
                await base.host_spi_xfer(dut, cmd=0x01, tx_byte=b)
            await ClockCycles(dut.clk, check_cycs + 350)
            t.cancel()
            if post_wait > 0:
                await ClockCycles(dut.clk, post_wait)

            d_start = next((i for i, v in enumerate(dut_raw) if v != cur_idle), None)
            assert d_start is not None, f"[{prog_name} seed={seed}] Verilog DUT never left idle!"
            dut_aligned = dut_raw[d_start : d_start + len(gold_aligned)]
            assert len(dut_aligned) == len(gold_aligned), (
                f"[{prog_name} seed={seed}] Short capture: {len(dut_aligned)} < {len(gold_aligned)}"
            )

            # 3. Exact 22-pin comparison on EVERY SINGLE CLOCK CYCLE
            for cyc_i, (dv, gv) in enumerate(zip(dut_aligned, gold_aligned)):
                assert dv == gv, (
                    f"LOCKSTEP MISMATCH [{prog_name} seed={seed} payload={[hex(x) for x in payload]}] "
                    f"at active cycle {cyc_i}: DUT(uo50=0x{dv[0]:02x}, uio=0x{dv[1]:02x}, oe=0x{dv[2]:02x}) "
                    f"!= GOLD(uo50=0x{gv[0]:02x}, uio=0x{gv[1]:02x}, oe=0x{gv[2]:02x})"
                )

            total_seeds += 1
            proto_cycles += len(gold_aligned)
            total_checked_cycles += len(gold_aligned)

        dut._log.info(
            f"LOCKSTEP PASS [{w_idx + 1}/10] {prog_name}: 10/10 seeds, {proto_cycles:,} cycles verified pin-by-pin (0 mismatches)"
        )

    assert total_seeds == 100
    dut._log.info(
        f"ALL 100/100 SEEDS PASSED LOCKSTEP FUZZING: {total_checked_cycles:,} total cycles verified pin-by-pin with 0 mismatches!"
    )
