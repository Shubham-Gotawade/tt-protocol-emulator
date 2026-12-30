/*
 * Black-box formal harness for src/sync_fifo.v (DEPTH=8, ADDR_W=3).
 * Zero hierarchical references: uses a symbolic arbitrary-byte shadow tracker
 * to prove exact FIFO ordering, count bounds, flag consistency, and no overflow/underflow.
 */
`default_nettype none

module fv_sync_fifo (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       clear,
    input  wire       push,
    input  wire [7:0] din,
    input  wire       pop,
    input  wire       f_capture
);
    wire [7:0] dout;
    wire       valid;
    wire       full;
    wire [3:0] count;

    sync_fifo #(.DEPTH(8), .ADDR_W(3)) dut (
        .clk   (clk),
        .rst_n (rst_n),
        .clear (clear),
        .push  (push),
        .din   (din),
        .pop   (pop),
        .dout  (dout),
        .valid (valid),
        .full  (full),
        .count (count)
    );

    reg       f_past_valid = 1'b0;
    reg [3:0] ref_cnt      = 4'd0;
    reg       f_tracking   = 1'b0;
    reg [3:0] f_pos        = 4'd0;
    reg [7:0] f_data       = 8'd0;

    always @(*) begin
        if (!f_past_valid) assume(!rst_n);
    end

    wire ref_push = push && (ref_cnt < 4'd8);
    wire ref_pop  = pop  && (ref_cnt > 4'd0);

    always @(posedge clk) begin
        f_past_valid <= 1'b1;
    end

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            ref_cnt    <= 4'd0;
            f_tracking <= 1'b0;
            f_pos      <= 4'd0;
            f_data     <= 8'd0;
        end else if (clear) begin
            ref_cnt    <= 4'd0;
            f_tracking <= 1'b0;
            f_pos      <= 4'd0;
        end else begin
            if (ref_push && !ref_pop)      ref_cnt <= ref_cnt + 4'd1;
            else if (!ref_push && ref_pop) ref_cnt <= ref_cnt - 4'd1;

            if (!f_tracking) begin
                if (ref_push && f_capture) begin
                    f_tracking <= 1'b1;
                    f_data     <= din;
                    f_pos      <= ref_pop ? (ref_cnt - 4'd1) : ref_cnt;
                end
            end else if (ref_pop) begin
                if (f_pos == 4'd0) f_tracking <= 1'b0;
                else               f_pos      <= f_pos - 4'd1;
            end
        end
    end

    always @(posedge clk) begin
        if (f_past_valid && rst_n) begin
            assert(count <= 4'd8);
            assert(count == ref_cnt);
            assert(valid == (count != 4'd0));
            assert(full  == (count == 4'd8));

            if (f_tracking) begin
                assert(f_pos < count);
                if (f_pos == 4'd0) begin
                    assert(valid);
                    assert(dout == f_data);
                end
            end

            if ($past(!rst_n) || $past(clear)) begin
                assert(count == 4'd0);
                assert(!valid);
                assert(!full);
            end
            if ($past(rst_n && !clear && full && push && !pop)) begin
                assert(count == 4'd8);
                assert(dout == $past(dout));
            end
            if ($past(rst_n && !clear && !valid && pop && !push)) begin
                assert(count == 4'd0);
            end

            cover(full);
            cover(!clear && push && pop && (count == 4'd4));
            cover(f_tracking && f_pos == 4'd0 && pop);
        end
    end
endmodule
