/*
 * Copyright (c) 2026 Shubham Gotawade
 * SPDX-License-Identifier: Apache-2.0
 *
 * 512x16-bit SRAM-backed hardware-triggered circular pin-trace logic analyzer
 * + 16-bit cycle timestamp (8.533 us continuous @ 60.0 MHz).
 *
 * Captures 256 pre-trigger samples + trigger sample + 255 post-trigger samples
 * into external RM_IHPSG13_1P_512x16_c2_bm_bist and reads out chronologically
 * via cmd 0x04 (1,024 bytes: sample_0_lo, sample_0_hi, ..., sample_511_hi).
 *
 * Unwritten SRAM slots (when trigger occurs <256 cycles after reset/rearm)
 * are cleanly masked to 16'd0 without issuing an SRAM read (zero X-prop in GLS).
 */

`default_nettype none

module pin_trace #(
    parameter [8:0] POST_CNT_INIT = 9'd254
) (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        cfg_hold,
    input  wire [15:0] sample_in,
    input  wire        trig_in,
    input  wire        rearm,
    input  wire        rd_pop,
    output wire [7:0]  rd_byte,
    output wire [15:0] trig_ts,
    output wire        done,
    output wire        triggered,

    // Registered single-port SRAM interface (RM_IHPSG13_1P_512x16_c2_bm_bist)
    output wire        sram_men,
    output wire        sram_wen,
    output wire        sram_ren,
    output wire [8:0]  sram_addr,
    output wire [15:0] sram_din,
    input  wire [15:0] sram_dout
);
    localparam [1:0] RD_IDLE     = 2'd0;
    localparam [1:0] RD_PREFETCH = 2'd1;
    localparam [1:0] RD_WAIT     = 2'd2;
    localparam [1:0] RD_LATCH    = 2'd3;

    reg [8:0]  wr_ptr;
    reg        wrapped_r;
    reg [9:0]  rd_idx;
    reg [8:0]  post_cnt;
    reg [15:0] cycle_ts;
    reg [15:0] trig_ts_r;
    reg        triggered_r;
    reg        done_r;

    reg [1:0]  rd_fsm;
    reg        rd_unwritten_r;
    reg [15:0] rd_word_r;

    reg        sram_men_r;
    reg        sram_wen_r;
    reg        sram_ren_r;
    reg [8:0]  sram_addr_r;
    reg [15:0] sram_din_r;

    wire [8:0] next_word_idx = rd_idx[9:1] + 9'd1;
    wire [8:0] rd_cur_addr   = wr_ptr + rd_idx[9:1];
    wire [8:0] rd_next_addr  = wr_ptr + next_word_idx;
    wire       cur_unwritten = !wrapped_r && (rd_cur_addr >= wr_ptr);
    wire       nxt_unwritten = !wrapped_r && (rd_next_addr >= wr_ptr);

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            wr_ptr         <= 9'd0;
            wrapped_r      <= 1'b0;
            rd_idx         <= 10'd0;
            post_cnt       <= 9'd0;
            cycle_ts       <= 16'd0;
            trig_ts_r      <= 16'd0;
            triggered_r    <= 1'b0;
            done_r         <= 1'b0;
            rd_fsm         <= RD_IDLE;
            rd_unwritten_r <= 1'b0;
            rd_word_r      <= 16'd0;
            sram_men_r     <= 1'b0;
            sram_wen_r     <= 1'b0;
            sram_ren_r     <= 1'b0;
            sram_addr_r    <= 9'd0;
            sram_din_r     <= 16'd0;
        end else if (cfg_hold) begin
            wr_ptr         <= 9'd0;
            wrapped_r      <= 1'b0;
            rd_idx         <= 10'd0;
            post_cnt       <= 9'd0;
            cycle_ts       <= 16'd0;
            trig_ts_r      <= 16'd0;
            triggered_r    <= 1'b0;
            done_r         <= 1'b0;
            rd_fsm         <= RD_IDLE;
            rd_unwritten_r <= 1'b0;
            rd_word_r      <= 16'd0;
            sram_men_r     <= 1'b0;
            sram_wen_r     <= 1'b0;
            sram_ren_r     <= 1'b0;
            sram_addr_r    <= 9'd0;
            sram_din_r     <= 16'd0;
        end else begin
            cycle_ts <= cycle_ts + 16'd1;

            if (rearm) begin
                wr_ptr         <= 9'd0;
                wrapped_r      <= 1'b0;
                rd_idx         <= 10'd0;
                post_cnt       <= 9'd0;
                trig_ts_r      <= 16'd0;
                triggered_r    <= 1'b0;
                done_r         <= 1'b0;
                rd_fsm         <= RD_IDLE;
                rd_unwritten_r <= 1'b0;
                rd_word_r      <= 16'd0;
                sram_men_r     <= 1'b0;
                sram_wen_r     <= 1'b0;
                sram_ren_r     <= 1'b0;
            end else if (!done_r) begin
                // Continuous circular capture into 512x16 SRAM
                sram_men_r  <= 1'b1;
                sram_wen_r  <= 1'b1;
                sram_ren_r  <= 1'b0;
                sram_addr_r <= wr_ptr;
                sram_din_r  <= sample_in;
                wr_ptr      <= wr_ptr + 9'd1;
                if (wr_ptr == 9'd511) wrapped_r <= 1'b1;

                if (!triggered_r) begin
                    if (trig_in) begin
                        triggered_r <= 1'b1;
                        trig_ts_r   <= cycle_ts;
                        post_cnt    <= POST_CNT_INIT;
                    end
                end else begin
                    if (post_cnt == 9'd0) begin
                        done_r <= 1'b1;
                        rd_fsm <= RD_PREFETCH;
                    end else begin
                        post_cnt <= post_cnt - 9'd1;
                    end
                end
            end else begin
                // Capture frozen: single-port SRAM serves host readout prefetch
                sram_men_r <= 1'b0;
                sram_wen_r <= 1'b0;
                sram_ren_r <= 1'b0;

                case (rd_fsm)
                    RD_PREFETCH: begin
                        sram_men_r     <= !cur_unwritten;
                        sram_ren_r     <= !cur_unwritten;
                        sram_addr_r    <= rd_cur_addr;
                        rd_unwritten_r <= cur_unwritten;
                        rd_fsm         <= RD_WAIT;
                    end
                    RD_WAIT: begin
                        rd_fsm <= RD_LATCH;
                    end
                    RD_LATCH: begin
                        rd_word_r <= rd_unwritten_r ? 16'd0 : sram_dout;
                        rd_fsm    <= RD_IDLE;
                    end
                    default: begin
                        rd_fsm <= RD_IDLE;
                    end
                endcase

                if (rd_pop) begin
                    rd_idx <= rd_idx + 10'd1;
                    if (rd_idx[0]) begin
                        sram_men_r     <= !nxt_unwritten;
                        sram_wen_r     <= 1'b0;
                        sram_ren_r     <= !nxt_unwritten;
                        sram_addr_r    <= rd_next_addr;
                        rd_unwritten_r <= nxt_unwritten;
                        rd_fsm         <= RD_WAIT;
                    end
                end
            end
        end
    end

    assign rd_byte   = rd_idx[0] ? rd_word_r[15:8] : rd_word_r[7:0];
    assign trig_ts   = trig_ts_r;
    assign done      = done_r;
    assign triggered = triggered_r;

    assign sram_men  = sram_men_r;
    assign sram_wen  = sram_wen_r;
    assign sram_ren  = sram_ren_r;
    assign sram_addr = sram_addr_r;
    assign sram_din  = sram_din_r;
endmodule
