/*
 * Copyright (c) 2026 Shubham Gotawade
 * SPDX-License-Identifier: Apache-2.0
 *
 * Rulewire — 60 MHz PC-Less Parallel Match-Action Wire Fabric ASIC
 * (IHP 130nm CMOS5L, 8x4 tiles, 100% pure synchronous DFF).
 *
 * Architecture:
 *   - 4 parallel 16-rule x 58-bit Match-Action engines (64 parallel rules/cycle)
 *   - Hitless Per-Engine Partial Reconfiguration (SPI cmd 0x09 <target>):
 *       target 0: full 524 B chip load (legacy default on reset)
 *       target 1..4: 126 B ENG0..ENG3 live hot-swap (other 3 engines, FIFOs,
 *                    DPLLs, shared_flags, and pin_trace stay running at 60 MHz)
 *       target 5..6: 134 B ENG0+WC0 / ENG1+WC1 live hot-swap
 *   - 1-cycle masked byte/address matcher (byte_eq) per engine
 *   - 2 x 16-byte Host FIFOs (TX/RX) + 2 x 8-byte Token FIFOs (TOK0/TOK1)
 *   - 2 bidirectional wire_codec lanes (CRC-5/8/15/16/32, TX/RX bit-stuffing,
 *     NRZI/Manchester line coder, 16-bit fractional NCO, 8-bit edge-resync DPLL)
 *   - 4-bit shared Event/Flag bus for 1-cycle cross-engine synchronization
 *   - 64x16-bit 4-mode pin_trace analyzer (pins, OE, live Rule Profiler, telemetry)
 *   - Hardware Pin-Ownership OE mask + sticky oe_fault + unconditional OD interlock
 */

