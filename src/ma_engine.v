/*
 * Copyright (c) 2026 Shubham Gotawade
 * SPDX-License-Identifier: Apache-2.0
 *
 * Rulewire Parallel Match-Action Wire Engine (65+ MHz Slow-Corner Arch):
 *   - 16 parallel 58-bit rules (15-bit match, 15-bit mask, 28-bit action)
 *   - Pre-registered tmr_zero_r / cnt_zero_r + 4x4 hierarchical one-hot tree
 *   - 1-cycle masked byte/address pattern matcher (event bit 14: byte_eq)
 *   - Fractional NCO / Hardware DPLL timer source (tmr_src) & RX destuff hooks
 *   - Live Rule Profiler debug outputs (dbg_state, dbg_win_idx)
 *   - Unconditional hardware open-drain safety interlock (od_mode locks bidir_out=0)
 */

`default_nettype none

module ma_engine (
    input  wire          clk,
    input  wire          rst_n,
    input  wire          cfg_hold,
    input  wire [1007:0] cfg_flat,
    input  wire [3:0]    ext_pins,
    input  wire [3:0]    shared_flags,
    input  wire          codec_stuff_hit,
    input  wire          codec_crc_done,
    input  wire          codec_crc_zero,
    input  wire          codec_crc_out_bit,
    input  wire          codec_stuff_val,
    input  wire          codec_dpll_tick,
    input  wire          codec_rx_bit,
    input  wire          codec_rx_en,
    input  wire          tx_valid,
    input  wire [7:0]    tx_data,
    output wire          tx_pop,
    output wire          rx_push,
    output wire [7:0]    rx_data,
    output wire [2:0]    out_pins,
    output wire [1:0]    bidir_out,
    output wire [1:0]    bidir_oe,
    output wire          active,
    output wire [1:0]    tx_src_sel,
    output wire [1:0]    rx_dst_sel,
    output wire          flag_set,
    output wire          flag_clr,
    output wire          trace_trig,
    output wire          wc_crc_step,
    output wire          wc_crc_shift_out,
    output wire          wc_crc_reset,
    output wire          wc_bit_in,
    output wire          wc_stuff_strobe,
    output wire          wc_stuff_bit_in,
    output wire [3:0]    sync2_out,
    output wire [3:0]    sync3_out,
    output wire [3:0]    dbg_state,
    output wire [3:0]    dbg_win_idx,
    output wire          byte_eq_out
);
    // -------------------------------------------------------------------------
    // Per-engine config header (bytes 116..125 = bits 928..1007)
    // -------------------------------------------------------------------------
    wire [15:0] tmr_a        = cfg_flat[943:928];
    wire [15:0] tmr_b        = cfg_flat[959:944];
    wire [15:0] tmr_c        = cfg_flat[975:960];
    wire        eng_enable   = cfg_flat[976];
    wire        dir_msb      = cfg_flat[977];
    assign      tx_src_sel   = cfg_flat[979:978];
    assign      rx_dst_sel   = cfg_flat[981:980];
    wire        od_mode      = cfg_flat[982];
    wire        pp_bidir     = cfg_flat[983];
    wire [2:0]  init_out     = cfg_flat[986:984];
    wire [1:0]  flag_sel     = cfg_flat[988:987];
    wire [1:0]  codec_ev_sel = cfg_flat[990:989];
    wire        tmr_src      = cfg_flat[991];
    wire [7:0]  match_val    = cfg_flat[999:992];
    wire [7:0]  match_mask   = cfg_flat[1007:1000];

    // -------------------------------------------------------------------------
    // 2-FF input synchronizers + 1-FF edge-detect stage for ext_pins[3:0]
    // -------------------------------------------------------------------------
    reg [3:0] sync1;
    reg [3:0] sync2;
    reg [3:0] sync3;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            sync1 <= 4'd0;
            sync2 <= 4'd0;
            sync3 <= 4'd0;
        end else begin
            sync1 <= ext_pins;
            sync2 <= sync1;
            sync3 <= sync2;
        end
    end

    assign sync2_out = sync2;
    assign sync3_out = sync3;

    // -------------------------------------------------------------------------
    // Engine datapath state registers + pre-registered zero flags (STA boost!)
    // -------------------------------------------------------------------------
    reg [3:0]  state;
    reg [15:0] tmr;
    reg        tmr_zero_r;
    reg [3:0]  cnt;
    reg        cnt_zero_r;
    reg [7:0]  shift_reg;
    reg [2:0]  out_reg;
    reg [1:0]  oe_reg;
    reg        active_reg;
    reg [3:0]  win_idx_r;

    wire shift_bit = dir_msb ? shift_reg[7] : shift_reg[0];
    wire tmr_zero  = tmr_src ? (tmr_zero_r && codec_dpll_tick) : tmr_zero_r;
    wire cnt_zero  = cnt_zero_r;
    wire run_en    = (!cfg_hold) && eng_enable;
    wire flag_in   = shared_flags[flag_sel];
    wire byte_eq   = (((shift_reg ^ match_val) & match_mask) == 8'd0);

    reg codec_ev;
    always @(*) begin
        case (codec_ev_sel)
            2'd1:    codec_ev = codec_crc_done;
            2'd2:    codec_ev = codec_crc_zero;
            2'd3:    codec_ev = codec_dpll_tick;
            default: codec_ev = codec_stuff_hit;
        endcase
    end

    // -------------------------------------------------------------------------
    // 16 Parallel Rule Match Comparators (58 bits per rule)
    // -------------------------------------------------------------------------
    wire [15:0] rule_match;
    wire [27:0] rule_act [0:15];

    genvar g;
    generate
        for (g = 0; g < 16; g = g + 1) begin : gen_match
            wire [14:0] r_match = cfg_flat[g*58 +: 15];
            wire [14:0] r_mask  = cfg_flat[g*58 + 15 +: 15];
            assign      rule_act[g] = cfg_flat[g*58 + 30 +: 28];
            wire [1:0]  r_psel  = rule_act[g][22:21];
            wire        r_plvl  = sync2[r_psel];
            wire        r_prise =  sync2[r_psel] & ~sync3[r_psel];
            wire        r_pfall = ~sync2[r_psel] &  sync3[r_psel];
            wire [14:0] r_ev    = {
                byte_eq, codec_ev, flag_in, 1'b1, r_pfall, r_prise, r_plvl,
                shift_bit, tx_valid, cnt_zero, tmr_zero, state
            };
            assign rule_match[g] = r_match[11] && ((r_ev & r_mask) == (r_match & r_mask));
        end
    endgenerate

    // -------------------------------------------------------------------------
    // 4x4 Hierarchical One-Hot Priority Encoder + Balanced Action OR-Tree
    // (Cuts priority-cascade depth from 16 -> 4 for 65+ MHz slow-corner STA)
    // -------------------------------------------------------------------------
    wire [3:0]  grp_hit;
    wire [27:0] grp_act [0:3];
    wire [1:0]  grp_idx [0:3];

    genvar q;
    generate
        for (q = 0; q < 4; q = q + 1) begin : gen_quad
            wire m0 = rule_match[q*4 + 0];
            wire m1 = rule_match[q*4 + 1];
            wire m2 = rule_match[q*4 + 2];
            wire m3 = rule_match[q*4 + 3];

            wire s0 = m0;
            wire s1 = ~m0 & m1;
            wire s2 = ~m0 & ~m1 & m2;
            wire s3 = ~m0 & ~m1 & ~m2 & m3;

            assign grp_hit[q] = m0 | m1 | m2 | m3;
            assign grp_idx[q] = s0 ? 2'd0 : (s1 ? 2'd1 : (s2 ? 2'd2 : 2'd3));
            assign grp_act[q] = ({28{s0}} & rule_act[q*4 + 0]) |
                                ({28{s1}} & rule_act[q*4 + 1]) |
                                ({28{s2}} & rule_act[q*4 + 2]) |
                                ({28{s3}} & rule_act[q*4 + 3]);
        end
    endgenerate

    wire gs0 = grp_hit[0];
    wire gs1 = ~grp_hit[0] & grp_hit[1];
    wire gs2 = ~grp_hit[0] & ~grp_hit[1] & grp_hit[2];
    wire gs3 = ~grp_hit[0] & ~grp_hit[1] & ~grp_hit[2] & grp_hit[3];

    wire        rule_hit = grp_hit[0] | grp_hit[1] | grp_hit[2] | grp_hit[3];
    wire [27:0] win_act  = ({28{gs0}} & grp_act[0]) |
                           ({28{gs1}} & grp_act[1]) |
                           ({28{gs2}} & grp_act[2]) |
                           ({28{gs3}} & grp_act[3]);
    wire [3:0]  win_idx  = gs0 ? {2'd0, grp_idx[0]} :
                           gs1 ? {2'd1, grp_idx[1]} :
                           gs2 ? {2'd2, grp_idx[2]} :
                                 {2'd3, grp_idx[3]};

    wire [3:0] next_state   = win_act[3:0];
    wire [1:0] out0_op      = win_act[5:4];
    wire [1:0] out1_op      = win_act[7:6];
    wire [1:0] out2_op      = win_act[9:8];
    wire [1:0] oe0_op       = win_act[11:10];
    wire [1:0] oe1_op       = win_act[13:12];
    wire [1:0] tmr_op       = win_act[15:14];
    wire [1:0] cnt_op       = win_act[17:16];
    wire [2:0] shift_op     = win_act[20:18];
    wire [1:0] win_psel     = win_act[22:21];
    wire [1:0] wire_op      = win_act[24:23];
    wire [1:0] flag_op      = win_act[26:25];
    wire       stuff_inject = win_act[27];
    wire       win_plvl     = sync2[win_psel];
    wire       rx_in_bit    = codec_rx_en ? codec_rx_bit : win_plvl;

    wire tx_first_bit  = dir_msb ? tx_data[7] : tx_data[0];
    wire eff_shift_bit = (shift_op == 3'd1 || shift_op == 3'd6) ? tx_first_bit : shift_bit;

    // Combinational FIFO, shared flag, trace trigger & wire_codec handshakes
    assign tx_pop           = run_en && rule_hit && (shift_op == 3'd1 || shift_op == 3'd6);
    assign rx_push          = run_en && rule_hit && (shift_op == 3'd5 || shift_op == 3'd7);
    assign rx_data          = (shift_op == 3'd7) ? {7'd0, rx_in_bit} : shift_reg;

    assign flag_set         = run_en && rule_hit && (flag_op == 2'd1);
    assign flag_clr         = run_en && rule_hit && (flag_op == 2'd2);
    assign trace_trig       = run_en && rule_hit && (flag_op == 2'd3);

    assign wc_crc_step      = run_en && rule_hit && !stuff_inject && (wire_op == 2'd1);
    assign wc_crc_shift_out = run_en && rule_hit && !stuff_inject && (wire_op == 2'd2);
    assign wc_crc_reset     = run_en && rule_hit && (wire_op == 2'd3);
    assign wc_bit_in        = codec_rx_en ? codec_rx_bit : eff_shift_bit;
    assign wc_stuff_strobe  = run_en && rule_hit && (stuff_inject || wire_op == 2'd1 || wire_op == 2'd2);
    assign wc_stuff_bit_in  = codec_rx_en ? codec_rx_bit :
                              stuff_inject ? codec_stuff_val :
                              (wire_op == 2'd2) ? codec_crc_out_bit : eff_shift_bit;

    wire tmr_dec_en = tmr_src ? codec_dpll_tick : 1'b1;

    // -------------------------------------------------------------------------
    // Sequential Action Execution
    // -------------------------------------------------------------------------
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            state      <= 4'd0;
            tmr        <= 16'd0;
            tmr_zero_r <= 1'b1;
            cnt        <= 4'd0;
            cnt_zero_r <= 1'b1;
            shift_reg  <= 8'd0;
            out_reg    <= 3'd0;
            oe_reg     <= 2'd0;
            active_reg <= 1'b0;
            win_idx_r  <= 4'd0;
        end else if (cfg_hold) begin
            state      <= 4'd0;
            tmr        <= 16'd0;
            tmr_zero_r <= 1'b1;
            cnt        <= 4'd0;
            cnt_zero_r <= 1'b1;
            shift_reg  <= 8'd0;
            out_reg    <= init_out;
            oe_reg     <= 2'd0;
            active_reg <= 1'b0;
            win_idx_r  <= 4'd0;
        end else if (!eng_enable) begin
            active_reg <= 1'b0;
        end else if (!rule_hit) begin
            active_reg <= 1'b0;
            if (tmr_dec_en && !tmr_zero_r) begin
                tmr        <= tmr - 16'd1;
                tmr_zero_r <= (tmr == 16'd1);
            end
        end else begin
            active_reg <= 1'b1;
            state      <= next_state;
            win_idx_r  <= win_idx;

            // Output 0 (data / TX / MOSI / CRC / stuff)
            if (stuff_inject && !codec_rx_en) begin
                out_reg[0] <= codec_stuff_val;
            end else if (wire_op == 2'd2 && out0_op == 2'd0) begin
                out_reg[0] <= codec_crc_out_bit;
            end else begin
                case (out0_op)
                    2'd1: out_reg[0] <= 1'b0;
                    2'd2: out_reg[0] <= 1'b1;
                    2'd3: out_reg[0] <= eff_shift_bit;
                    default: ;
                endcase
            end

            // Output 1 (SCLK / Manchester half-bit / strobe)
            case (out1_op)
                2'd1: out_reg[1] <= 1'b0;
                2'd2: out_reg[1] <= 1'b1;
                2'd3: out_reg[1] <= ~out_reg[1];
                default: ;
            endcase

            // Output 2 (CS_n / SE0 / TP_IDL / aux)
            case (out2_op)
                2'd1: out_reg[2] <= 1'b0;
                2'd2: out_reg[2] <= 1'b1;
                2'd3: out_reg[2] <= ~out_reg[2];
                default: ;
            endcase

            // Bidir OE 0 (SDA / 1-Wire / SWDIO)
            case (oe0_op)
                2'd1: oe_reg[0] <= 1'b0;
                2'd2: oe_reg[0] <= 1'b1;
                2'd3: oe_reg[0] <= ~eff_shift_bit;
                default: ;
            endcase

            // Bidir OE 1 (SCL / SWCLK)
            case (oe1_op)
                2'd1: oe_reg[1] <= 1'b0;
                2'd2: oe_reg[1] <= 1'b1;
                2'd3: oe_reg[1] <= ~oe_reg[1];
                default: ;
            endcase

            // Timer + pre-registered tmr_zero_r
            case (tmr_op)
                2'd0: begin
                    if (tmr_dec_en && !tmr_zero_r) begin
                        tmr        <= tmr - 16'd1;
                        tmr_zero_r <= (tmr == 16'd1);
                    end
                end
                2'd1: begin tmr <= tmr_a; tmr_zero_r <= (tmr_a == 16'd0); end
                2'd2: begin tmr <= tmr_b; tmr_zero_r <= (tmr_b == 16'd0); end
                2'd3: begin tmr <= tmr_c; tmr_zero_r <= (tmr_c == 16'd0); end
            endcase

            // Bit counter + pre-registered cnt_zero_r
            case (cnt_op)
                2'd1: begin cnt <= 4'd8; cnt_zero_r <= 1'b0; end
                2'd2: begin
                    if (!cnt_zero_r) begin
                        cnt        <= cnt - 4'd1;
                        cnt_zero_r <= (cnt == 4'd1);
                    end
                end
                2'd3: begin cnt <= 4'd7; cnt_zero_r <= 1'b0; end
                default: ;
            endcase

            // Shift register
            case (shift_op)
                3'd1:       shift_reg <= tx_data;
                3'd2:       shift_reg <= dir_msb ? {shift_reg[6:0], 1'b0}      : {1'b0, shift_reg[7:1]};
                3'd3, 3'd4: shift_reg <= dir_msb ? {shift_reg[6:0], rx_in_bit} : {rx_in_bit, shift_reg[7:1]};
                3'd6:       shift_reg <= dir_msb ? {tx_data[6:0], 1'b0}        : {1'b0, tx_data[7:1]};
                default: ;
            endcase
        end
    end

    // Unconditional Hardware Open-Drain Safety Interlock:
    // When od_mode=1, bidir_out is hard-tied LOW regardless of pp_bidir.
    // Push-pull bidir requires explicit od_mode=0 && pp_bidir=1.
    assign out_pins    = out_reg;
    assign bidir_out   = (run_en && !od_mode && pp_bidir) ? out_reg[1:0] : 2'b00;
    assign bidir_oe    = (run_en && (od_mode || pp_bidir)) ? oe_reg : 2'b00;
    assign active      = active_reg;
    assign dbg_state   = state;
    assign dbg_win_idx = win_idx_r;
    assign byte_eq_out = run_en && byte_eq;
endmodule
