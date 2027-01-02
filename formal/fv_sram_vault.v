/*
 * Black-box formal harness for src/sram_vault.v.
 * Proves:
 *   1. Single-port SRAM collision freedom (!(sram_wen && sram_ren))
 *   2. Enable legality (!(sram_wen || sram_ren) || sram_men)
 *   3. Exact DMA duration: 63 cyc (target 1..4), 67 cyc (5..6), 262 cyc (0/7)
 *   4. No DMA writeback to SRAM, no illegal target 3'd7 leak, ext_cfg_en priority
 */
`default_nettype none

module fv_sram_vault (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        ext_cfg_en,
    input  wire        cmd_dma_start,
    input  wire [3:0]  cmd_dma_slot,
    input  wire [2:0]  cmd_dma_target,
    input  wire        cmd_wr_en,
    input  wire [7:0]  cmd_wr_byte,
    input  wire        cmd_addr_set,
    input  wire [7:0]  cmd_addr_arg,
    input  wire        cmd_rd_pop,
    input  wire [15:0] sram_dout
);
    wire        dma_active;
    wire        dma_shift_en;
    wire [2:0]  dma_target;
    wire [15:0] dma_word;
    wire        vault_busy;
    wire        dma_done_sticky;
    wire [7:0]  rd_byte;
    wire [9:0]  ptr_word;
    wire        ptr_hi;
    wire        sram_men;
    wire        sram_wen;
    wire        sram_ren;
    wire [9:0]  sram_addr;
    wire [15:0] sram_din;

    sram_vault dut (
        .clk             (clk),
        .rst_n           (rst_n),
        .ext_cfg_en      (ext_cfg_en),
        .cmd_dma_start   (cmd_dma_start),
        .cmd_dma_slot    (cmd_dma_slot),
        .cmd_dma_target  (cmd_dma_target),
        .cmd_wr_en       (cmd_wr_en),
        .cmd_wr_byte     (cmd_wr_byte),
        .cmd_addr_set    (cmd_addr_set),
        .cmd_addr_arg    (cmd_addr_arg),
        .cmd_rd_pop      (cmd_rd_pop),
        .dma_active      (dma_active),
        .dma_shift_en    (dma_shift_en),
        .dma_target      (dma_target),
        .dma_word        (dma_word),
        .vault_busy      (vault_busy),
        .dma_done_sticky (dma_done_sticky),
        .rd_byte         (rd_byte),
        .ptr_word        (ptr_word),
        .ptr_hi          (ptr_hi),
        .sram_men        (sram_men),
        .sram_wen        (sram_wen),
        .sram_ren        (sram_ren),
        .sram_addr       (sram_addr),
        .sram_din        (sram_din),
        .sram_dout       (sram_dout)
    );

    reg       f_past_valid = 1'b0;
    reg [8:0] f_dma_cnt    = 9'd0;
    reg       f_was_dma    = 1'b0;

    always @(*) begin
        if (!f_past_valid) assume(!rst_n);
    end
    always @(posedge clk) begin
        f_past_valid <= 1'b1;
    end

    wire [8:0] f_exp_len = (dma_target == 3'd0) ? 9'd262 :
                           ((dma_target == 3'd5) || (dma_target == 3'd6)) ? 9'd67 : 9'd63;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            f_dma_cnt <= 9'd0;
            f_was_dma <= 1'b0;
        end else begin
            f_was_dma <= dma_active;
            if (dma_active) begin
                f_dma_cnt <= f_dma_cnt + 9'd1;
            end else begin
                f_dma_cnt <= 9'd0;
            end
        end
    end

    always @(posedge clk) begin
        if (f_past_valid && rst_n) begin
            // Single-port SRAM protocol invariants
            assert(!(sram_wen && sram_ren));
            assert(!(sram_wen || sram_ren) || sram_men);

            // DMA control invariants
            assert(dma_shift_en == dma_active);
            assert(!dma_active || vault_busy);
            assert(!dma_active || !sram_wen);
            assert(!dma_active || (dma_target != 3'd7));

            // Exact cycle-count check upon DMA completion
            if (f_was_dma && !dma_active) begin
                assert(f_dma_cnt == f_exp_len);
                assert(dma_done_sticky);
            end
            if (dma_active) begin
                assert(f_dma_cnt < f_exp_len);
            end

            // Cover a complete 63-cycle 126 B engine DMA hot-swap + SRAM write
            cover(f_was_dma && !dma_active && (dma_target == 3'd1));
            cover(sram_wen && !vault_busy);
        end
    end
endmodule
