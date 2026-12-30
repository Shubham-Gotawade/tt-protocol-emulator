/*
 * Copyright (c) 2026 Shubham Gotawade
 * SPDX-License-Identifier: Apache-2.0
 *
 * Top-level Tiny Tapeout wrapper for the Micro-P4 v1.0 Quad Parallel Match-Action
 * Reactive Wire Engine ASIC (IHP 130nm CMOS5L, 8x4 tiles, 60 MHz).
 *
 * Architecture:
 *   - 4 parallel 16-rule x 56-bit Match-Action engines (64 parallel rules/cycle)
 *   - 4 x 8-byte synchronous FIFOs (Host TX, Host RX, Token FIFO 0, Token FIFO 1)
 *   - 2 protocol-agnostic wire_codec lanes (CRC-5/8/15/16/32 + bit-stuffer + NRZI/Manchester)
 *   - 4-bit shared hardware Event/Flag bus for 1-cycle cross-engine synchronization
 *   - 64x16-bit triggered pin_trace logic analyzer + 16-bit cycle timestamp
 *   - Hardware Pin-Ownership OE mask + sticky oe_fault + unconditional open-drain interlock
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
    // 2. 3,968-Bit Serial Configuration Shift Chain (496 bytes, LSB-first)
    //    [959:0]     Engine 0 (120 B)
    //    [1919:960]  Engine 1 (120 B)
    //    [2879:1920] Engine 2 (120 B)
    //    [3839:2880] Engine 3 (120 B)
    //    [3887:3840] Wire Codec 0 (6 B)
    //    [3935:3888] Wire Codec 1 (6 B)
    //    [3967:3936] Global config: [3943:3936]=pin_oe_mask, [3945:3944]=trace_src
    // -------------------------------------------------------------------------
    reg [3967:0] cfg_chain;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            cfg_chain <= 3968'd0;
        end else if (cfg_en && sclk_rise) begin
            cfg_chain <= {mosi_s2, cfg_chain[3967:1]};
        end
    end

    wire [7:0] pin_oe_mask = cfg_chain[3943:3936];
    wire       trace_src   = cfg_chain[3944];

    // -------------------------------------------------------------------------
    // 3. Four 8-Byte Synchronous FIFOs (Host TX, Host RX, Token 0, Token 1)
    // -------------------------------------------------------------------------
    wire [7:0] host_tx_dout, host_rx_dout, tok0_dout, tok1_dout;
    wire       host_tx_valid, host_tx_full;
    wire       host_rx_valid, host_rx_full;
    wire       tok0_valid,    tok0_full;
    wire       tok1_valid,    tok1_full;
    wire [3:0] host_tx_count, host_rx_count, tok0_count, tok1_count;

    // Shared 4-bit Event/Flag Bus & Sticky Pin-Ownership Fault
    reg [3:0] shared_flags;
    reg       oe_fault;

    // Pin-Trace Analyzer Wires
    wire [7:0]  trace_rd_byte;
    wire [15:0] trace_trig_ts;
    wire        trace_done;
    wire        trace_triggered;

    // Engine Activity Wires
    wire eng0_active, eng1_active, eng2_active, eng3_active;

    // Host 2-Byte SPI Mode 0 Data/Control Interface (data_en=1, cfg_en=0)
    //   cmd 0x01: push Host TX (Byte 1)
    //   cmd 0x02: pop Host RX (returned on MISO Byte 1)
    //   cmd 0x03: push Host TX + pop Host RX
    //   cmd 0x04: read next pin_trace byte (auto-increment 0..127)
    //   cmd 0x05: read trace_trig_ts[7:0]
    //   cmd 0x06: read trace_trig_ts[15:8]
    //   cmd 0x07: re-arm pin_trace & clear sticky oe_fault
    //   cmd 0x08: software-trigger pin_trace
    reg [4:0] host_bit_cnt;
    reg [6:0] host_mosi_sr;
    reg [7:0] host_miso_sr;
    reg [7:0] host_cmd;
    reg       host_tx_push_r;
    reg [7:0] host_tx_din_r;
    reg       host_rx_pop_r;
    reg       trace_rd_pop_r;
    reg       trace_rearm_r;
    reg       trace_sw_trig_r;
    reg       oe_fault_clr_r;

    wire [7:0] status_byte = {
        oe_fault,
        trace_done,
        host_rx_valid,
        !host_tx_full,
        tok0_valid,
        tok1_valid,
        eng1_active | eng3_active,
        eng0_active | eng2_active
    };

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            host_bit_cnt    <= 5'd0;
            host_mosi_sr    <= 7'd0;
            host_miso_sr    <= 8'd0;
            host_cmd        <= 8'd0;
            host_tx_push_r  <= 1'b0;
            host_tx_din_r   <= 8'd0;
            host_rx_pop_r   <= 1'b0;
            trace_rd_pop_r  <= 1'b0;
            trace_rearm_r   <= 1'b0;
            trace_sw_trig_r <= 1'b0;
            oe_fault_clr_r  <= 1'b0;
        end else begin
            host_tx_push_r  <= 1'b0;
            host_rx_pop_r   <= 1'b0;
            trace_rd_pop_r  <= 1'b0;
            trace_rearm_r   <= 1'b0;
            trace_sw_trig_r <= 1'b0;
            oe_fault_clr_r  <= 1'b0;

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
                        if ((host_cmd[7:2] == 6'd0) && host_cmd[0]) begin
                            host_tx_push_r <= 1'b1;
                            host_tx_din_r  <= {host_mosi_sr[6:0], mosi_s2};
                        end
                        host_bit_cnt <= 5'd16;
                    end else if (host_bit_cnt < 5'd16) begin
                        host_bit_cnt <= host_bit_cnt + 5'd1;
                    end
                end else if (sclk_fall) begin
                    if (host_bit_cnt == 5'd8) begin
                        if (host_cmd == 8'h04) begin
                            host_miso_sr   <= trace_rd_byte;
                            trace_rd_pop_r <= 1'b1;
                        end else if (host_cmd == 8'h05) begin
                            host_miso_sr <= trace_trig_ts[7:0];
                        end else if (host_cmd == 8'h06) begin
                            host_miso_sr <= trace_trig_ts[15:8];
                        end else if (host_cmd == 8'h07) begin
                            host_miso_sr   <= status_byte;
                            trace_rearm_r  <= 1'b1;
                            oe_fault_clr_r <= 1'b1;
                        end else if (host_cmd == 8'h08) begin
                            host_miso_sr    <= status_byte;
                            trace_sw_trig_r <= 1'b1;
                        end else begin
                            host_miso_sr <= host_rx_dout;
                            if ((host_cmd[7:2] == 6'd0) && host_cmd[1]) begin
                                host_rx_pop_r <= 1'b1;
                            end
                        end
                    end else if (host_bit_cnt != 5'd0 && host_bit_cnt < 5'd16) begin
                        host_miso_sr <= {host_miso_sr[6:0], 1'b0};
                    end
                end
            end
        end
    end

    // -------------------------------------------------------------------------
    // 4. Engine Interconnects & Multi-Engine FIFO Arbitration
    // -------------------------------------------------------------------------
    wire       e0_tx_pop, e0_rx_push, e0_fset, e0_fclr, e0_ttrig;
    wire [1:0] e0_tx_sel, e0_rx_sel, e0_bout, e0_boe;
    wire [2:0] e0_out;
    wire [7:0] e0_rxd;
    wire       e0_wc_step, e0_wc_shout, e0_wc_rst, e0_wc_bin, e0_wc_sstrb, e0_wc_sbit;

    wire       e1_tx_pop, e1_rx_push, e1_fset, e1_fclr, e1_ttrig;
    wire [1:0] e1_tx_sel, e1_rx_sel, e1_bout, e1_boe;
    wire [2:0] e1_out;
    wire [7:0] e1_rxd;
    wire       e1_wc_step, e1_wc_shout, e1_wc_rst, e1_wc_bin, e1_wc_sstrb, e1_wc_sbit;

    wire       e2_tx_pop, e2_rx_push, e2_fset, e2_fclr, e2_ttrig;
    wire [1:0] e2_tx_sel, e2_rx_sel, e2_bout, e2_boe;
    wire [2:0] e2_out;
    wire [7:0] e2_rxd;
    wire       e2_wc_step, e2_wc_shout, e2_wc_rst, e2_wc_bin, e2_wc_sstrb, e2_wc_sbit;

    wire       e3_tx_pop, e3_rx_push, e3_fset, e3_fclr, e3_ttrig;
    wire [1:0] e3_tx_sel, e3_rx_sel, e3_bout, e3_boe;
    wire [2:0] e3_out;
    wire [7:0] e3_rxd;
    wire       e3_wc_step, e3_wc_shout, e3_wc_rst, e3_wc_bin, e3_wc_sstrb, e3_wc_sbit;

    // Shared 4-bit Event/Flag Register Update (1-cycle engine-to-engine sync)
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            shared_flags <= 4'd0;
        end else if (cfg_en) begin
            shared_flags <= 4'd0;
        end else begin
            if (e0_fset)      shared_flags[0] <= 1'b1;
            else if (e0_fclr) shared_flags[0] <= 1'b0;
            if (e1_fset)      shared_flags[1] <= 1'b1;
            else if (e1_fclr) shared_flags[1] <= 1'b0;
            if (e2_fset)      shared_flags[2] <= 1'b1;
            else if (e2_fclr) shared_flags[2] <= 1'b0;
            if (e3_fset)      shared_flags[3] <= 1'b1;
            else if (e3_fclr) shared_flags[3] <= 1'b0;
        end
    end

    // FIFO source muxes (0/3=host_tx, 1=tok0, 2=tok1)
    wire       e0_txv = (e0_tx_sel == 2'd1) ? tok0_valid : (e0_tx_sel == 2'd2) ? tok1_valid : host_tx_valid;
    wire [7:0] e0_txd = (e0_tx_sel == 2'd1) ? tok0_dout  : (e0_tx_sel == 2'd2) ? tok1_dout  : host_tx_dout;
    wire       e1_txv = (e1_tx_sel == 2'd1) ? tok0_valid : (e1_tx_sel == 2'd2) ? tok1_valid : host_tx_valid;
    wire [7:0] e1_txd = (e1_tx_sel == 2'd1) ? tok0_dout  : (e1_tx_sel == 2'd2) ? tok1_dout  : host_tx_dout;
    wire       e2_txv = (e2_tx_sel == 2'd1) ? tok0_valid : (e2_tx_sel == 2'd2) ? tok1_valid : host_tx_valid;
    wire [7:0] e2_txd = (e2_tx_sel == 2'd1) ? tok0_dout  : (e2_tx_sel == 2'd2) ? tok1_dout  : host_tx_dout;
    wire       e3_txv = (e3_tx_sel == 2'd1) ? tok0_valid : (e3_tx_sel == 2'd2) ? tok1_valid : host_tx_valid;
    wire [7:0] e3_txd = (e3_tx_sel == 2'd1) ? tok0_dout  : (e3_tx_sel == 2'd2) ? tok1_dout  : host_tx_dout;

    wire e0_pop_htx = e0_tx_pop && (e0_tx_sel == 2'd0 || e0_tx_sel == 2'd3);
    wire e1_pop_htx = e1_tx_pop && (e1_tx_sel == 2'd0 || e1_tx_sel == 2'd3);
    wire e2_pop_htx = e2_tx_pop && (e2_tx_sel == 2'd0 || e2_tx_sel == 2'd3);
    wire e3_pop_htx = e3_tx_pop && (e3_tx_sel == 2'd0 || e3_tx_sel == 2'd3);
    wire host_tx_pop_w = e0_pop_htx || e1_pop_htx || e2_pop_htx || e3_pop_htx;

    wire tok0_pop_w = (e0_tx_pop && e0_tx_sel == 2'd1) || (e1_tx_pop && e1_tx_sel == 2'd1) ||
                      (e2_tx_pop && e2_tx_sel == 2'd1) || (e3_tx_pop && e3_tx_sel == 2'd1);
    wire tok1_pop_w = (e0_tx_pop && e0_tx_sel == 2'd2) || (e1_tx_pop && e1_tx_sel == 2'd2) ||
                      (e2_tx_pop && e2_tx_sel == 2'd2) || (e3_tx_pop && e3_tx_sel == 2'd2);

    wire e0_psh_hrx = e0_rx_push && (e0_rx_sel == 2'd0 || e0_rx_sel == 2'd3);
    wire e1_psh_hrx = e1_rx_push && (e1_rx_sel == 2'd0 || e1_rx_sel == 2'd3);
    wire e2_psh_hrx = e2_rx_push && (e2_rx_sel == 2'd0 || e2_rx_sel == 2'd3);
    wire e3_psh_hrx = e3_rx_push && (e3_rx_sel == 2'd0 || e3_rx_sel == 2'd3);
    wire host_rx_push_w = e0_psh_hrx || e1_psh_hrx || e2_psh_hrx || e3_psh_hrx;
    wire [7:0] host_rx_din_w = e0_psh_hrx ? e0_rxd : e1_psh_hrx ? e1_rxd : e2_psh_hrx ? e2_rxd : e3_rxd;

    wire e0_psh_t0 = e0_rx_push && (e0_rx_sel == 2'd1);
    wire e1_psh_t0 = e1_rx_push && (e1_rx_sel == 2'd1);
    wire e2_psh_t0 = e2_rx_push && (e2_rx_sel == 2'd1);
    wire e3_psh_t0 = e3_rx_push && (e3_rx_sel == 2'd1);
    wire tok0_push_w = e0_psh_t0 || e1_psh_t0 || e2_psh_t0 || e3_psh_t0;
    wire [7:0] tok0_din_w = e0_psh_t0 ? e0_rxd : e1_psh_t0 ? e1_rxd : e2_psh_t0 ? e2_rxd : e3_rxd;

    wire e0_psh_t1 = e0_rx_push && (e0_rx_sel == 2'd2);
    wire e1_psh_t1 = e1_rx_push && (e1_rx_sel == 2'd2);
    wire e2_psh_t1 = e2_rx_push && (e2_rx_sel == 2'd2);
    wire e3_psh_t1 = e3_rx_push && (e3_rx_sel == 2'd2);
    wire tok1_push_w = e0_psh_t1 || e1_psh_t1 || e2_psh_t1 || e3_psh_t1;
    wire [7:0] tok1_din_w = e0_psh_t1 ? e0_rxd : e1_psh_t1 ? e1_rxd : e2_psh_t1 ? e2_rxd : e3_rxd;

    sync_fifo #(.DEPTH(8), .ADDR_W(3)) u_host_tx_fifo (
        .clk(clk), .rst_n(rst_n), .clear(cfg_en),
        .push(host_tx_push_r), .din(host_tx_din_r), .pop(host_tx_pop_w),
        .dout(host_tx_dout), .valid(host_tx_valid), .full(host_tx_full), .count(host_tx_count)
    );

    sync_fifo #(.DEPTH(8), .ADDR_W(3)) u_host_rx_fifo (
        .clk(clk), .rst_n(rst_n), .clear(cfg_en),
        .push(host_rx_push_w), .din(host_rx_din_w), .pop(host_rx_pop_r),
        .dout(host_rx_dout), .valid(host_rx_valid), .full(host_rx_full), .count(host_rx_count)
    );

    sync_fifo #(.DEPTH(8), .ADDR_W(3)) u_tok0_fifo (
        .clk(clk), .rst_n(rst_n), .clear(cfg_en),
        .push(tok0_push_w), .din(tok0_din_w), .pop(tok0_pop_w),
        .dout(tok0_dout), .valid(tok0_valid), .full(tok0_full), .count(tok0_count)
    );

    sync_fifo #(.DEPTH(8), .ADDR_W(3)) u_tok1_fifo (
        .clk(clk), .rst_n(rst_n), .clear(cfg_en),
        .push(tok1_push_w), .din(tok1_din_w), .pop(tok1_pop_w),
        .dout(tok1_dout), .valid(tok1_valid), .full(tok1_full), .count(tok1_count)
    );

    // -------------------------------------------------------------------------
    // 5. Two Protocol-Agnostic Wire Codec Lanes (attached to ENG0 & ENG1)
    // -------------------------------------------------------------------------
    wire [47:0] wc0_cfg = cfg_chain[3887:3840];
    wire [47:0] wc1_cfg = cfg_chain[3935:3888];

    wire       wc0_crc_out, wc0_crc_zero, wc0_crc_done, wc0_stuff_hit, wc0_stuff_val;
    wire [2:0] wc0_wire_out;
    wire       wc0_en = wc0_cfg[43];

    wire_codec u_wc0 (
        .clk(clk), .rst_n(rst_n), .cfg_hold(cfg_en),
        .crc_poly(wc0_cfg[31:0]), .crc_wsel(wc0_cfg[34:32]),
        .crc_lsb(wc0_cfg[35]), .crc_init_ones(wc0_cfg[36]), .crc_xor_out(wc0_cfg[37]),
        .stuff_mode(wc0_cfg[39:38]), .line_mode(wc0_cfg[41:40]), .init_nrzi(wc0_cfg[42]),
        .crc_step(e0_wc_step), .crc_shift_out(e0_wc_shout), .crc_reset(e0_wc_rst),
        .bit_in(e0_wc_bin), .stuff_strobe(e0_wc_sstrb), .stuff_bit_in(e0_wc_sbit),
        .raw_out(e0_out),
        .crc_out_bit(wc0_crc_out), .crc_zero(wc0_crc_zero), .crc_done(wc0_crc_done),
        .stuff_hit(wc0_stuff_hit), .stuff_val(wc0_stuff_val), .wire_out(wc0_wire_out)
    );

    wire       wc1_crc_out, wc1_crc_zero, wc1_crc_done, wc1_stuff_hit, wc1_stuff_val;
    wire [2:0] wc1_wire_out;
    wire       wc1_en = wc1_cfg[43];

    wire_codec u_wc1 (
        .clk(clk), .rst_n(rst_n), .cfg_hold(cfg_en),
        .crc_poly(wc1_cfg[31:0]), .crc_wsel(wc1_cfg[34:32]),
        .crc_lsb(wc1_cfg[35]), .crc_init_ones(wc1_cfg[36]), .crc_xor_out(wc1_cfg[37]),
        .stuff_mode(wc1_cfg[39:38]), .line_mode(wc1_cfg[41:40]), .init_nrzi(wc1_cfg[42]),
        .crc_step(e1_wc_step), .crc_shift_out(e1_wc_shout), .crc_reset(e1_wc_rst),
        .bit_in(e1_wc_bin), .stuff_strobe(e1_wc_sstrb), .stuff_bit_in(e1_wc_sbit),
        .raw_out(e1_out),
        .crc_out_bit(wc1_crc_out), .crc_zero(wc1_crc_zero), .crc_done(wc1_crc_done),
        .stuff_hit(wc1_stuff_hit), .stuff_val(wc1_stuff_val), .wire_out(wc1_wire_out)
    );

    // -------------------------------------------------------------------------
    // 6. Quad Parallel Match-Action Wire Engines
    // -------------------------------------------------------------------------
    ma_engine u_eng0 (
        .clk(clk), .rst_n(rst_n), .cfg_hold(cfg_en),
        .cfg_flat(cfg_chain[959:0]),
        .ext_pins({uio_in[1:0], ui_in[5:4]}),
        .shared_flags(shared_flags),
        .codec_stuff_hit(wc0_stuff_hit), .codec_crc_done(wc0_crc_done),
        .codec_crc_zero(wc0_crc_zero), .codec_crc_out_bit(wc0_crc_out),
        .codec_stuff_val(wc0_stuff_val),
        .tx_valid(e0_txv), .tx_data(e0_txd),
        .tx_pop(e0_tx_pop), .rx_push(e0_rx_push), .rx_data(e0_rxd),
        .out_pins(e0_out), .bidir_out(e0_bout), .bidir_oe(e0_boe),
        .active(eng0_active), .tx_src_sel(e0_tx_sel), .rx_dst_sel(e0_rx_sel),
        .flag_set(e0_fset), .flag_clr(e0_fclr), .trace_trig(e0_ttrig),
        .wc_crc_step(e0_wc_step), .wc_crc_shift_out(e0_wc_shout), .wc_crc_reset(e0_wc_rst),
        .wc_bit_in(e0_wc_bin), .wc_stuff_strobe(e0_wc_sstrb), .wc_stuff_bit_in(e0_wc_sbit)
    );

    ma_engine u_eng1 (
        .clk(clk), .rst_n(rst_n), .cfg_hold(cfg_en),
        .cfg_flat(cfg_chain[1919:960]),
        .ext_pins({uio_in[3:2], ui_in[7:6]}),
        .shared_flags(shared_flags),
        .codec_stuff_hit(wc1_stuff_hit), .codec_crc_done(wc1_crc_done),
        .codec_crc_zero(wc1_crc_zero), .codec_crc_out_bit(wc1_crc_out),
        .codec_stuff_val(wc1_stuff_val),
        .tx_valid(e1_txv), .tx_data(e1_txd),
        .tx_pop(e1_tx_pop), .rx_push(e1_rx_push), .rx_data(e1_rxd),
        .out_pins(e1_out), .bidir_out(e1_bout), .bidir_oe(e1_boe),
        .active(eng1_active), .tx_src_sel(e1_tx_sel), .rx_dst_sel(e1_rx_sel),
        .flag_set(e1_fset), .flag_clr(e1_fclr), .trace_trig(e1_ttrig),
        .wc_crc_step(e1_wc_step), .wc_crc_shift_out(e1_wc_shout), .wc_crc_reset(e1_wc_rst),
        .wc_bit_in(e1_wc_bin), .wc_stuff_strobe(e1_wc_sstrb), .wc_stuff_bit_in(e1_wc_sbit)
    );

    ma_engine u_eng2 (
        .clk(clk), .rst_n(rst_n), .cfg_hold(cfg_en),
        .cfg_flat(cfg_chain[2879:1920]),
        .ext_pins({uio_in[5:4], ui_in[5:4]}),
        .shared_flags(shared_flags),
        .codec_stuff_hit(1'b0), .codec_crc_done(1'b0),
        .codec_crc_zero(1'b0), .codec_crc_out_bit(1'b0),
        .codec_stuff_val(1'b0),
        .tx_valid(e2_txv), .tx_data(e2_txd),
        .tx_pop(e2_tx_pop), .rx_push(e2_rx_push), .rx_data(e2_rxd),
        .out_pins(e2_out), .bidir_out(e2_bout), .bidir_oe(e2_boe),
        .active(eng2_active), .tx_src_sel(e2_tx_sel), .rx_dst_sel(e2_rx_sel),
        .flag_set(e2_fset), .flag_clr(e2_fclr), .trace_trig(e2_ttrig),
        .wc_crc_step(e2_wc_step), .wc_crc_shift_out(e2_wc_shout), .wc_crc_reset(e2_wc_rst),
        .wc_bit_in(e2_wc_bin), .wc_stuff_strobe(e2_wc_sstrb), .wc_stuff_bit_in(e2_wc_sbit)
    );

    ma_engine u_eng3 (
        .clk(clk), .rst_n(rst_n), .cfg_hold(cfg_en),
        .cfg_flat(cfg_chain[3839:2880]),
        .ext_pins({uio_in[7:6], ui_in[7:6]}),
        .shared_flags(shared_flags),
        .codec_stuff_hit(1'b0), .codec_crc_done(1'b0),
        .codec_crc_zero(1'b0), .codec_crc_out_bit(1'b0),
        .codec_stuff_val(1'b0),
        .tx_valid(e3_txv), .tx_data(e3_txd),
        .tx_pop(e3_tx_pop), .rx_push(e3_rx_push), .rx_data(e3_rxd),
        .out_pins(e3_out), .bidir_out(e3_bout), .bidir_oe(e3_boe),
        .active(eng3_active), .tx_src_sel(e3_tx_sel), .rx_dst_sel(e3_rx_sel),
        .flag_set(e3_fset), .flag_clr(e3_fclr), .trace_trig(e3_ttrig),
        .wc_crc_step(e3_wc_step), .wc_crc_shift_out(e3_wc_shout), .wc_crc_reset(e3_wc_rst),
        .wc_bit_in(e3_wc_bin), .wc_stuff_strobe(e3_wc_sstrb), .wc_stuff_bit_in(e3_wc_sbit)
    );

    // -------------------------------------------------------------------------
    // 7. Hardware Pin-Ownership Guard & 24-Pin Output Mapping
    // -------------------------------------------------------------------------
    wire [2:0] eng0_final_out = wc0_en ? wc0_wire_out : e0_out;
    wire [2:0] eng1_final_out = wc1_en ? wc1_wire_out : e1_out;

    wire [7:0] raw_uio_oe   = {e3_boe, e2_boe, e1_boe, e0_boe};
    wire [7:0] raw_uio_out  = {e3_bout, e2_bout, e1_bout, e0_bout};
    wire [7:0] safe_uio_oe  = cfg_en ? 8'd0 : (raw_uio_oe & pin_oe_mask);
    wire       oe_violation = (!cfg_en) && (|(raw_uio_oe & ~pin_oe_mask));

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            oe_fault <= 1'b0;
        end else if (cfg_en) begin
            oe_fault <= 1'b0;
        end else if (oe_fault_clr_r) begin
            oe_fault <= 1'b0;
        end else if (oe_violation) begin
            oe_fault <= 1'b1;
        end
    end

    assign uo_out = {
        host_rx_valid,
        host_miso_sr[7],
        eng1_final_out,
        eng0_final_out
    };
    assign uio_out = raw_uio_out;
    assign uio_oe  = safe_uio_oe;

    // -------------------------------------------------------------------------
    // 8. 64x16-Bit Triggered Pin-Trace Logic Analyzer
    // -------------------------------------------------------------------------
    wire [15:0] trace_sample = trace_src
        ? {safe_uio_oe, eng1_final_out, eng0_final_out, ui_in[7:6]}
        : {uio_in[7:0], eng1_final_out, eng0_final_out, ui_in[5:4]};
    wire any_trace_trig = e0_ttrig || e1_ttrig || e2_ttrig || e3_ttrig || trace_sw_trig_r;

    pin_trace u_pin_trace (
        .clk(clk), .rst_n(rst_n), .cfg_hold(cfg_en),
        .sample_in(trace_sample),
        .trig_in(any_trace_trig),
        .rearm(trace_rearm_r),
        .rd_pop(trace_rd_pop_r),
        .rd_byte(trace_rd_byte),
        .trig_ts(trace_trig_ts),
        .done(trace_done),
        .triggered(trace_triggered)
    );

    wire _unused = &{
        1'b0, ena, host_s3[2], host_s3[0],
        host_tx_count, host_rx_count, host_rx_full,
        tok0_count, tok0_full, tok1_count, tok1_full,
        wc0_cfg[47:44], wc1_cfg[47:44], cfg_chain[3967:3945],
        e2_out, e3_out,
        e2_wc_step, e2_wc_shout, e2_wc_rst, e2_wc_bin, e2_wc_sstrb, e2_wc_sbit,
        e3_wc_step, e3_wc_shout, e3_wc_rst, e3_wc_bin, e3_wc_sstrb, e3_wc_sbit,
        trace_triggered
    };
endmodule
