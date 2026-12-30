/*
 * Formal verification harness for src/wire_codec.v.
 * Unbounded k-induction (prove) + cover reachability:
 *   1. Differential pair safety: in NRZI diff (1) & Manchester diff (2), active output
 *      is ALWAYS strictly complementary (wire_out[1] == ~wire_out[0]), and SE0/TP_IDL
 *      (raw_out[2]==1) ALWAYS forces wire_out[1:0] == 2'b00.
 *   2. Bypass transparency: line_mode==0 passes raw_out verbatim.
 *   3. Stuffer discipline: stuff_mode==0 never raises stuff_hit; USB/HDLC always stuff 0.
 *   4. Cover reachability: USB 6x1 stuff_hit, CAN 5x-same stuff_hit, crc_done, SE0 & diff.
 */
`default_nettype none

module fv_wire_codec (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        cfg_hold,
    input  wire [31:0] crc_poly,
    input  wire [2:0]  crc_wsel,
    input  wire        crc_lsb,
    input  wire        crc_init_ones,
    input  wire        crc_xor_out,
    input  wire [1:0]  stuff_mode,
    input  wire [1:0]  line_mode,
    input  wire        init_nrzi,
    input  wire        crc_step,
    input  wire        crc_shift_out,
    input  wire        crc_reset,
    input  wire        bit_in,
    input  wire        stuff_strobe,
    input  wire        stuff_bit_in,
    input  wire [2:0]  raw_out
);
    wire       crc_out_bit, crc_zero, crc_done, stuff_hit, stuff_val;
    wire [2:0] wire_out;

    wire_codec dut (
        .clk           (clk),
        .rst_n         (rst_n),
        .cfg_hold      (cfg_hold),
        .crc_poly      (crc_poly),
        .crc_wsel      (crc_wsel),
        .crc_lsb       (crc_lsb),
        .crc_init_ones (crc_init_ones),
        .crc_xor_out   (crc_xor_out),
        .stuff_mode    (stuff_mode),
        .line_mode     (line_mode),
        .init_nrzi     (init_nrzi),
        .crc_step      (crc_step),
        .crc_shift_out (crc_shift_out),
        .crc_reset     (crc_reset),
        .bit_in        (bit_in),
        .stuff_strobe  (stuff_strobe),
        .stuff_bit_in  (stuff_bit_in),
        .raw_out       (raw_out),
        .crc_out_bit   (crc_out_bit),
        .crc_zero      (crc_zero),
        .crc_done      (crc_done),
        .stuff_hit     (stuff_hit),
        .stuff_val     (stuff_val),
        .wire_out      (wire_out)
    );

    reg f_past_valid = 1'b0;
    always @(*) begin
        if (!f_past_valid) assume(!rst_n);
    end
    always @(posedge clk) begin
        f_past_valid <= 1'b1;
    end

    always @(*) begin
        if (line_mode == 2'd1 || line_mode == 2'd2) begin
            assert(wire_out[2] == raw_out[2]);
            if (raw_out[2]) begin
                assert(wire_out[1:0] == 2'b00);
            end else begin
                assert(wire_out[1] == ~wire_out[0]);
            end
        end

        if (line_mode == 2'd0) begin
            assert(wire_out == raw_out);
        end

        if (stuff_mode == 2'd0) begin
            assert(!stuff_hit);
        end
        if (stuff_mode == 2'd1 || stuff_mode == 2'd3) begin
            assert(stuff_val == 1'b0);
        end
    end

    always @(posedge clk) begin
        if (f_past_valid) begin
            if ($past(!rst_n)) begin
                assert(crc_zero);
                assert(crc_done);
                assert(!stuff_hit);
            end
            if ($past(rst_n && (cfg_hold || crc_reset))) begin
                assert(!stuff_hit);
            end

            cover(rst_n && !cfg_hold && stuff_mode == 2'd1 && stuff_hit);
            cover(rst_n && !cfg_hold && stuff_mode == 2'd2 && stuff_hit && stuff_val == 1'b1);
            cover(rst_n && !cfg_hold && line_mode == 2'd2 && !raw_out[2] && wire_out[1:0] == 2'b10);
            cover(rst_n && !cfg_hold && line_mode == 2'd1 && raw_out[2] && wire_out[1:0] == 2'b00);
            cover(rst_n && !cfg_hold && crc_wsel == 3'd0 && !crc_done);
        end
    end
endmodule
