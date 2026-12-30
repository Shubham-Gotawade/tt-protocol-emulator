/*
 * Copyright (c) 2026 Shubham Gotawade
 * SPDX-License-Identifier: Apache-2.0
 *
 * 64x16-bit hardware-triggered circular pin-trace logic analyzer + 16-bit timestamp.
 * Captures 32 pre-trigger samples + 32 trigger/post-trigger samples and reads out
 * chronologically (128 bytes: sample_0_lo, sample_0_hi, ..., sample_63_hi).
 */

`default_nettype none

module pin_trace (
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
    output wire        triggered
);
    reg [15:0] buf_mem [0:63];
    reg [5:0]  wr_ptr;
    reg [6:0]  rd_idx;
    reg [5:0]  post_cnt;
    reg [15:0] cycle_ts;
    reg [15:0] trig_ts_r;
    reg        triggered_r;
    reg        done_r;
    integer    i;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            for (i = 0; i < 64; i = i + 1) begin
                buf_mem[i] <= 16'd0;
            end
            wr_ptr      <= 6'd0;
            rd_idx      <= 7'd0;
            post_cnt    <= 6'd0;
            cycle_ts    <= 16'd0;
            trig_ts_r   <= 16'd0;
            triggered_r <= 1'b0;
            done_r      <= 1'b0;
        end else if (cfg_hold) begin
            wr_ptr      <= 6'd0;
            rd_idx      <= 7'd0;
            post_cnt    <= 6'd0;
            cycle_ts    <= 16'd0;
            trig_ts_r   <= 16'd0;
            triggered_r <= 1'b0;
            done_r      <= 1'b0;
        end else begin
            cycle_ts <= cycle_ts + 16'd1;

            if (rearm) begin
                wr_ptr      <= 6'd0;
                rd_idx      <= 7'd0;
                post_cnt    <= 6'd0;
                trig_ts_r   <= 16'd0;
                triggered_r <= 1'b0;
                done_r      <= 1'b0;
            end else begin
                if (!done_r) begin
                    buf_mem[wr_ptr] <= sample_in;
                    wr_ptr          <= wr_ptr + 6'd1;
                    if (!triggered_r) begin
                        if (trig_in) begin
                            triggered_r <= 1'b1;
                            trig_ts_r   <= cycle_ts;
                            post_cnt    <= 6'd30;
                        end
                    end else begin
                        if (post_cnt == 6'd0) begin
                            done_r <= 1'b1;
                        end else begin
                            post_cnt <= post_cnt - 6'd1;
                        end
                    end
                end

                if (rd_pop) begin
                    rd_idx <= rd_idx + 7'd1;
                end
            end
        end
    end

    wire [5:0]  rd_addr = wr_ptr + rd_idx[6:1];
    wire [15:0] rd_word = buf_mem[rd_addr];

    assign rd_byte   = rd_idx[0] ? rd_word[15:8] : rd_word[7:0];
    assign trig_ts   = trig_ts_r;
    assign done      = done_r;
    assign triggered = triggered_r;
endmodule
