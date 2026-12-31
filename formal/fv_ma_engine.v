/*
 * Formal verification harness for Rulewire src/ma_engine.v (58-bit rule engine).
 * Unbounded k-induction (prove) + cover reachability:
 *   1. Unconditional open-drain safety: whenever od_mode==1, bidir_out is ALWAYS 2'b00
 *      (even if pp_bidir==1 simultaneously).
 *   2. Output-enable interlock: bidir_oe is ALWAYS 2'b00 during cfg_hold, disabled engine,
 *      or when neither od_mode nor pp_bidir is enabled.
 *   3. Clean control gating: FIFO/flag/trace/codec/byte_eq strobes ALWAYS 0 when !run_en.
 *   4. Mutual exclusion: never simultaneously flag_set & flag_clr, nor crc_step & crc_shift_out.
 *   5. Non-vacuous cover reachability across open-drain, push-pull, byte_eq, FIFO, trace, codec.
 */
`default_nettype none

module fv_ma_engine (
    input  wire          clk,
    input  wire          rst_n,
    input  wire          cfg_hold,
    input  wire [1007:0] cfg_flat,
    input  wire [3:0]    ext_pins,
    input  wire [3:0]    shared_flags,
    input  wire          codec_stuff_hit,
    input  wire          codec_crc_done,
    input  wire          codec_crc_zero,
    input  wire          codec_crc_out_bit,
    input  wire          codec_stuff_val,
    input  wire          codec_dpll_tick,
    input  wire          codec_rx_bit,
    input  wire          codec_rx_en,
    input  wire          tx_valid,
    input  wire [7:0]    tx_data
);
    wire       tx_pop, rx_push, active, byte_eq_out;
    wire [7:0] rx_data;
    wire [2:0] out_pins;
    wire [1:0] bidir_out, bidir_oe, tx_src_sel, rx_dst_sel;
    wire       flag_set, flag_clr, trace_trig;
    wire       wc_crc_step, wc_crc_shift_out, wc_crc_reset;
    wire       wc_bit_in, wc_stuff_strobe, wc_stuff_bit_in;
    wire [3:0] sync2_out, sync3_out, dbg_state, dbg_win_idx;

    ma_engine dut (
        .clk               (clk),
        .rst_n             (rst_n),
        .cfg_hold          (cfg_hold),
        .cfg_flat          (cfg_flat),
        .ext_pins          (ext_pins),
        .shared_flags      (shared_flags),
        .codec_stuff_hit   (codec_stuff_hit),
        .codec_crc_done    (codec_crc_done),
        .codec_crc_zero    (codec_crc_zero),
        .codec_crc_out_bit (codec_crc_out_bit),
        .codec_stuff_val   (codec_stuff_val),
        .codec_dpll_tick   (codec_dpll_tick),
        .codec_rx_bit      (codec_rx_bit),
        .codec_rx_en       (codec_rx_en),
        .tx_valid          (tx_valid),
        .tx_data           (tx_data),
        .tx_pop            (tx_pop),
        .rx_push           (rx_push),
        .rx_data           (rx_data),
        .out_pins          (out_pins),
        .bidir_out         (bidir_out),
        .bidir_oe          (bidir_oe),
        .active            (active),
        .tx_src_sel        (tx_src_sel),
        .rx_dst_sel        (rx_dst_sel),
        .flag_set          (flag_set),
        .flag_clr          (flag_clr),
        .trace_trig        (trace_trig),
        .wc_crc_step       (wc_crc_step),
        .wc_crc_shift_out  (wc_crc_shift_out),
        .wc_crc_reset      (wc_crc_reset),
        .wc_bit_in         (wc_bit_in),
        .wc_stuff_strobe   (wc_stuff_strobe),
        .wc_stuff_bit_in   (wc_stuff_bit_in),
        .sync2_out         (sync2_out),
        .sync3_out         (sync3_out),
        .dbg_state         (dbg_state),
        .dbg_win_idx       (dbg_win_idx),
        .byte_eq_out       (byte_eq_out)
    );

    wire eng_enable = cfg_flat[976];
    wire od_mode    = cfg_flat[982];
    wire pp_bidir   = cfg_flat[983];

    reg f_past_valid = 1'b0;
    always @(*) begin
        if (!f_past_valid) assume(!rst_n);
    end
    always @(posedge clk) begin
        f_past_valid <= 1'b1;
    end

    always @(*) begin
        if (od_mode || !pp_bidir || cfg_hold || !eng_enable) begin
            assert(bidir_out == 2'b00);
        end

        if (cfg_hold || !eng_enable || (!od_mode && !pp_bidir)) begin
            assert(bidir_oe == 2'b00);
        end

        if (cfg_hold || !eng_enable) begin
            assert(!tx_pop);
            assert(!rx_push);
            assert(!flag_set);
            assert(!flag_clr);
            assert(!trace_trig);
            assert(!wc_crc_step);
            assert(!wc_crc_shift_out);
            assert(!wc_crc_reset);
            assert(!wc_stuff_strobe);
            assert(!byte_eq_out);
        end

        assert(!(flag_set && flag_clr));
        assert(!(wc_crc_step && wc_crc_shift_out));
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

            cover(rst_n && !cfg_hold && od_mode && (bidir_oe == 2'b11) && (bidir_out == 2'b00));
            cover(rst_n && !cfg_hold && !od_mode && pp_bidir && (bidir_oe == 2'b11) && (bidir_out == 2'b11));
            cover(rst_n && !cfg_hold && tx_pop);
            cover(rst_n && !cfg_hold && rx_push);
            cover(rst_n && !cfg_hold && trace_trig);
            cover(rst_n && !cfg_hold && wc_crc_step);
            cover(rst_n && !cfg_hold && wc_crc_shift_out);
            cover(rst_n && !cfg_hold && byte_eq_out && active);
        end
    end
endmodule
