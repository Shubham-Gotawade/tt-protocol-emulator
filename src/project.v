/*
 * Copyright (c) 2026 Shubham Gotawade
 * SPDX-License-Identifier: Apache-2.0
 *
 * Top-level Tiny Tapeout wrapper for the Micro-P4 Dual Parallel Match-Action
 * Reactive Wire Engine ASIC (IHP 130nm CMOS5L, 8x4 tiles).
 */

`default_nettype none

/* verilator lint_off DECLFILENAME */
module tt_um_shubham_gotawade_proto (
    input  wire [7:0] ui_in,    // Dedicated inputs
    output wire [7:0] uo_out,   // Dedicated outputs
    input  wire [7:0] uio_in,   // IOs: Input path
    output wire [7:0] uio_out,  // IOs: Output path
    output wire [7:0] uio_oe,   // IOs: Enable path (active high: 0=input, 1=output)
    input  wire       ena,      // always 1 when the design is powered
    input  wire       clk,      // clock (target 60 MHz)
    input  wire       rst_n     // active-low reset
);
    // -------------------------------------------------------------------------
    // 1. Host Interface Input Synchronizers (2-FF + edge detect)
    //    ui_in[0]=HOST_CFG_EN, [1]=HOST_SCLK, [2]=HOST_MOSI, [3]=HOST_DATA_EN
    // -------------------------------------------------------------------------
    reg [3:0] host_s1;
    reg [3:0] host_s2;
    reg [3:0] host_s3;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            host_s1 <= 4'd0;
            host_s2 <= 4'd0;
            host_s3 <= 4'd0;
        end else begin
            host_s1 <= ui_in[3:0];
            host_s2 <= host_s1;
            host_s3 <= host_s2;
        end
    end

    wire cfg_en       = host_s2[0];
    wire sclk_rise    =  host_s2[1] & ~host_s3[1];
    wire sclk_fall    = ~host_s2[1] &  host_s3[1];
    wire mosi_s2      = host_s2[2];
    wire data_en      = host_s2[3];
    wire data_en_rise =  host_s2[3] & ~host_s3[3];

    // -------------------------------------------------------------------------
    // 2. 1,664-Bit Serial Configuration Shift Chain (208 bytes, LSB-first)
    //    Bit 0 shifted in first lands at cfg_chain[0]; bit 1663 at [1663].
    // -------------------------------------------------------------------------
    reg [1663:0] cfg_chain;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            cfg_chain <= 1664'd0;
        end else if (cfg_en && sclk_rise) begin
            cfg_chain <= {mosi_s2, cfg_chain[1663:1]};
        end
    end

    // -------------------------------------------------------------------------
    // 3. Three 4-Byte Synchronous FIFOs (Host TX, Host RX, Inter-Engine Token)
    // -------------------------------------------------------------------------
    wire [7:0] host_tx_dout;
    wire       host_tx_valid;
    wire       host_tx_full;
    wire [2:0] host_tx_count;

    wire [7:0] host_rx_dout;
    wire       host_rx_valid;
    wire       host_rx_full;
    wire [2:0] host_rx_count;

    wire [7:0] tok_dout;
    wire       tok_valid;
    wire       tok_full;
    wire [2:0] tok_count;

    // Host 2-Byte SPI Mode 0 Data Interface (active when data_en=1, cfg_en=0)
    //   Byte 0: Host sends cmd (bit0=WRITE_TX, bit1=READ_RX), reads status.
    //   Byte 1: Host sends tx_byte, reads popped rx_byte (updated on bit7 fall).
    reg [4:0] host_bit_cnt;
    reg [6:0] host_mosi_sr;
    reg [7:0] host_miso_sr;
    reg [7:0] host_cmd;
    reg       host_tx_push_r;
    reg [7:0] host_tx_din_r;
    reg       host_rx_pop_r;

    wire eng0_active;
    wire eng1_active;

    wire [7:0] status_byte = {
        host_rx_valid,
        !host_tx_full,
        tok_valid,
        eng1_active,
        eng0_active,
        host_rx_count
    };

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            host_bit_cnt   <= 5'd0;
            host_mosi_sr   <= 7'd0;
            host_miso_sr   <= 8'd0;
            host_cmd       <= 8'd0;
            host_tx_push_r <= 1'b0;
            host_tx_din_r  <= 8'd0;
            host_rx_pop_r  <= 1'b0;
        end else begin
            host_tx_push_r <= 1'b0;
            host_rx_pop_r  <= 1'b0;

            if (cfg_en || !data_en) begin
                host_bit_cnt <= 5'd0;
            end else if (data_en_rise) begin
                host_bit_cnt <= 5'd0;
                host_miso_sr <= status_byte;
            end else begin
                if (sclk_rise) begin
                    host_mosi_sr <= {host_mosi_sr[5:0], mosi_s2};
                    if (host_bit_cnt == 5'd7) begin
                        host_cmd     <= {host_mosi_sr[6:0], mosi_s2};
                        host_bit_cnt <= 5'd8;
                    end else if (host_bit_cnt == 5'd15) begin
                        if (host_cmd[0]) begin
                            host_tx_push_r <= 1'b1;
                            host_tx_din_r  <= {host_mosi_sr[6:0], mosi_s2};
                        end
                        host_bit_cnt <= 5'd16;
                    end else if (host_bit_cnt < 5'd16) begin
                        host_bit_cnt <= host_bit_cnt + 5'd1;
                    end
                end else if (sclk_fall) begin
                    if (host_bit_cnt == 5'd8) begin
                        host_miso_sr <= host_rx_dout;
                        if (host_cmd[1]) begin
                            host_rx_pop_r <= 1'b1;
                        end
                    end else if (host_bit_cnt != 5'd0 && host_bit_cnt < 5'd16) begin
                        host_miso_sr <= {host_miso_sr[6:0], 1'b0};
                    end
                end
            end
        end
    end

    // Engine interconnects
    wire       eng0_tx_pop, eng0_rx_push, eng0_tx_src_fifo, eng0_rx_dst_fifo;
    wire [7:0] eng0_rx_data;
    wire [2:0] eng0_out;
    wire [1:0] eng0_bidir_out, eng0_bidir_oe;

    wire       eng1_tx_pop, eng1_rx_push, eng1_tx_src_fifo, eng1_rx_dst_fifo;
    wire [7:0] eng1_rx_data;
    wire [2:0] eng1_out;
    wire [1:0] eng1_bidir_out, eng1_bidir_oe;

    // Arbitrate FIFO ports cleanly (Engine 0 has priority if both target same FIFO)
    wire host_tx_pop_w  = (eng0_tx_pop  && !eng0_tx_src_fifo) || (eng1_tx_pop  && !eng1_tx_src_fifo);
    wire host_rx_push_w = (eng0_rx_push && !eng0_rx_dst_fifo) || (eng1_rx_push && !eng1_rx_dst_fifo);
    wire [7:0] host_rx_din_w = (eng0_rx_push && !eng0_rx_dst_fifo) ? eng0_rx_data : eng1_rx_data;

    wire tok_pop_w      = (eng0_tx_pop  &&  eng0_tx_src_fifo) || (eng1_tx_pop  &&  eng1_tx_src_fifo);
    wire tok_push_w     = (eng0_rx_push &&  eng0_rx_dst_fifo) || (eng1_rx_push &&  eng1_rx_dst_fifo);
    wire [7:0] tok_din_w = (eng0_rx_push && eng0_rx_dst_fifo) ? eng0_rx_data : eng1_rx_data;

    sync_fifo u_host_tx_fifo (
        .clk   (clk),
        .rst_n (rst_n),
        .clear (cfg_en),
        .push  (host_tx_push_r),
        .din   (host_tx_din_r),
        .pop   (host_tx_pop_w),
        .dout  (host_tx_dout),
        .valid (host_tx_valid),
        .full  (host_tx_full),
        .count (host_tx_count)
    );

    sync_fifo u_host_rx_fifo (
        .clk   (clk),
        .rst_n (rst_n),
        .clear (cfg_en),
        .push  (host_rx_push_w),
        .din   (host_rx_din_w),
        .pop   (host_rx_pop_r),
        .dout  (host_rx_dout),
        .valid (host_rx_valid),
        .full  (host_rx_full),
        .count (host_rx_count)
    );

    sync_fifo u_token_fifo (
        .clk   (clk),
        .rst_n (rst_n),
        .clear (cfg_en),
        .push  (tok_push_w),
        .din   (tok_din_w),
        .pop   (tok_pop_w),
        .dout  (tok_dout),
        .valid (tok_valid),
        .full  (tok_full),
        .count (tok_count)
    );

    // -------------------------------------------------------------------------
    // 4. Dual Parallel Match-Action Wire Engines
    // -------------------------------------------------------------------------
    ma_engine u_eng0 (
        .clk         (clk),
        .rst_n       (rst_n),
        .cfg_hold    (cfg_en),
        .cfg_flat    (cfg_chain[831:0]),
        .ext_pins    ({uio_in[1:0], ui_in[5:4]}),
        .tx_valid    (eng0_tx_src_fifo ? tok_valid : host_tx_valid),
        .tx_data     (eng0_tx_src_fifo ? tok_dout  : host_tx_dout),
        .tx_pop      (eng0_tx_pop),
        .rx_push     (eng0_rx_push),
        .rx_data     (eng0_rx_data),
        .out_pins    (eng0_out),
        .bidir_out   (eng0_bidir_out),
        .bidir_oe    (eng0_bidir_oe),
        .active      (eng0_active),
        .tx_src_fifo (eng0_tx_src_fifo),
        .rx_dst_fifo (eng0_rx_dst_fifo)
    );

    ma_engine u_eng1 (
        .clk         (clk),
        .rst_n       (rst_n),
        .cfg_hold    (cfg_en),
        .cfg_flat    (cfg_chain[1663:832]),
        .ext_pins    ({uio_in[3:2], ui_in[7:6]}),
        .tx_valid    (eng1_tx_src_fifo ? tok_valid : host_tx_valid),
        .tx_data     (eng1_tx_src_fifo ? tok_dout  : host_tx_dout),
        .tx_pop      (eng1_tx_pop),
        .rx_push     (eng1_rx_push),
        .rx_data     (eng1_rx_data),
        .out_pins    (eng1_out),
        .bidir_out   (eng1_bidir_out),
        .bidir_oe    (eng1_bidir_oe),
        .active      (eng1_active),
        .tx_src_fifo (eng1_tx_src_fifo),
        .rx_dst_fifo (eng1_rx_dst_fifo)
    );

    // -------------------------------------------------------------------------
    // 5. Tiny Tapeout 24-Pin Output Mapping (matches info.yaml)
    // -------------------------------------------------------------------------
    assign uo_out = {
        host_rx_valid,
        host_miso_sr[7],
        eng1_out,
        eng0_out
    };

    assign uio_out = {
        eng1_active,
        eng0_active,
        tok_valid,
        !host_tx_full,
        eng1_bidir_out,
        eng0_bidir_out
    };

    assign uio_oe = {
        4'b1111,
        eng1_bidir_oe,
        eng0_bidir_oe
    };

    wire _unused = &{
        1'b0, ena, uio_in[7:4], host_s3[2], host_s3[0], host_cmd[7:2],
        host_tx_count, host_rx_full, tok_full, tok_count
    };
endmodule
