/*
 * Copyright (c) 2026 Shubham Gotawade
 * SPDX-License-Identifier: Apache-2.0
 *
 * 1024x16-bit (2 KB) On-Chip Bitstream Vault + 1.05 us Sub-IFG DMA Engine.
 *
 * Memory Map (16 slots x 64 words = 1,024 words = 2,048 bytes):
 *   - Slot s (0..15) starts at word address {s[3:0], 6'd0} = s * 64.
 *   - target 1..4 (126 B engine slice = 63 words): 1 slot  -> 63 cycles = 1.050 us @ 60 MHz
 *   - target 5..6 (134 B ENG+WC slice = 67 words): 2 slots -> 67 cycles = 1.117 us @ 60 MHz
 *   - target 0    (524 B full chip    = 262 words): 5 slots -> 262 cycles = 4.367 us @ 60 MHz
 *     (Slots 0, 5, 10 hold 3 complete 524 B full-chip images + Slot 15 holds 1 extra slice.)
 *
 * Host SPI Commands (all 2-byte Mode 0, data_en=1, cfg_en=0):
 *   - cmd 0x0A: DMA Hot-Swap  | MOSI Byte1 = {slot[3:0], 1'b0, target[2:0]}
 *   - cmd 0x0B: Vault Write   | MOSI Byte1 = data byte (auto-increment LSB-first -> 16-bit write)
 *   - cmd 0x0C: Vault Ptr Set | MOSI Byte1[7]=0 -> {arg[3:0], 6'd0}; [7]=1 -> intra-slot arg[5:0]
 *   - cmd 0x0D: Vault Read    | MISO Byte1 = prefetched byte at ptr (auto-increment verify)
 *
 * All SRAM inputs and outputs are fully registered. The 2-cycle read prefetch
 * (ST_DMA_PRE1/PRE2) runs BEFORE dma_active asserts, so reconfig_guard freezes
 * the target engine for EXACTLY 63 cycles (1.050 us) during a 126 B slice swap.
 */

