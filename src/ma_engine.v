/*
 * Copyright (c) 2026 Shubham Gotawade
 * SPDX-License-Identifier: Apache-2.0
 *
 * Micro-P4 v1.0 Parallel Match-Action Wire Engine:
 *   - 16 parallel 56-bit rules (14-bit match, 14-bit mask, 28-bit action)
 *   - 1-cycle lowest-index priority resolution @ 60 MHz
 *   - Zero-gap byte streaming (load_tx_shift), shared 4-bit event bus,
 *     pin_trace trigger pulse, and wire_codec framing hooks
 *   - Unconditional hardware open-drain safety interlock (od_mode locks bidir_out=0)
 */

`default_nettype none

module ma_engine (
    input  wire         clk,
    input  wire         rst_n,
    input  wire         cfg_hold,
    input  wire [959:0] cfg_flat,
    input  wire [3:0]   ext_pins,
    input  wire [3:0]   shared_flags,
    input  wire         codec_stuff_hit,
    input  wire         codec_crc_done,
    input  wire         codec_crc_zero,
    input  wire         codec_crc_out_bit,
    input  wire         codec_stuff_val,
    input  wire         tx_valid,
    input  wire [7:0]   tx_data,
    output wire         tx_pop,
    output wire         rx_push,
    output wire [7:0]   rx_data,
    output wire [2:0]   out_pins,
    output wire [1:0]   bidir_out,
    output wire [1:0]   bidir_oe,
    output wire         active,
    output wire [1:0]   tx_src_sel,
    output wire [1:0]   rx_dst_sel,
    output wire         flag_set,
    output wire         flag_clr,
    output wire         trace_trig,
    output wire         wc_crc_step,
    output wire         wc_crc_shift_out,
    output wire         wc_crc_reset,
    output wire         wc_bit_in,
    output wire         wc_stuff_strobe,
    output wire         wc_stuff_bit_in
);
    // -------------------------------------------------------------------------
    // Per-engine config header (bytes 112..119 = bits 896..959)
    // -------------------------------------------------------------------------
    wire [15:0] tmr_a        = cfg_flat[911:896];
    wire [15:0] tmr_b        = cfg_flat[927:912];
    wire [15:0] tmr_c        = cfg_flat[943:928];
    wire        eng_enable   = cfg_flat[944];
    wire        dir_msb      = cfg_flat[945];
    assign      tx_src_sel   = cfg_flat[947:946];
    assign      rx_dst_sel   = cfg_flat[949:948];
    wire        od_mode      = cfg_flat[950];
    wire        pp_bidir     = cfg_flat[951];
    wire [2:0]  init_out     = cfg_flat[954:952];
    wire [1:0]  flag_sel     = cfg_flat[956:955];
    wire [1:0]  codec_ev_sel = cfg_flat[958:957];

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

    // -------------------------------------------------------------------------
    // Engine datapath state registers
    // -------------------------------------------------------------------------
    reg [3:0]  state;
    reg [15:0] tmr;
    reg [3:0]  cnt;
    reg [7:0]  shift_reg;
    reg [2:0]  out_reg;
    reg [1:0]  oe_reg;
    reg        active_reg;

    wire shift_bit = dir_msb ? shift_reg[7] : shift_reg[0];
    wire tmr_zero  = (tmr == 16'd0);
    wire cnt_zero  = (cnt == 4'd0);
    wire run_en    = (!cfg_hold) && eng_enable;
    wire flag_in   = shared_flags[flag_sel];

    reg codec_ev;
    always @(*) begin
        case (codec_ev_sel)
            2'd1:    codec_ev = codec_crc_done;
            2'd2:    codec_ev = codec_crc_zero;
            default: codec_ev = codec_stuff_hit;
        endcase
    end

    // -------------------------------------------------------------------------
    // 16 Parallel Rule Match Comparators (56 bits per rule)
    // -------------------------------------------------------------------------
    wire [15:0] rule_match;

    genvar g;
    generate
        for (g = 0; g < 16; g = g + 1) begin : gen_match
            wire [13:0] r_match = cfg_flat[g*56 +: 14];
            wire [13:0] r_mask  = cfg_flat[g*56 + 14 +: 14];
            wire [1:0]  r_psel  = cfg_flat[g*56 + 49 +: 2];
            wire        r_plvl  = sync2[r_psel];
            wire        r_prise =  sync2[r_psel] & ~sync3[r_psel];
            wire        r_pfall = ~sync2[r_psel] &  sync3[r_psel];
            wire [13:0] r_ev    = {
                codec_ev, flag_in, 1'b1, r_pfall, r_prise, r_plvl,
                shift_bit, tx_valid, cnt_zero, tmr_zero, state
            };
            assign rule_match[g] = r_match[11] && ((r_ev & r_mask) == (r_match & r_mask));
        end
    endgenerate

    // -------------------------------------------------------------------------
    // Lowest-Index Priority Encoder (rule 0 has highest priority)
    // -------------------------------------------------------------------------
    reg       rule_hit;
    reg [3:0] win_idx;
    integer   k;

    always @(*) begin
        rule_hit = 1'b0;
        win_idx  = 4'd0;
        for (k = 15; k >= 0; k = k - 1) begin
            if (rule_match[k]) begin
                rule_hit = 1'b1;
                win_idx  = k[3:0];
            end
        end
    end

    reg [55:0] win_word;
    always @(*) begin
        case (win_idx)
            4'd0:  win_word = cfg_flat[0*56  +: 56];
            4'd1:  win_word = cfg_flat[1*56  +: 56];
            4'd2:  win_word = cfg_flat[2*56  +: 56];
            4'd3:  win_word = cfg_flat[3*56  +: 56];
            4'd4:  win_word = cfg_flat[4*56  +: 56];
            4'd5:  win_word = cfg_flat[5*56  +: 56];
            4'd6:  win_word = cfg_flat[6*56  +: 56];
            4'd7:  win_word = cfg_flat[7*56  +: 56];
            4'd8:  win_word = cfg_flat[8*56  +: 56];
            4'd9:  win_word = cfg_flat[9*56  +: 56];
            4'd10: win_word = cfg_flat[10*56 +: 56];
            4'd11: win_word = cfg_flat[11*56 +: 56];
            4'd12: win_word = cfg_flat[12*56 +: 56];
            4'd13: win_word = cfg_flat[13*56 +: 56];
            4'd14: win_word = cfg_flat[14*56 +: 56];
            default: win_word = cfg_flat[15*56 +: 56];
        endcase
    end

    wire [3:0] next_state   = win_word[31:28];
    wire [1:0] out0_op      = win_word[33:32];
    wire [1:0] out1_op      = win_word[35:34];
    wire [1:0] out2_op      = win_word[37:36];
    wire [1:0] oe0_op       = win_word[39:38];
    wire [1:0] oe1_op       = win_word[41:40];
    wire [1:0] tmr_op       = win_word[43:42];
    wire [1:0] cnt_op       = win_word[45:44];
    wire [2:0] shift_op     = win_word[48:46];
    wire [1:0] win_psel     = win_word[50:49];
    wire [1:0] wire_op      = win_word[52:51];
    wire [1:0] flag_op      = win_word[54:53];
    wire       stuff_inject = win_word[55];
    wire       win_plvl     = sync2[win_psel];

    wire tx_first_bit  = dir_msb ? tx_data[7] : tx_data[0];
    wire eff_shift_bit = (shift_op == 3'd1 || shift_op == 3'd6) ? tx_first_bit : shift_bit;

    // Combinational FIFO, shared flag, trace trigger & wire_codec handshakes
    assign tx_pop           = run_en && rule_hit && (shift_op == 3'd1 || shift_op == 3'd6);
    assign rx_push          = run_en && rule_hit && (shift_op == 3'd5 || shift_op == 3'd7);
    assign rx_data          = (shift_op == 3'd7) ? {7'd0, win_plvl} : shift_reg;

    assign flag_set         = run_en && rule_hit && (flag_op == 2'd1);
    assign flag_clr         = run_en && rule_hit && (flag_op == 2'd2);
    assign trace_trig       = run_en && rule_hit && (flag_op == 2'd3);

    assign wc_crc_step      = run_en && rule_hit && !stuff_inject && (wire_op == 2'd1);
    assign wc_crc_shift_out = run_en && rule_hit && !stuff_inject && (wire_op == 2'd2);
    assign wc_crc_reset     = run_en && rule_hit && (wire_op == 2'd3);
    assign wc_bit_in        = eff_shift_bit;
    assign wc_stuff_strobe  = run_en && rule_hit && (stuff_inject || wire_op == 2'd1 || wire_op == 2'd2);
    assign wc_stuff_bit_in  = stuff_inject ? codec_stuff_val :
                              (wire_op == 2'd2) ? codec_crc_out_bit : eff_shift_bit;

    // -------------------------------------------------------------------------
    // Sequential Action Execution
    // -------------------------------------------------------------------------
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            state      <= 4'd0;
            tmr        <= 16'd0;
            cnt        <= 4'd0;
            shift_reg  <= 8'd0;
            out_reg    <= 3'd0;
            oe_reg     <= 2'd0;
            active_reg <= 1'b0;
        end else if (cfg_hold) begin
            state      <= 4'd0;
            tmr        <= 16'd0;
            cnt        <= 4'd0;
            shift_reg  <= 8'd0;
            out_reg    <= init_out;
            oe_reg     <= 2'd0;
            active_reg <= 1'b0;
        end else if (!eng_enable) begin
            active_reg <= 1'b0;
        end else if (!rule_hit) begin
            active_reg <= 1'b0;
            if (tmr != 16'd0) begin
                tmr <= tmr - 16'd1;
            end
        end else begin
            active_reg <= 1'b1;
            state      <= next_state;

            // Output 0 (data / TX / MOSI / CRC / stuff)
            if (stuff_inject) begin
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

            // Timer
            case (tmr_op)
                2'd0: if (tmr != 16'd0) tmr <= tmr - 16'd1;
                2'd1: tmr <= tmr_a;
                2'd2: tmr <= tmr_b;
                2'd3: tmr <= tmr_c;
            endcase

            // Bit counter
            case (cnt_op)
                2'd1: cnt <= 4'd8;
                2'd2: if (cnt != 4'd0) cnt <= cnt - 4'd1;
                2'd3: cnt <= 4'd7;
                default: ;
            endcase

            // Shift register
            case (shift_op)
                3'd1:       shift_reg <= tx_data;
                3'd2:       shift_reg <= dir_msb ? {shift_reg[6:0], 1'b0}     : {1'b0, shift_reg[7:1]};
                3'd3, 3'd4: shift_reg <= dir_msb ? {shift_reg[6:0], win_plvl} : {win_plvl, shift_reg[7:1]};
                3'd6:       shift_reg <= dir_msb ? {tx_data[6:0], 1'b0}       : {1'b0, tx_data[7:1]};
                default: ;
            endcase
        end
    end

    // Unconditional Hardware Open-Drain Safety Interlock:
    // When od_mode=1, bidir_out is hard-tied LOW regardless of pp_bidir.
    // Push-pull bidir requires explicit od_mode=0 && pp_bidir=1.
    assign out_pins  = out_reg;
    assign bidir_out = (run_en && !od_mode && pp_bidir) ? out_reg[1:0] : 2'b00;
    assign bidir_oe  = (run_en && (od_mode || pp_bidir)) ? oe_reg : 2'b00;
    assign active    = active_reg;

    wire _unused = &{1'b0, cfg_flat[959], win_word[27:0]};
endmodule
