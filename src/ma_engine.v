/*
 * Copyright (c) 2026 Shubham Gotawade
 * SPDX-License-Identifier: Apache-2.0
 *
 * Micro-P4 Reactive Match-Action Wire Engine (16 parallel 48-bit rules,
 * lowest-index priority encoder, 2-FF input synchronizers, timer, bit
 * counter, bidirectional shift register, and open-drain safety interlock).
 */

`default_nettype none

module ma_engine (
    input  wire         clk,
    input  wire         rst_n,
    input  wire         cfg_hold,
    input  wire [831:0] cfg_flat,
    input  wire [3:0]   ext_pins,
    input  wire         tx_valid,
    input  wire [7:0]   tx_data,
    output wire         tx_pop,
    output wire         rx_push,
    output wire [7:0]   rx_data,
    output wire [2:0]   out_pins,
    output wire [1:0]   bidir_out,
    output wire [1:0]   bidir_oe,
    output wire         active,
    output wire         tx_src_fifo,
    output wire         rx_dst_fifo
);
    // -------------------------------------------------------------------------
    // Per-engine config slice (bytes 96..103 = bits 768..831)
    // -------------------------------------------------------------------------
    wire [15:0] tmr_a      = cfg_flat[783:768];
    wire [15:0] tmr_b      = cfg_flat[799:784];
    wire [15:0] tmr_c      = cfg_flat[815:800];
    wire        eng_enable = cfg_flat[816];
    wire        dir_msb    = cfg_flat[817];
    assign      tx_src_fifo = cfg_flat[818];
    assign      rx_dst_fifo = cfg_flat[819];
    wire        od_mode    = cfg_flat[820];
    wire [2:0]  init_out   = cfg_flat[823:821];

    // -------------------------------------------------------------------------
    // 2-FF input synchronizers + 1-FF edge-detect stage for ext_pins[3:0]
    // Always active after rst_n so idle-high lines settle during cfg_hold.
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

    // -------------------------------------------------------------------------
    // 16 Parallel Rule Match Comparators
    // -------------------------------------------------------------------------
    wire [15:0] rule_match;
    wire [15:0] reserved_rule_bits;

    genvar g;
    generate
        for (g = 0; g < 16; g = g + 1) begin : gen_match
            wire [11:0] r_match = cfg_flat[g*48 +: 12];
            wire [11:0] r_mask  = cfg_flat[g*48 + 12 +: 12];
            wire [1:0]  r_psel  = cfg_flat[g*48 + 45 +: 2];
            wire        r_plvl  = sync2[r_psel];
            wire        r_prise =  sync2[r_psel] & ~sync3[r_psel];
            wire        r_pfall = ~sync2[r_psel] &  sync3[r_psel];
            wire [11:0] r_ev    = {
                1'b1, r_pfall, r_prise, r_plvl,
                shift_bit, tx_valid, cnt_zero, tmr_zero, state
            };
            assign rule_match[g]         = r_match[11] && ((r_ev & r_mask) == (r_match & r_mask));
            assign reserved_rule_bits[g] = cfg_flat[g*48 + 47];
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

    // Explicit 16:1 mux over packed cfg_flat (Icarus + Yosys + Verilator safe)
    reg [47:0] win_word;
    always @(*) begin
        case (win_idx)
            4'd0:  win_word = cfg_flat[  0*48 +: 48];
            4'd1:  win_word = cfg_flat[  1*48 +: 48];
            4'd2:  win_word = cfg_flat[  2*48 +: 48];
            4'd3:  win_word = cfg_flat[  3*48 +: 48];
            4'd4:  win_word = cfg_flat[  4*48 +: 48];
            4'd5:  win_word = cfg_flat[  5*48 +: 48];
            4'd6:  win_word = cfg_flat[  6*48 +: 48];
            4'd7:  win_word = cfg_flat[  7*48 +: 48];
            4'd8:  win_word = cfg_flat[  8*48 +: 48];
            4'd9:  win_word = cfg_flat[  9*48 +: 48];
            4'd10: win_word = cfg_flat[ 10*48 +: 48];
            4'd11: win_word = cfg_flat[ 11*48 +: 48];
            4'd12: win_word = cfg_flat[ 12*48 +: 48];
            4'd13: win_word = cfg_flat[ 13*48 +: 48];
            4'd14: win_word = cfg_flat[ 14*48 +: 48];
            4'd15: win_word = cfg_flat[ 15*48 +: 48];
        endcase
    end

    // Decode winning action fields
    wire [3:0] next_state = win_word[27:24];
    wire [1:0] out0_op    = win_word[29:28];
    wire [1:0] out1_op    = win_word[31:30];
    wire [1:0] out2_op    = win_word[33:32];
    wire [1:0] oe0_op     = win_word[35:34];
    wire [1:0] oe1_op     = win_word[37:36];
    wire [1:0] tmr_op     = win_word[39:38];
    wire [1:0] cnt_op     = win_word[41:40];
    wire [2:0] shift_op   = win_word[44:42];
    wire [1:0] win_psel   = win_word[46:45];
    wire       win_plvl   = sync2[win_psel];

    // Combinational FIFO handshakes (sampled at the same posedge clk as rule fire)
    assign tx_pop  = run_en && rule_hit && (shift_op == 3'd1 || shift_op == 3'd6);
    assign rx_push = run_en && rule_hit && (shift_op == 3'd5 || shift_op == 3'd7);
    assign rx_data = (shift_op == 3'd7) ? {7'd0, win_plvl} : shift_reg;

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

            // Output 0 (data / TX / MOSI)
            case (out0_op)
                2'd1: out_reg[0] <= 1'b0;
                2'd2: out_reg[0] <= 1'b1;
                2'd3: out_reg[0] <= shift_bit;
                default: ;
            endcase

            // Output 1 (SCLK / strobe)
            case (out1_op)
                2'd1: out_reg[1] <= 1'b0;
                2'd2: out_reg[1] <= 1'b1;
                2'd3: out_reg[1] <= ~out_reg[1];
                default: ;
            endcase

            // Output 2 (CS_n / aux)
            case (out2_op)
                2'd1: out_reg[2] <= 1'b0;
                2'd2: out_reg[2] <= 1'b1;
                2'd3: out_reg[2] <= ~out_reg[2];
                default: ;
            endcase

            // Open-drain OE 0 (SDA / 1-Wire)
            case (oe0_op)
                2'd1: oe_reg[0] <= 1'b0;
                2'd2: oe_reg[0] <= 1'b1;
                2'd3: oe_reg[0] <= ~shift_bit;
                default: ;
            endcase

            // Open-drain OE 1 (SCL)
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
                3'd1, 3'd6: shift_reg <= tx_data;
                3'd2:       shift_reg <= dir_msb ? {shift_reg[6:0], 1'b0}     : {1'b0, shift_reg[7:1]};
                3'd3, 3'd4: shift_reg <= dir_msb ? {shift_reg[6:0], win_plvl} : {win_plvl, shift_reg[7:1]};
                default: ;
            endcase
        end
    end

    // Hardware open-drain safety interlock:
    // bidir_out is hard-tied LOW, and bidir_oe is gated by od_mode & run_en.
    assign out_pins  = out_reg;
    assign bidir_out = 2'b00;
    assign bidir_oe  = (run_en && od_mode) ? oe_reg : 2'b00;
    assign active    = active_reg;

    wire _unused = &{1'b0, cfg_flat[831:824], reserved_rule_bits, win_word[23:0], win_word[47]};
endmodule