`default_nettype none

module sram_vault (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        ext_cfg_en,

    // Host SPI control strobes (1-cycle pulses)
    input  wire        cmd_dma_start,
    input  wire [3:0]  cmd_dma_slot,
    input  wire [2:0]  cmd_dma_target,

    input  wire        cmd_wr_en,
    input  wire [7:0]  cmd_wr_byte,

    input  wire        cmd_addr_set,
    input  wire [7:0]  cmd_addr_arg,

    input  wire        cmd_rd_pop,

    // DMA interface to cfg_chain & reconfig_guard
    output wire        dma_active,
    output wire        dma_shift_en,
    output wire [2:0]  dma_target,
    output wire [15:0] dma_word,

    // Status & verify readback to host SPI
    output wire        vault_busy,
    output wire        dma_done_sticky,
    output wire [7:0]  rd_byte,
    output wire [9:0]  ptr_word,
    output wire        ptr_hi,

    // Registered single-port SRAM interface (RM_IHPSG13_1P_1024x16_c2_bm_bist)
    output wire        sram_men,
    output wire        sram_wen,
    output wire        sram_ren,
    output wire [9:0]  sram_addr,
    output wire [15:0] sram_din,
    input  wire [15:0] sram_dout
);
    localparam [2:0] ST_IDLE      = 3'd0;
    localparam [2:0] ST_DMA_PRE1  = 3'd1;
    localparam [2:0] ST_DMA_PRE2  = 3'd2;
    localparam [2:0] ST_DMA_SHIFT = 3'd3;
    localparam [2:0] ST_RD_WAIT   = 3'd4;
    localparam [2:0] ST_RD_LATCH  = 3'd5;

    reg [2:0]  state;

    // Host read/write pointer & staging
    reg [9:0]  ptr_word_r;
    reg        ptr_hi_r;
    reg [7:0]  wr_lo_r;
    reg [15:0] rd_word_r;

    // DMA state
    reg [2:0]  dma_target_r;
    reg [9:0]  dma_rd_addr;
    reg [8:0]  dma_rd_rem;
    reg [8:0]  dma_sh_rem;
    reg [15:0] dma_word_r;
    reg        dma_done_r;

    // Registered SRAM pins
    reg        sram_men_r;
    reg        sram_wen_r;
    reg        sram_ren_r;
    reg [9:0]  sram_addr_r;
    reg [15:0] sram_din_r;

    wire [2:0] eff_dma_tgt  = (cmd_dma_target == 3'd7) ? 3'd0 : cmd_dma_target;
    wire [8:0] eff_word_cnt = (eff_dma_tgt == 3'd0) ? 9'd262 :
                              ((eff_dma_tgt == 3'd5) || (eff_dma_tgt == 3'd6)) ? 9'd67 : 9'd63;
    wire [9:0] slot_base    = {cmd_dma_slot, 6'd0};
    wire [9:0] next_ptr_set = cmd_addr_arg[7] ? {ptr_word_r[9:6], cmd_addr_arg[5:0]}
                                              : {cmd_addr_arg[3:0], 6'd0};

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            state        <= ST_IDLE;
            ptr_word_r   <= 10'd0;
            ptr_hi_r     <= 1'b0;
            wr_lo_r      <= 8'd0;
            rd_word_r    <= 16'd0;
            dma_target_r <= 3'd0;
            dma_rd_addr  <= 10'd0;
            dma_rd_rem   <= 9'd0;
            dma_sh_rem   <= 9'd0;
            dma_word_r   <= 16'd0;
            dma_done_r   <= 1'b0;
            sram_men_r   <= 1'b0;
            sram_wen_r   <= 1'b0;
            sram_ren_r   <= 1'b0;
            sram_addr_r  <= 10'd0;
            sram_din_r   <= 16'd0;
        end else begin
            // Default: idle SRAM bus unless driven below
            sram_men_r <= 1'b0;
            sram_wen_r <= 1'b0;
            sram_ren_r <= 1'b0;

            case (state)
                ST_IDLE: begin
                    if (cmd_dma_start && !ext_cfg_en) begin
                        dma_target_r <= eff_dma_tgt;
                        dma_done_r   <= 1'b0;
                        // Issue read for word 0 (SRAM latches on next posedge)
                        sram_men_r   <= 1'b1;
                        sram_ren_r   <= 1'b1;
                        sram_addr_r  <= slot_base;
                        dma_rd_addr  <= slot_base + 10'd1;
                        dma_rd_rem   <= eff_word_cnt - 9'd1;
                        dma_sh_rem   <= eff_word_cnt;
                        state        <= ST_DMA_PRE1;
                    end else if (cmd_addr_set) begin
                        ptr_word_r  <= next_ptr_set;
                        ptr_hi_r    <= 1'b0;
                        // Prefetch word at new pointer for immediate 0x0D readback
                        sram_men_r  <= 1'b1;
                        sram_ren_r  <= 1'b1;
                        sram_addr_r <= next_ptr_set;
                        state       <= ST_RD_WAIT;
                    end else if (cmd_wr_en) begin
                        if (!ptr_hi_r) begin
                            wr_lo_r  <= cmd_wr_byte;
                            ptr_hi_r <= 1'b1;
                        end else begin
                            sram_men_r  <= 1'b1;
                            sram_wen_r  <= 1'b1;
                            sram_addr_r <= ptr_word_r;
                            sram_din_r  <= {cmd_wr_byte, wr_lo_r};
                            ptr_word_r  <= ptr_word_r + 10'd1;
                            ptr_hi_r    <= 1'b0;
                        end
                    end else if (cmd_rd_pop) begin
                        if (!ptr_hi_r) begin
                            ptr_hi_r <= 1'b1;
                        end else begin
                            ptr_word_r  <= ptr_word_r + 10'd1;
                            ptr_hi_r    <= 1'b0;
                            sram_men_r  <= 1'b1;
                            sram_ren_r  <= 1'b1;
                            sram_addr_r <= ptr_word_r + 10'd1;
                            state       <= ST_RD_WAIT;
                        end
                    end
                end

                ST_RD_WAIT: begin
                    // SRAM executes read on this posedge; A_DOUT valid after t_acc
                    state <= ST_RD_LATCH;
                end

                ST_RD_LATCH: begin
                    rd_word_r <= sram_dout;
                    state     <= ST_IDLE;
                end

                ST_DMA_PRE1: begin
                    // SRAM latches word 0 on this posedge; queue word 1
                    sram_men_r  <= 1'b1;
                    sram_ren_r  <= 1'b1;
                    sram_addr_r <= dma_rd_addr;
                    dma_rd_addr <= dma_rd_addr + 10'd1;
                    dma_rd_rem  <= dma_rd_rem - 9'd1;
                    state       <= ST_DMA_PRE2;
                end

                ST_DMA_PRE2: begin
                    // Capture word 0 into dma_word_r; queue word 2; enter active shift
                    dma_word_r  <= sram_dout;
                    sram_men_r  <= 1'b1;
                    sram_ren_r  <= 1'b1;
                    sram_addr_r <= dma_rd_addr;
                    dma_rd_addr <= dma_rd_addr + 10'd1;
                    dma_rd_rem  <= dma_rd_rem - 9'd1;
                    state       <= ST_DMA_SHIFT;
                end

                ST_DMA_SHIFT: begin
                    // Shift current dma_word_r into cfg_chain while capturing next word
                    dma_word_r <= sram_dout;
                    if (dma_rd_rem != 9'd0) begin
                        sram_men_r  <= 1'b1;
                        sram_ren_r  <= 1'b1;
                        sram_addr_r <= dma_rd_addr;
                        dma_rd_addr <= dma_rd_addr + 10'd1;
                        dma_rd_rem  <= dma_rd_rem - 9'd1;
                    end
                    if (dma_sh_rem == 9'd1) begin
                        dma_sh_rem <= 9'd0;
                        dma_done_r <= 1'b1;
                        state      <= ST_IDLE;
                    end else begin
                        dma_sh_rem <= dma_sh_rem - 9'd1;
                    end
                end

                default: begin
                    state <= ST_IDLE;
                end
            endcase
        end
    end

    assign dma_active      = (state == ST_DMA_SHIFT);
    assign dma_shift_en    = (state == ST_DMA_SHIFT);
    assign dma_target      = dma_target_r;
    assign dma_word        = dma_word_r;

    assign vault_busy      = (state == ST_DMA_PRE1) || (state == ST_DMA_PRE2) || (state == ST_DMA_SHIFT);
    assign dma_done_sticky = dma_done_r;
    assign rd_byte         = ptr_hi_r ? rd_word_r[15:8] : rd_word_r[7:0];
    assign ptr_word        = ptr_word_r;
    assign ptr_hi          = ptr_hi_r;

    assign sram_men        = sram_men_r;
    assign sram_wen        = sram_wen_r;
    assign sram_ren        = sram_ren_r;
    assign sram_addr       = sram_addr_r;
    assign sram_din        = sram_din_r;

    wire _unused = &{1'b0, cmd_addr_arg[6]};
endmodule