`default_nettype none

/* verilator lint_off DECLFILENAME */
// =============================================================================
// Formally Proved Partial Reconfiguration Isolation & Pad-Safety Guard
// =============================================================================
module reconfig_guard (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       cfg_en,
    input  wire [2:0] cfg_target,
    input  wire [7:0] raw_uio_oe,
    input  wire [7:0] pin_oe_mask,
    input  wire [2:0] eng0_raw_out,
    input  wire [2:0] eng1_raw_out,
    output wire       full_cfg,
    output wire       e0_cfg,
    output wire       e1_cfg,
    output wire       e2_cfg,
    output wire       e3_cfg,
    output wire       wc0_cfg_en,
    output wire       wc1_cfg_en,
    output wire [7:0] safe_uio_oe,
    output wire       oe_violation,
    output wire [2:0] eng0_final_out,
    output wire [2:0] eng1_final_out
);
    // Illegal target 3'd7 safely falls back to full-chip hold (3'd0).
    wire is_full = (cfg_target == 3'd0) || (cfg_target == 3'd7);

    assign full_cfg   = cfg_en && is_full;
    assign e0_cfg     = cfg_en && (is_full || (cfg_target == 3'd1) || (cfg_target == 3'd5));
    assign e1_cfg     = cfg_en && (is_full || (cfg_target == 3'd2) || (cfg_target == 3'd6));
    assign e2_cfg     = cfg_en && (is_full || (cfg_target == 3'd3));
    assign e3_cfg     = cfg_en && (is_full || (cfg_target == 3'd4));
    assign wc0_cfg_en = cfg_en && (is_full || (cfg_target == 3'd5));
    assign wc1_cfg_en = cfg_en && (is_full || (cfg_target == 3'd6));

    // Per-engine bidirectional OE isolation: halted slice is unconditionally Hi-Z.
    wire [7:0] active_mask  = {{2{!e3_cfg}}, {2{!e2_cfg}}, {2{!e1_cfg}}, {2{!e0_cfg}}};
    wire [7:0] gated_uio_oe = raw_uio_oe & active_mask;
    assign safe_uio_oe      = gated_uio_oe & pin_oe_mask;
    assign oe_violation     = |(gated_uio_oe & ~pin_oe_mask);

    // Glitch-free dedicated output hold during live per-engine partial reconfig.
    reg [2:0] eng0_out_hold;
    reg [2:0] eng1_out_hold;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            eng0_out_hold <= 3'd0;
            eng1_out_hold <= 3'd0;
        end else begin
            if (!e0_cfg) eng0_out_hold <= eng0_raw_out;
            if (!e1_cfg) eng1_out_hold <= eng1_raw_out;
        end
    end

    assign eng0_final_out = (e0_cfg && !full_cfg) ? eng0_out_hold : eng0_raw_out;
    assign eng1_final_out = (e1_cfg && !full_cfg) ? eng1_out_hold : eng1_raw_out;
endmodule

module tt_um_shubham_gotawade_proto (
    input  wire [7:0] ui_in,    // Dedicated inputs
    output wire [7:0] uo_out,   // Dedicated outputs
    input  wire [7:0] uio_in,   // IOs: Input path
    output wire [7:0] uio_out,  // IOs: Output path
    output wire [7:0] uio_oe,   // IOs: Enable path (active high: 0=input, 1=output)
    input  wire       ena,      // always 1 when the design is powered
    input  wire       clk,      // clock (60.0 MHz signed off all corners)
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
    // 2. Partitioned 4,192-Bit Serial Configuration Chain (524 B, LSB-first)
    //    [1007:0]    Engine 0 (126 B)
    //    [2015:1008] Engine 1 (126 B)
    //    [3023:2016] Engine 2 (126 B)
    //    [4031:3024] Engine 3 (126 B)
    //    [4095:4032] Wire Codec 0 (8 B)
    //    [4159:4096] Wire Codec 1 (8 B)
    //    [4191:4160] Global config: [4167:4160]=pin_oe_mask, [4169:4168]=trace_src,
    //                               [4170]=auto_trig_oe, [4171]=auto_trig_flag0
    // -------------------------------------------------------------------------
    reg [2:0]    cfg_target;
    reg [4191:0] cfg_chain;

    wire full_cfg, e0_cfg, e1_cfg, e2_cfg, e3_cfg, wc0_cfg_en, wc1_cfg_en;

    // On-chip 1024x16 SRAM Bitstream Vault DMA wires
    wire        dma_active;
    wire        dma_shift_en;
    wire [2:0]  dma_target;
    wire [15:0] dma_word;
    wire        vault_busy;
    wire        vault_dma_done;
    wire [7:0]  vault_rd_byte;
    wire [9:0]  vault_ptr_word;
    wire        vault_ptr_hi;

    wire        eff_cfg_en     = cfg_en || dma_active;
    wire [2:0]  eff_cfg_target = dma_active ? dma_target : cfg_target;

    wire e0_sin  = (cfg_target == 3'd1) ? mosi_s2 :
                   (cfg_target == 3'd5) ? cfg_chain[4032] : cfg_chain[1008];
    wire e1_sin  = (cfg_target == 3'd2) ? mosi_s2 :
                   (cfg_target == 3'd6) ? cfg_chain[4096] : cfg_chain[2016];
    wire e2_sin  = (cfg_target == 3'd3) ? mosi_s2 : cfg_chain[3024];
    wire e3_sin  = (cfg_target == 3'd4) ? mosi_s2 : cfg_chain[4032];
    wire wc0_sin = (cfg_target == 3'd5) ? mosi_s2 : cfg_chain[4096];
    wire wc1_sin = (cfg_target == 3'd6) ? mosi_s2 : cfg_chain[4160];

    wire [15:0] e0_dma_in  = (eff_cfg_target == 3'd1) ? dma_word :
                             (eff_cfg_target == 3'd5) ? cfg_chain[4047:4032] : cfg_chain[1023:1008];
    wire [15:0] e1_dma_in  = (eff_cfg_target == 3'd2) ? dma_word :
                             (eff_cfg_target == 3'd6) ? cfg_chain[4111:4096] : cfg_chain[2031:2016];
    wire [15:0] e2_dma_in  = (eff_cfg_target == 3'd3) ? dma_word : cfg_chain[3039:3024];
    wire [15:0] e3_dma_in  = (eff_cfg_target == 3'd4) ? dma_word : cfg_chain[4047:4032];
    wire [15:0] wc0_dma_in = (eff_cfg_target == 3'd5) ? dma_word : cfg_chain[4111:4096];
    wire [15:0] wc1_dma_in = (eff_cfg_target == 3'd6) ? dma_word : cfg_chain[4175:4160];

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            cfg_chain <= 4192'd0;
        end else if (dma_shift_en) begin
            if (e0_cfg)     cfg_chain[1007:0]    <= {e0_dma_in,  cfg_chain[1007:16]};
            if (e1_cfg)     cfg_chain[2015:1008] <= {e1_dma_in,  cfg_chain[2015:1024]};
            if (e2_cfg)     cfg_chain[3023:2016] <= {e2_dma_in,  cfg_chain[3023:2032]};
            if (e3_cfg)     cfg_chain[4031:3024] <= {e3_dma_in,  cfg_chain[4031:3040]};
            if (wc0_cfg_en) cfg_chain[4095:4032] <= {wc0_dma_in, cfg_chain[4095:4048]};
            if (wc1_cfg_en) cfg_chain[4159:4096] <= {wc1_dma_in, cfg_chain[4159:4112]};
            if (full_cfg)   cfg_chain[4191:4160] <= {dma_word,   cfg_chain[4191:4176]};
        end else if (sclk_rise && !dma_active) begin
            if (e0_cfg)     cfg_chain[1007:0]    <= {e0_sin,  cfg_chain[1007:1]};
            if (e1_cfg)     cfg_chain[2015:1008] <= {e1_sin,  cfg_chain[2015:1009]};
            if (e2_cfg)     cfg_chain[3023:2016] <= {e2_sin,  cfg_chain[3023:2017]};
            if (e3_cfg)     cfg_chain[4031:3024] <= {e3_sin,  cfg_chain[4031:3025]};
            if (wc0_cfg_en) cfg_chain[4095:4032] <= {wc0_sin, cfg_chain[4095:4033]};
            if (wc1_cfg_en) cfg_chain[4159:4096] <= {wc1_sin, cfg_chain[4159:4097]};
            if (full_cfg)   cfg_chain[4191:4160] <= {mosi_s2, cfg_chain[4191:4161]};
        end
    end

    wire [7:0] pin_oe_mask     = cfg_chain[4167:4160];
    wire [1:0] trace_src       = cfg_chain[4169:4168];
    wire       auto_trig_oe    = cfg_chain[4170];
    wire       auto_trig_flag0 = cfg_chain[4171];

    // -------------------------------------------------------------------------
    // 3. Synchronous FIFOs: 16-Byte Host TX/RX + 8-Byte Inter-Engine TOK0/TOK1
    // -------------------------------------------------------------------------
    wire [7:0] host_tx_dout, host_rx_dout, tok0_dout, tok1_dout;
    wire       host_tx_valid, host_tx_full;
    wire       host_rx_valid, host_rx_full;
    wire       tok0_valid,    tok0_full;
    wire       tok1_valid,    tok1_full;
    wire [4:0] host_tx_count, host_rx_count;
    wire [3:0] tok0_count, tok1_count;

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
    //   cmd 0x09: select hitless partial reconfig target (Byte 1[2:0]=0..6; MISO=prev)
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
    reg       vault_dma_start_r;
    reg [3:0] vault_dma_slot_r;
    reg [2:0] vault_dma_tgt_r;
    reg       vault_wr_en_r;
    reg [7:0] vault_wr_byte_r;
    reg       vault_addr_set_r;
    reg [7:0] vault_addr_arg_r;
    reg       vault_rd_pop_r;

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
            cfg_target      <= 3'd0;
            host_bit_cnt    <= 5'd0;
            host_mosi_sr    <= 7'd0;
            host_miso_sr    <= 8'd0;
            host_cmd        <= 8'd0;
            host_tx_push_r  <= 1'b0;
            host_tx_din_r   <= 8'd0;
            host_rx_pop_r   <= 1'b0;
            trace_rd_pop_r  <= 1'b0;
            trace_rearm_r   <= 1'b0;
            trace_sw_trig_r   <= 1'b0;
            oe_fault_clr_r    <= 1'b0;
            vault_dma_start_r <= 1'b0;
            vault_dma_slot_r  <= 4'd0;
            vault_dma_tgt_r   <= 3'd0;
            vault_wr_en_r     <= 1'b0;
            vault_wr_byte_r   <= 8'd0;
            vault_addr_set_r  <= 1'b0;
            vault_addr_arg_r  <= 8'd0;
            vault_rd_pop_r    <= 1'b0;
        end else begin
            host_tx_push_r    <= 1'b0;
            host_rx_pop_r     <= 1'b0;
            trace_rd_pop_r    <= 1'b0;
            trace_rearm_r     <= 1'b0;
            trace_sw_trig_r   <= 1'b0;
            oe_fault_clr_r    <= 1'b0;
            vault_dma_start_r <= 1'b0;
            vault_wr_en_r     <= 1'b0;
            vault_addr_set_r  <= 1'b0;
            vault_rd_pop_r    <= 1'b0;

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
                        end else if (host_cmd == 8'h09) begin
                            cfg_target <= ({host_mosi_sr[1:0], mosi_s2} == 3'd7)
                                          ? 3'd0 : {host_mosi_sr[1:0], mosi_s2};
                        end else if (host_cmd == 8'h0A) begin
                            vault_dma_start_r <= 1'b1;
                            vault_dma_slot_r  <= host_mosi_sr[6:3];
                            vault_dma_tgt_r   <= {host_mosi_sr[1:0], mosi_s2};
                        end else if (host_cmd == 8'h0B) begin
                            vault_wr_en_r     <= 1'b1;
                            vault_wr_byte_r   <= {host_mosi_sr[6:0], mosi_s2};
                        end else if (host_cmd == 8'h0C) begin
                            vault_addr_set_r  <= 1'b1;
                            vault_addr_arg_r  <= {host_mosi_sr[6:0], mosi_s2};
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
                        end else if (host_cmd == 8'h09) begin
                            host_miso_sr <= {5'd0, cfg_target};
                        end else if (host_cmd == 8'h0A) begin
                            host_miso_sr <= {vault_busy, vault_dma_done, 3'd0, dma_target};
                        end else if (host_cmd == 8'h0B) begin
                            host_miso_sr <= {vault_busy, vault_ptr_hi, vault_ptr_word[5:0]};
                        end else if (host_cmd == 8'h0C) begin
                            host_miso_sr <= {vault_busy, 3'd0, vault_ptr_word[9:6]};
                        end else if (host_cmd == 8'h0D) begin
                            host_miso_sr   <= vault_rd_byte;
                            vault_rd_pop_r <= 1'b1;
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
    wire       e0_tx_pop, e0_rx_push, e0_fset, e0_fclr, e0_ttrig, e0_beq;
    wire [1:0] e0_tx_sel, e0_rx_sel, e0_bout, e0_boe;
    wire [2:0] e0_out;
    wire [7:0] e0_rxd;
    wire [3:0] e0_s2, e0_s3, e0_dstate, e0_dwidx;
    wire       e0_wc_step, e0_wc_shout, e0_wc_rst, e0_wc_bin, e0_wc_sstrb, e0_wc_sbit;

    wire       e1_tx_pop, e1_rx_push, e1_fset, e1_fclr, e1_ttrig, e1_beq;
    wire [1:0] e1_tx_sel, e1_rx_sel, e1_bout, e1_boe;
    wire [2:0] e1_out;
    wire [7:0] e1_rxd;
    wire [3:0] e1_s2, e1_s3, e1_dstate, e1_dwidx;
    wire       e1_wc_step, e1_wc_shout, e1_wc_rst, e1_wc_bin, e1_wc_sstrb, e1_wc_sbit;

    wire       e2_tx_pop, e2_rx_push, e2_fset, e2_fclr, e2_ttrig, e2_beq;
    wire [1:0] e2_tx_sel, e2_rx_sel, e2_bout, e2_boe;
    wire [2:0] e2_out;
    wire [7:0] e2_rxd;
    wire [3:0] e2_s2, e2_s3, e2_dstate, e2_dwidx;
    wire       e2_wc_step, e2_wc_shout, e2_wc_rst, e2_wc_bin, e2_wc_sstrb, e2_wc_sbit;

    wire       e3_tx_pop, e3_rx_push, e3_fset, e3_fclr, e3_ttrig, e3_beq;
    wire [1:0] e3_tx_sel, e3_rx_sel, e3_bout, e3_boe;
    wire [2:0] e3_out;
    wire [7:0] e3_rxd;
    wire [3:0] e3_s2, e3_s3, e3_dstate, e3_dwidx;
    wire       e3_wc_step, e3_wc_shout, e3_wc_rst, e3_wc_bin, e3_wc_sstrb, e3_wc_sbit;

    // Shared 4-bit Event/Flag Register Update (per-engine clear on partial reconfig)
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            shared_flags <= 4'd0;
        end else if (full_cfg) begin
            shared_flags <= 4'd0;
        end else begin
            if (e0_cfg)           shared_flags[0] <= 1'b0;
            else if (e0_fset)     shared_flags[0] <= 1'b1;
            else if (e0_fclr)     shared_flags[0] <= 1'b0;
            if (e1_cfg)           shared_flags[1] <= 1'b0;
            else if (e1_fset)     shared_flags[1] <= 1'b1;
            else if (e1_fclr)     shared_flags[1] <= 1'b0;
            if (e2_cfg)           shared_flags[2] <= 1'b0;
            else if (e2_fset)     shared_flags[2] <= 1'b1;
            else if (e2_fclr)     shared_flags[2] <= 1'b0;
            if (e3_cfg)           shared_flags[3] <= 1'b0;
            else if (e3_fset)     shared_flags[3] <= 1'b1;
            else if (e3_fclr)     shared_flags[3] <= 1'b0;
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

    // FIFOs clear only on full-chip load (preserving live buffers during partial hot-swap)
    sync_fifo #(.DEPTH(16), .ADDR_W(4)) u_host_tx_fifo (
        .clk(clk), .rst_n(rst_n), .clear(full_cfg),
        .push(host_tx_push_r), .din(host_tx_din_r), .pop(host_tx_pop_w),
        .dout(host_tx_dout), .valid(host_tx_valid), .full(host_tx_full), .count(host_tx_count)
    );

    sync_fifo #(.DEPTH(16), .ADDR_W(4)) u_host_rx_fifo (
        .clk(clk), .rst_n(rst_n), .clear(full_cfg),
        .push(host_rx_push_w), .din(host_rx_din_w), .pop(host_rx_pop_r),
        .dout(host_rx_dout), .valid(host_rx_valid), .full(host_rx_full), .count(host_rx_count)
    );

    sync_fifo #(.DEPTH(8), .ADDR_W(3)) u_tok0_fifo (
        .clk(clk), .rst_n(rst_n), .clear(full_cfg),
        .push(tok0_push_w), .din(tok0_din_w), .pop(tok0_pop_w),
        .dout(tok0_dout), .valid(tok0_valid), .full(tok0_full), .count(tok0_count)
    );

    sync_fifo #(.DEPTH(8), .ADDR_W(3)) u_tok1_fifo (
        .clk(clk), .rst_n(rst_n), .clear(full_cfg),
        .push(tok1_push_w), .din(tok1_din_w), .pop(tok1_pop_w),
        .dout(tok1_dout), .valid(tok1_valid), .full(tok1_full), .count(tok1_count)
    );

    // -------------------------------------------------------------------------
    // 5. Two Bidirectional Wire Codec Lanes (attached to ENG0 & ENG1)
    // -------------------------------------------------------------------------
    wire [63:0] wc0_cfg = cfg_chain[4095:4032];
    wire [63:0] wc1_cfg = cfg_chain[4159:4096];

    wire       wc0_crc_out, wc0_crc_zero, wc0_crc_done, wc0_stuff_hit, wc0_stuff_val;
    wire       wc0_dpll_tick, wc0_rx_bit, wc0_rx_active;
    wire [2:0] wc0_wire_out;
    wire       wc0_en = wc0_cfg[43];

    wire_codec u_wc0 (
        .clk(clk), .rst_n(rst_n), .cfg_hold(wc0_cfg_en),
        .crc_poly(wc0_cfg[31:0]), .crc_wsel(wc0_cfg[34:32]),
        .crc_lsb(wc0_cfg[35]), .crc_init_ones(wc0_cfg[36]), .crc_xor_out(wc0_cfg[37]),
        .stuff_mode(wc0_cfg[39:38]), .line_mode(wc0_cfg[41:40]), .init_nrzi(wc0_cfg[42]),
        .rx_mode(wc0_cfg[45:44]), .rx_pin_sel(wc0_cfg[47:46]), .rate_cfg(wc0_cfg[63:48]),
        .ext_sync2(e0_s2), .ext_sync3(e0_s3),
        .crc_step(e0_wc_step), .crc_shift_out(e0_wc_shout), .crc_reset(e0_wc_rst),
        .bit_in(e0_wc_bin), .stuff_strobe(e0_wc_sstrb), .stuff_bit_in(e0_wc_sbit),
        .raw_out(e0_out),
        .crc_out_bit(wc0_crc_out), .crc_zero(wc0_crc_zero), .crc_done(wc0_crc_done),
        .stuff_hit(wc0_stuff_hit), .stuff_val(wc0_stuff_val),
        .dpll_tick(wc0_dpll_tick), .dpll_rx_bit(wc0_rx_bit), .rx_active(wc0_rx_active),
        .wire_out(wc0_wire_out)
    );

    wire       wc1_crc_out, wc1_crc_zero, wc1_crc_done, wc1_stuff_hit, wc1_stuff_val;
    wire       wc1_dpll_tick, wc1_rx_bit, wc1_rx_active;
    wire [2:0] wc1_wire_out;
    wire       wc1_en = wc1_cfg[43];

    wire_codec u_wc1 (
        .clk(clk), .rst_n(rst_n), .cfg_hold(wc1_cfg_en),
        .crc_poly(wc1_cfg[31:0]), .crc_wsel(wc1_cfg[34:32]),
        .crc_lsb(wc1_cfg[35]), .crc_init_ones(wc1_cfg[36]), .crc_xor_out(wc1_cfg[37]),
        .stuff_mode(wc1_cfg[39:38]), .line_mode(wc1_cfg[41:40]), .init_nrzi(wc1_cfg[42]),
        .rx_mode(wc1_cfg[45:44]), .rx_pin_sel(wc1_cfg[47:46]), .rate_cfg(wc1_cfg[63:48]),
        .ext_sync2(e1_s2), .ext_sync3(e1_s3),
        .crc_step(e1_wc_step), .crc_shift_out(e1_wc_shout), .crc_reset(e1_wc_rst),
        .bit_in(e1_wc_bin), .stuff_strobe(e1_wc_sstrb), .stuff_bit_in(e1_wc_sbit),
        .raw_out(e1_out),
        .crc_out_bit(wc1_crc_out), .crc_zero(wc1_crc_zero), .crc_done(wc1_crc_done),
        .stuff_hit(wc1_stuff_hit), .stuff_val(wc1_stuff_val),
        .dpll_tick(wc1_dpll_tick), .dpll_rx_bit(wc1_rx_bit), .rx_active(wc1_rx_active),
        .wire_out(wc1_wire_out)
    );

    // -------------------------------------------------------------------------
    // 6. Quad Parallel Match-Action Wire Engines
    // -------------------------------------------------------------------------
    ma_engine u_eng0 (
        .clk(clk), .rst_n(rst_n), .cfg_hold(e0_cfg),
        .cfg_flat(cfg_chain[1007:0]),
        .ext_pins({uio_in[1:0], ui_in[5:4]}),
        .shared_flags(shared_flags),
        .codec_stuff_hit(wc0_stuff_hit), .codec_crc_done(wc0_crc_done),
        .codec_crc_zero(wc0_crc_zero), .codec_crc_out_bit(wc0_crc_out),
        .codec_stuff_val(wc0_stuff_val),
        .codec_dpll_tick(wc0_dpll_tick), .codec_rx_bit(wc0_rx_bit),
        .codec_rx_en(wc0_en && wc0_rx_active),
        .tx_valid(e0_txv), .tx_data(e0_txd),
        .tx_pop(e0_tx_pop), .rx_push(e0_rx_push), .rx_data(e0_rxd),
        .out_pins(e0_out), .bidir_out(e0_bout), .bidir_oe(e0_boe),
        .active(eng0_active), .tx_src_sel(e0_tx_sel), .rx_dst_sel(e0_rx_sel),
        .flag_set(e0_fset), .flag_clr(e0_fclr), .trace_trig(e0_ttrig),
        .wc_crc_step(e0_wc_step), .wc_crc_shift_out(e0_wc_shout), .wc_crc_reset(e0_wc_rst),
        .wc_bit_in(e0_wc_bin), .wc_stuff_strobe(e0_wc_sstrb), .wc_stuff_bit_in(e0_wc_sbit),
        .sync2_out(e0_s2), .sync3_out(e0_s3),
        .dbg_state(e0_dstate), .dbg_win_idx(e0_dwidx), .byte_eq_out(e0_beq)
    );

    ma_engine u_eng1 (
        .clk(clk), .rst_n(rst_n), .cfg_hold(e1_cfg),
        .cfg_flat(cfg_chain[2015:1008]),
        .ext_pins({uio_in[3:2], ui_in[7:6]}),
        .shared_flags(shared_flags),
        .codec_stuff_hit(wc1_stuff_hit), .codec_crc_done(wc1_crc_done),
        .codec_crc_zero(wc1_crc_zero), .codec_crc_out_bit(wc1_crc_out),
        .codec_stuff_val(wc1_stuff_val),
        .codec_dpll_tick(wc1_dpll_tick), .codec_rx_bit(wc1_rx_bit),
        .codec_rx_en(wc1_en && wc1_rx_active),
        .tx_valid(e1_txv), .tx_data(e1_txd),
        .tx_pop(e1_tx_pop), .rx_push(e1_rx_push), .rx_data(e1_rxd),
        .out_pins(e1_out), .bidir_out(e1_bout), .bidir_oe(e1_boe),
        .active(eng1_active), .tx_src_sel(e1_tx_sel), .rx_dst_sel(e1_rx_sel),
        .flag_set(e1_fset), .flag_clr(e1_fclr), .trace_trig(e1_ttrig),
        .wc_crc_step(e1_wc_step), .wc_crc_shift_out(e1_wc_shout), .wc_crc_reset(e1_wc_rst),
        .wc_bit_in(e1_wc_bin), .wc_stuff_strobe(e1_wc_sstrb), .wc_stuff_bit_in(e1_wc_sbit),
        .sync2_out(e1_s2), .sync3_out(e1_s3),
        .dbg_state(e1_dstate), .dbg_win_idx(e1_dwidx), .byte_eq_out(e1_beq)
    );

    ma_engine u_eng2 (
        .clk(clk), .rst_n(rst_n), .cfg_hold(e2_cfg),
        .cfg_flat(cfg_chain[3023:2016]),
        .ext_pins({uio_in[5:4], ui_in[5:4]}),
        .shared_flags(shared_flags),
        .codec_stuff_hit(1'b0), .codec_crc_done(1'b0),
        .codec_crc_zero(1'b0), .codec_crc_out_bit(1'b0),
        .codec_stuff_val(1'b0),
        .codec_dpll_tick(1'b0), .codec_rx_bit(1'b0), .codec_rx_en(1'b0),
        .tx_valid(e2_txv), .tx_data(e2_txd),
        .tx_pop(e2_tx_pop), .rx_push(e2_rx_push), .rx_data(e2_rxd),
        .out_pins(e2_out), .bidir_out(e2_bout), .bidir_oe(e2_boe),
        .active(eng2_active), .tx_src_sel(e2_tx_sel), .rx_dst_sel(e2_rx_sel),
        .flag_set(e2_fset), .flag_clr(e2_fclr), .trace_trig(e2_ttrig),
        .wc_crc_step(e2_wc_step), .wc_crc_shift_out(e2_wc_shout), .wc_crc_reset(e2_wc_rst),
        .wc_bit_in(e2_wc_bin), .wc_stuff_strobe(e2_wc_sstrb), .wc_stuff_bit_in(e2_wc_sbit),
        .sync2_out(e2_s2), .sync3_out(e2_s3),
        .dbg_state(e2_dstate), .dbg_win_idx(e2_dwidx), .byte_eq_out(e2_beq)
    );

    ma_engine u_eng3 (
        .clk(clk), .rst_n(rst_n), .cfg_hold(e3_cfg),
        .cfg_flat(cfg_chain[4031:3024]),
        .ext_pins({uio_in[7:6], ui_in[7:6]}),
        .shared_flags(shared_flags),
        .codec_stuff_hit(1'b0), .codec_crc_done(1'b0),
        .codec_crc_zero(1'b0), .codec_crc_out_bit(1'b0),
        .codec_stuff_val(1'b0),
        .codec_dpll_tick(1'b0), .codec_rx_bit(1'b0), .codec_rx_en(1'b0),
        .tx_valid(e3_txv), .tx_data(e3_txd),
        .tx_pop(e3_tx_pop), .rx_push(e3_rx_push), .rx_data(e3_rxd),
        .out_pins(e3_out), .bidir_out(e3_bout), .bidir_oe(e3_boe),
        .active(eng3_active), .tx_src_sel(e3_tx_sel), .rx_dst_sel(e3_rx_sel),
        .flag_set(e3_fset), .flag_clr(e3_fclr), .trace_trig(e3_ttrig),
        .wc_crc_step(e3_wc_step), .wc_crc_shift_out(e3_wc_shout), .wc_crc_reset(e3_wc_rst),
        .wc_bit_in(e3_wc_bin), .wc_stuff_strobe(e3_wc_sstrb), .wc_stuff_bit_in(e3_wc_sbit),
        .sync2_out(e3_s2), .sync3_out(e3_s3),
        .dbg_state(e3_dstate), .dbg_win_idx(e3_dwidx), .byte_eq_out(e3_beq)
    );

    // -------------------------------------------------------------------------
    // 7. Formally Proved Partial Reconfig Isolation & 24-Pin Output Mapping
    // -------------------------------------------------------------------------
    wire [2:0] eng0_raw_out = wc0_en ? wc0_wire_out : e0_out;
    wire [2:0] eng1_raw_out = wc1_en ? wc1_wire_out : e1_out;
    wire [2:0] eng0_final_out, eng1_final_out;

    wire [7:0] raw_uio_oe   = {e3_boe, e2_boe, e1_boe, e0_boe};
    wire [7:0] raw_uio_out  = {e3_bout, e2_bout, e1_bout, e0_bout};
    wire [7:0] safe_uio_oe;
    wire       oe_violation;

    reconfig_guard u_reconfig_guard (
        .clk(clk), .rst_n(rst_n),
        .cfg_en(eff_cfg_en), .cfg_target(eff_cfg_target),
        .raw_uio_oe(raw_uio_oe), .pin_oe_mask(pin_oe_mask),
        .eng0_raw_out(eng0_raw_out), .eng1_raw_out(eng1_raw_out),
        .full_cfg(full_cfg),
        .e0_cfg(e0_cfg), .e1_cfg(e1_cfg), .e2_cfg(e2_cfg), .e3_cfg(e3_cfg),
        .wc0_cfg_en(wc0_cfg_en), .wc1_cfg_en(wc1_cfg_en),
        .safe_uio_oe(safe_uio_oe), .oe_violation(oe_violation),
        .eng0_final_out(eng0_final_out), .eng1_final_out(eng1_final_out)
    );

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            oe_fault <= 1'b0;
        end else if (full_cfg) begin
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
    // 8. 64x16-Bit 4-Mode Triggered Pin-Trace & Live Rule Profiler
    //    Remains armed across partial hot-swaps to capture live reconfig events!
    // -------------------------------------------------------------------------
    reg [15:0] trace_sample;
    always @(*) begin
        case (trace_src)
            2'd1:    trace_sample = {safe_uio_oe, eng1_final_out, eng0_final_out, ui_in[7:6]};
            2'd2:    trace_sample = {e1_dstate, e1_dwidx, e0_dstate, e0_dwidx};
            2'd3:    trace_sample = {oe_fault, shared_flags, wc0_crc_zero, wc0_stuff_hit, e0_beq,
                                     eng0_active, eng1_active, eng1_final_out, eng0_final_out};
            default: trace_sample = {uio_in[7:0], eng1_final_out, eng0_final_out, ui_in[5:4]};
        endcase
    end

    wire any_trace_trig = e0_ttrig || e1_ttrig || e2_ttrig || e3_ttrig ||
                          trace_sw_trig_r ||
                          (auto_trig_oe && oe_violation) ||
                          (auto_trig_flag0 && e0_fset);

    wire        trace_sram_men, trace_sram_wen, trace_sram_ren;
    wire [8:0]  trace_sram_addr;
    wire [15:0] trace_sram_din, trace_sram_dout;

    pin_trace u_pin_trace (
        .clk(clk), .rst_n(rst_n), .cfg_hold(full_cfg),
        .sample_in(trace_sample),
        .trig_in(any_trace_trig),
        .rearm(trace_rearm_r),
        .rd_pop(trace_rd_pop_r),
        .rd_byte(trace_rd_byte),
        .trig_ts(trace_trig_ts),
        .done(trace_done),
        .triggered(trace_triggered),
        .sram_men(trace_sram_men),
        .sram_wen(trace_sram_wen),
        .sram_ren(trace_sram_ren),
        .sram_addr(trace_sram_addr),
        .sram_din(trace_sram_din),
        .sram_dout(trace_sram_dout)
    );

    // -------------------------------------------------------------------------
    // 9. 1024x16 On-Chip Bitstream Vault + 1.05 us Sub-IFG DMA Engine
    // -------------------------------------------------------------------------
    wire        vault_sram_men, vault_sram_wen, vault_sram_ren;
    wire [9:0]  vault_sram_addr;
    wire [15:0] vault_sram_din, vault_sram_dout;

    sram_vault u_vault (
        .clk(clk), .rst_n(rst_n), .ext_cfg_en(cfg_en),
        .cmd_dma_start(vault_dma_start_r),
        .cmd_dma_slot(vault_dma_slot_r),
        .cmd_dma_target(vault_dma_tgt_r),
        .cmd_wr_en(vault_wr_en_r),
        .cmd_wr_byte(vault_wr_byte_r),
        .cmd_addr_set(vault_addr_set_r),
        .cmd_addr_arg(vault_addr_arg_r),
        .cmd_rd_pop(vault_rd_pop_r),
        .dma_active(dma_active),
        .dma_shift_en(dma_shift_en),
        .dma_target(dma_target),
        .dma_word(dma_word),
        .vault_busy(vault_busy),
        .dma_done_sticky(vault_dma_done),
        .rd_byte(vault_rd_byte),
        .ptr_word(vault_ptr_word),
        .ptr_hi(vault_ptr_hi),
        .sram_men(vault_sram_men),
        .sram_wen(vault_sram_wen),
        .sram_ren(vault_sram_ren),
        .sram_addr(vault_sram_addr),
        .sram_din(vault_sram_din),
        .sram_dout(vault_sram_dout)
    );

    // -------------------------------------------------------------------------
    // 10. Hardened IHP SG13CMOS5L SRAM Macros (Right-Hand Bay, Stacked X=1442.08)
    //     A_DLY MUST be tied to 1'b1; BIST pins tied low.
    // -------------------------------------------------------------------------
    RM_IHPSG13_1P_1024x16_c2_bm_bist u_sram_vault (
        .A_CLK(clk),
        .A_MEN(vault_sram_men),
        .A_WEN(vault_sram_wen),
        .A_REN(vault_sram_ren),
        .A_ADDR(vault_sram_addr),
        .A_DIN(vault_sram_din),
        .A_DLY(1'b1),
        .A_DOUT(vault_sram_dout),
        .A_BM(16'hFFFF),
        .A_BIST_CLK(1'b0),
        .A_BIST_EN(1'b0),
        .A_BIST_MEN(1'b0),
        .A_BIST_WEN(1'b0),
        .A_BIST_REN(1'b0),
        .A_BIST_ADDR(10'd0),
        .A_BIST_DIN(16'd0),
        .A_BIST_BM(16'd0)
    );

    RM_IHPSG13_1P_512x16_c2_bm_bist u_sram_trace (
        .A_CLK(clk),
        .A_MEN(trace_sram_men),
        .A_WEN(trace_sram_wen),
        .A_REN(trace_sram_ren),
        .A_ADDR(trace_sram_addr),
        .A_DIN(trace_sram_din),
        .A_DLY(1'b1),
        .A_DOUT(trace_sram_dout),
        .A_BM(16'hFFFF),
        .A_BIST_CLK(1'b0),
        .A_BIST_EN(1'b0),
        .A_BIST_MEN(1'b0),
        .A_BIST_WEN(1'b0),
        .A_BIST_REN(1'b0),
        .A_BIST_ADDR(9'd0),
        .A_BIST_DIN(16'd0),
        .A_BIST_BM(16'd0)
    );

    wire _unused = &{
        1'b0, ena, host_s3[2], host_s3[0],
        host_tx_count, host_rx_count, host_rx_full,
        tok0_count, tok0_full, tok1_count, tok1_full,
        cfg_chain[4191:4172],
        e2_out, e3_out,
        e2_s2, e2_s3, e2_dstate, e2_dwidx, e2_beq,
        e3_s2, e3_s3, e3_dstate, e3_dwidx, e3_beq,
        e1_beq,
        e2_wc_step, e2_wc_shout, e2_wc_rst, e2_wc_bin, e2_wc_sstrb, e2_wc_sbit,
        e3_wc_step, e3_wc_shout, e3_wc_rst, e3_wc_bin, e3_wc_sstrb, e3_wc_sbit,
        trace_triggered
    };
endmodule
