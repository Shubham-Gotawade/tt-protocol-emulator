/*
 * Copyright (c) 2026 Shubham Gotawade
 * SPDX-License-Identifier: Apache-2.0
 *
 * Parameterized synchronous FIFO (default 8 bytes) with async reset and sync clear.
 */

`default_nettype none

module sync_fifo #(
    parameter DEPTH  = 8,
    parameter ADDR_W = 3
) (
    input  wire              clk,
    input  wire              rst_n,
    input  wire              clear,
    input  wire              push,
    input  wire [7:0]        din,
    input  wire              pop,
    output wire [7:0]        dout,
    output wire              valid,
    output wire              full,
    output wire [ADDR_W:0]   count
);
    reg [7:0]        mem [0:DEPTH-1];
    reg [ADDR_W-1:0] wr_ptr;
    reg [ADDR_W-1:0] rd_ptr;
    reg [ADDR_W:0]   cnt_r;
    integer          i;

    localparam [ADDR_W:0]   DEPTH_VAL = {1'b1, {ADDR_W{1'b0}}};
    localparam [ADDR_W:0]   CNT_ZERO  = {(ADDR_W+1){1'b0}};
    localparam [ADDR_W:0]   CNT_ONE   = {{ADDR_W{1'b0}}, 1'b1};
    localparam [ADDR_W-1:0] PTR_ZERO  = {ADDR_W{1'b0}};
    localparam [ADDR_W-1:0] PTR_ONE   = {{(ADDR_W-1){1'b0}}, 1'b1};

    wire empty_w = (cnt_r == CNT_ZERO);
    wire full_w  = (cnt_r == DEPTH_VAL);
    wire do_push = push && !full_w;
    wire do_pop  = pop  && !empty_w;

    assign dout  = mem[rd_ptr];
    assign valid = !empty_w;
    assign full  = full_w;
    assign count = cnt_r;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            for (i = 0; i < DEPTH; i = i + 1) begin
                mem[i] <= 8'd0;
            end
            wr_ptr <= PTR_ZERO;
            rd_ptr <= PTR_ZERO;
            cnt_r  <= CNT_ZERO;
        end else if (clear) begin
            wr_ptr <= PTR_ZERO;
            rd_ptr <= PTR_ZERO;
            cnt_r  <= CNT_ZERO;
        end else begin
            if (do_push) begin
                mem[wr_ptr] <= din;
                wr_ptr      <= wr_ptr + PTR_ONE;
            end
            if (do_pop) begin
                rd_ptr <= rd_ptr + PTR_ONE;
            end
            if (do_push && !do_pop) begin
                cnt_r <= cnt_r + CNT_ONE;
            end else if (!do_push && do_pop) begin
                cnt_r <= cnt_r - CNT_ONE;
            end
        end
    end
endmodule
