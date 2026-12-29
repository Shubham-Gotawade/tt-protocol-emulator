#!/usr/bin/env python3
"""
mutate.py — Planted-Bug Anti-Vacuity Mutation Test Suite.
Injects 10 realistic RTL faults into isolated temporary copies of src/ (never touching
working tree files) and proves our cocotb verification suite catches 10/10 bugs.
"""

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SRC_DIR = REPO / "src"
TEST_DIR = REPO / "test"

MUTANTS = [
    (
        "M01_fifo_stuck_rd_ptr",
        "sync_fifo.v",
        "rd_ptr <= rd_ptr + 2'd1;",
        "rd_ptr <= rd_ptr;",
        "test_2_uart_tx",
    ),
    (
        "M02_fifo_no_push_cnt",
        "sync_fifo.v",
        "cnt_r <= cnt_r + 3'd1;",
        "cnt_r <= cnt_r;",
        "test_2_uart_tx",
    ),
    (
        "M03_sync_edge_broken",
        "ma_engine.v",
        "sync3 <= sync2;",
        "sync3 <= sync1;",
        "test_3_uart_rx_and_glitch_reject",
    ),
    (
        "M04_priority_reversed",
        "ma_engine.v",
        "for (k = 15; k >= 0; k = k - 1)",
        "for (k = 0; k < 16; k = k + 1)",
        "test_7_priority_and_lockstep_fuzz",
    ),
    (
        "M05_timer_no_decrement",
        "ma_engine.v",
        "tmr <= tmr - 16'd1;",
        "tmr <= tmr;",
        "test_2_uart_tx",
    ),
    (
        "M06_shift_dir_broken",
        "ma_engine.v",
        "wire shift_bit = dir_msb ? shift_reg[7] : shift_reg[0];",
        "wire shift_bit = shift_reg[0];",
        "test_4_spi_modes_0_to_3",
    ),
    (
        "M07_open_drain_hazard",
        "ma_engine.v",
        "assign bidir_out = 2'b00;",
        "assign bidir_out = oe_reg;",
        "test_5_i2c_master_open_drain",
    ),
    (
        "M08_cfg_hold_init_out_broken",
        "ma_engine.v",
        "out_reg    <= init_out;",
        "out_reg    <= 3'd0;",
        "test_1_reset_and_hot_reload",
    ),
    (
        "M09_token_fifo_disconnected",
        "project.v",
        "wire tok_push_w     = (eng0_rx_push &&  eng0_rx_dst_fifo) || (eng1_rx_push &&  eng1_rx_dst_fifo);",
        "wire tok_push_w     = 1'b0;",
        "test_6_zero_cpu_uart_to_spi_bridge",
    ),
    (
        "M10_host_spi_miso_zeroed",
        "project.v",
        "host_miso_sr <= host_rx_dout;",
        "host_miso_sr <= 8'd0;",
        "test_3_uart_rx_and_glitch_reject",
    ),
]


def run_mutant(mid, fname, old, new, testcase):
    with tempfile.TemporaryDirectory(prefix=f"mut_{mid}_") as td:
        tmp_src = Path(td) / "src"
        tmp_bld = Path(td) / "build"
        shutil.copytree(SRC_DIR, tmp_src)

        target = tmp_src / fname
        txt = target.read_text()
        if old not in txt:
            print(f"ERROR [{mid}]: pattern not found in {fname}")
            return False
        target.write_text(txt.replace(old, new, 1))

        cmd = [
            "make", "-C", str(TEST_DIR), "-B",
            f"SRC_DIR={tmp_src}",
            f"SIM_BUILD={tmp_bld}",
            f"COCOTB_TESTCASE={testcase}",
            "FST=",
        ]
        res = subprocess.run(cmd, capture_output=True, text=True)
        killed = res.returncode != 0
        status = "KILLED" if killed else "SURVIVED (VACUITY BUG!)"
        print(f"  [{status}] {mid:30s} ({fname}) -> {testcase}")
        return killed


def main():
    print(f"Running {len(MUTANTS)} planted-bug RTL mutations (isolated temp copies)...")
    kills = 0
    for m in MUTANTS:
        if run_mutant(*m):
            kills += 1
    print(f"MUTATION SCORE: {kills}/{len(MUTANTS)} killed ({100.0*kills/len(MUTANTS):.1f}%)")
    if kills != len(MUTANTS):
        sys.exit(1)


if __name__ == "__main__":
    main()
