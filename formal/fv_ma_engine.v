/*
 * Formal verification harness for src/ma_engine.v
 * Proves:
 *   1. Electrical open-drain safety: bidir_out is ALWAYS 2'b00 across all configs/inputs.
 *   2. Output-enable interlock: bidir_oe is ALWAYS 2'b00 during reset, cfg_hold,
 *      disabled engine, or when od_mode == 0.
 *   3. Clean reset & cfg_hold gating: tx_pop and rx_push are ALWAYS 0 when !run_en.
 *   4. Cover reachability: proves bidir_oe, tx_pop, and rx_push are reachable (non-vacuous).
 */
`default_nettype none

module fv_ma_engine (
    input  wire         clk,
    input  wire         rst_n,
    input  wire         cfg_hold,
    input  wire [831:0] cfg_flat,
    input  wire [3:0]   ext_pins,
    input  wire         tx_valid,
    input  wire [7:0]   tx_data
);
    wire       tx_pop;
    wire       rx_push;
    wire [7:0] rx_data;
    wire [2:0] out_pins;
    wire [1:0] bidir_out;
    wire [1:0] bidir_oe;
    wire       active;
    wire       tx_src_fifo;
    wire       rx_dst_fifo;

    ma_engine dut (
        .clk         (clk),
        .rst_n       (rst_n),
        .cfg_hold    (cfg_hold),
        .cfg_flat    (cfg_flat),
        .ext_pins    (ext_pins),
        .tx_valid    (tx_valid),
        .tx_data     (tx_data),
        .tx_pop      (tx_pop),
        .rx_push     (rx_push),
        .rx_data     (rx_data),
        .out_pins    (out_pins),
        .bidir_out   (bidir_out),
        .bidir_oe    (bidir_oe),
        .active      (active),
        .tx_src_fifo (tx_src_fifo),
        .rx_dst_fifo (rx_dst_fifo)
    );

    wire eng_enable = cfg_flat[816];
    wire od_mode    = cfg_flat[820];

    reg f_past_valid = 1'b0;
    always @(*) begin
        if (!f_past_valid) assume(!rst_n);
    end
    always @(posedge clk) begin
        f_past_valid <= 1'b1;
    end

    always @(*) begin
        assert(bidir_out == 2'b00);

        if (cfg_hold || !eng_enable || !od_mode) begin
            assert(bidir_oe == 2'b00);
        end

        if (cfg_hold || !eng_enable) begin
            assert(!tx_pop);
            assert(!rx_push);
        end
    end

    always @(posedge clk) begin
        if (f_past_valid) begin
            if ($past(!rst_n)) begin
                assert(out_pins == 3'b000);
                assert(bidir_oe == 2'b00);
                assert(!active);
            end
            if ($past(rst_n && cfg_hold)) begin
                assert(bidir_oe == 2'b00);
                assert(!active);
            end

            cover(rst_n && !cfg_hold && od_mode && (bidir_oe == 2'b11));
            cover(rst_n && !cfg_hold && tx_pop);
            cover(rst_n && !cfg_hold && rx_push);
        end
    end
endmodule
