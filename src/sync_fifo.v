/*
 * Copyright (c) 2026 Shubham Gotawade
 * SPDX-License-Identifier: Apache-2.0
 *
 * 4-byte synchronous FIFO with clean async reset and synchronous clear.
 */

`default_nettype none

module sync_fifo (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       clear,
    input  wire       push,
    input  wire [7:0] din,
    input  wire       pop,
    output wire [7:0] dout,
    output wire       valid,
    output wire       full,
    output wire [2:0] count
);
    reg [7:0] mem [0:3];
    reg [1:0] wr_ptr;
    reg [1:0] rd_ptr;
    reg [2:0] cnt_r;

    wire empty_w  = (cnt_r == 3'd0);
    wire full_w   = (cnt_r == 3'd4);
    wire do_push  = push && !full_w;
    wire do_pop   = pop  && !empty_w;

    assign dout  = mem[rd_ptr];
    assign valid = !empty_w;
    assign full  = full_w;
    assign count = cnt_r;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            mem[0] <= 8'd0;
            mem[1] <= 8'd0;
            mem[2] <= 8'd0;
            mem[3] <= 8'd0;
            wr_ptr <= 2'd0;
            rd_ptr <= 2'd0;
            cnt_r  <= 3'd0;
        end else if (clear) begin
            wr_ptr <= 2'd0;
            rd_ptr <= 2'd0;
            cnt_r  <= 3'd0;
        end else begin
            if (do_push) begin
                mem[wr_ptr] <= din;
                wr_ptr      <= wr_ptr + 2'd1;
            end
            if (do_pop) begin
                rd_ptr <= rd_ptr + 2'd1;
            end
            if (do_push && !do_pop) begin
                cnt_r <= cnt_r + 3'd1;
            end else if (!do_push && do_pop) begin
                cnt_r <= cnt_r - 3'd1;
            end
        end
    end
endmodule
