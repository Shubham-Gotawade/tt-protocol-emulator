#!/usr/bin/env python3
"""
mutate.py — 26-Mutant Planted-Bug Anti-Vacuity Suite (Rulewire ASIC).
Injects 24 realistic RTL faults across all 5 Verilog modules into isolated temp
copies of src/ (never modifying working files) and proves cocotb catches 24/24.
"""

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SRC_DIR = REPO / "src"
TEST_DIR = REPO / "test"

# (id, file, old_code, new_code, test_module, testcase)
MUTANTS = [
    ('M01_fifo_stuck_rd_ptr',       'sync_fifo.v',  'rd_ptr <= rd_ptr + PTR_ONE;', 'rd_ptr <= rd_ptr;', 'test', 'test_2_uart_tx'),
    ('M02_fifo_no_push_cnt',        'sync_fifo.v',  'cnt_r <= cnt_r + CNT_ONE;', 'cnt_r <= cnt_r;', 'test', 'test_2_uart_tx'),
    ('M03_fifo_no_pop_cnt',         'sync_fifo.v',  'cnt_r <= cnt_r - CNT_ONE;', 'cnt_r <= cnt_r;', 'test', 'test_2_uart_tx'),
    ('M04_sync_edge_broken',        'ma_engine.v',  'sync3 <= sync2;', 'sync3 <= sync1;', 'test', 'test_3_uart_rx_and_glitch_reject'),
    ('M05_priority_tree_broken',    'ma_engine.v',  'wire s0 = m0;\n            wire s1 = ~m0 & m1;', 'wire s0 = ~m1 & m0;\n            wire s1 = m1;', 'test', 'test_7_priority_and_lockstep_fuzz'),
    ('M06_timer_no_decrement',      'ma_engine.v',  "tmr        <= tmr - 16'd1;", 'tmr        <= tmr;', 'test', 'test_2_uart_tx'),
    ('M07_shift_dir_broken',        'ma_engine.v',  'wire shift_bit = dir_msb ? shift_reg[7] : shift_reg[0];', 'wire shift_bit = shift_reg[0];', 'test', 'test_4_spi_modes_0_to_3'),
    ('M08_open_drain_hazard',       'ma_engine.v',  "assign bidir_out   = (run_en && !od_mode && pp_bidir) ? out_reg[1:0] : 2'b00;", 'assign bidir_out   = oe_reg;', 'test', 'test_5_i2c_master_open_drain'),
    ('M09_cfg_hold_init_out_broken','ma_engine.v',  'out_reg    <= init_out;', "out_reg    <= 3'd0;", 'test', 'test_1_reset_and_hot_reload'),
    ('M10_load_tx_shift_broken',    'ma_engine.v',  "3'd6:       shift_reg <= dir_msb ? {tx_data[6:0], 1'b0}        : {1'b0, tx_data[7:1]};", "3'd6:       shift_reg <= tx_data;", 'test', 'test_9_ethernet_10baset_tx_and_pin_trace'),
    ('M11_flag_set_disabled',       'ma_engine.v',  "assign flag_set         = run_en && rule_hit && (flag_op == 2'd1);", "assign flag_set         = 1'b0;", 'test', 'test_12_quad_concurrent_and_pin_ownership_guard'),
    ('M12_crc_fb_broken',           'wire_codec.v', 'wire        fb_lsb       = crc_reg[0] ^ bit_in;', "wire        fb_lsb       = 1'b0;", 'test', 'test_9_ethernet_10baset_tx_and_pin_trace'),
    ('M13_crc_xor_out_dropped',     'wire_codec.v', 'assign crc_out_bit = (crc_lsb ? crc_reg[0] : msb_bit) ^ crc_xor_out;', 'assign crc_out_bit = (crc_lsb ? crc_reg[0] : msb_bit);', 'test', 'test_9_ethernet_10baset_tx_and_pin_trace'),
    ('M14_manchester_polarity_bad', 'wire_codec.v', 'wire manch_bit = raw_out[0] ^ ~raw_out[1];', 'wire manch_bit = raw_out[0];', 'test', 'test_9_ethernet_10baset_tx_and_pin_trace'),
    ('M15_usb_stuff_threshold_off', 'wire_codec.v', "2'd1:    stuff_hit_r = (run_cnt >= 3'd6);", "2'd1:    stuff_hit_r = (run_cnt >= 3'd7);", 'test', 'test_10_usb_ls_tx_nrzi_stuffing_crc16'),
    ('M16_nrzi_toggle_disabled',    'wire_codec.v', 'nrzi_state <= ~nrzi_state;', 'nrzi_state <= nrzi_state;', 'test', 'test_10_usb_ls_tx_nrzi_stuffing_crc16'),
    ('M17_trace_never_done',        'pin_trace.v',  "done_r <= 1'b1;", "done_r <= 1'b0;", 'test', 'test_9_ethernet_10baset_tx_and_pin_trace'),
    ('M18_trace_rd_ptr_stuck',      'pin_trace.v',  "rd_idx <= rd_idx + 7'd1;", 'rd_idx <= rd_idx;', 'test', 'test_9_ethernet_10baset_tx_and_pin_trace'),
    ('M19_token_fifo_disconnected', 'project.v',    'wire tok0_push_w = e0_psh_t0 || e1_psh_t0 || e2_psh_t0 || e3_psh_t0;', "wire tok0_push_w = 1'b0;", 'test', 'test_6_zero_cpu_uart_to_spi_bridge'),
    ('M20_pin_oe_mask_bypassed',    'project.v',    "assign safe_uio_oe      = gated_uio_oe & pin_oe_mask;", "assign safe_uio_oe      = gated_uio_oe;", 'test', 'test_12_quad_concurrent_and_pin_ownership_guard'),
    ('M21_byte_eq_stuck_zero',      'ma_engine.v',  "wire byte_eq   = (((shift_reg ^ match_val) & match_mask) == 8'd0);", "wire byte_eq   = 1'b0;", 'test_rulewire', 'test_r4_i2c_target_addr_match_clock_stretch'),
    ('M22_manchester_dpll_broken',  'wire_codec.v', 'if (rx_edge && (dpll_cnt >= dpll_sample)) begin', "if (1'b0) begin", 'test_rulewire', 'test_r1_ethernet_10baset_tx_rx_loopback_and_profiler'),
    ('M23_nrzi_dpll_polarity_flip', 'wire_codec.v', 'dpll_rx_bit_r <= (rx_lvl == dpll_prev_lvl);', 'dpll_rx_bit_r <= (rx_lvl != dpll_prev_lvl);', 'test_rulewire', 'test_r2_usb_ls_rx_dpll_6x1_destuffer'),
    ('M24_nco_tick_disabled',       'wire_codec.v', 'dpll_tick_r <= nco_sum[16];', "dpll_tick_r <= 1'b0;", 'test_rulewire', 'test_r6_fractional_nco_921600_and_16b_fifo'),
    ('M25_reconfig_out_hold_dropped', 'project.v', 'assign eng0_final_out = (e0_cfg && !full_cfg) ? eng0_out_hold : eng0_raw_out;', 'assign eng0_final_out = eng0_raw_out;', 'test_partial_reconfig', 'test_pr1_zero_downtime_firewall_hot_patch'),
    ('M26_reconfig_non_interfer_brk', 'project.v', "wire is_full = (cfg_target == 3'd0) || (cfg_target == 3'd7);", "wire is_full = 1'b1;", 'test_partial_reconfig', 'test_pr2_unbounded_multistage_pingpong_paging'),
]


def run_mutant(mid, fname, old, new, mod, testcase):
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
            f"COCOTB_TEST_MODULES={mod}",
            f"COCOTB_TESTCASE={testcase}",
            "FST=",
        ]
        res = subprocess.run(cmd, capture_output=True, text=True)
        killed = (res.returncode != 0) or ("FAIL=0" not in res.stdout)
        status = "KILLED" if killed else "SURVIVED"
        print(f"  [{status:8s}] {mid:30s} ({fname} -> {mod}.{testcase})")
        return killed


def main():
    print(f"=== Rulewire {len(MUTANTS)}-Mutant Anti-Vacuity Suite ===")
    killed = sum(1 for m in MUTANTS if run_mutant(*m))
    print(f"\nMUTATION SCORE: {killed}/{len(MUTANTS)} ({100.0 * killed / len(MUTANTS):.1f}%)")
    if killed != len(MUTANTS):
        sys.exit(1)


if __name__ == "__main__":
    main()
