/*
 * Black-box formal harness for src/pin_trace.v.
 * Proves exact 32-post-sample trigger window, trigger-before-done invariant,
 * timestamp freeze-on-trigger/done, and clean reset/cfg_hold/rearm recovery.
 */
`default_nettype none

module fv_pin_trace (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        cfg_hold,
    input  wire [15:0] sample_in,
    input  wire        trig_in,
    input  wire        rearm,
    input  wire        rd_pop
);
    wire [7:0]  rd_byte;
    wire [15:0] trig_ts;
    wire        done;
    wire        triggered;

    pin_trace dut (
        .clk       (clk),
        .rst_n     (rst_n),
        .cfg_hold  (cfg_hold),
        .sample_in (sample_in),
        .trig_in   (trig_in),
        .rearm     (rearm),
        .rd_pop    (rd_pop),
        .rd_byte   (rd_byte),
        .trig_ts   (trig_ts),
        .done      (done),
        .triggered (triggered)
    );

    reg        f_past_valid = 1'b0;
    reg        f_triggered  = 1'b0;
    reg        f_done       = 1'b0;
    reg [5:0]  f_post_cnt   = 6'd0;
    reg [15:0] f_cycle_ts   = 16'd0;
    reg [15:0] f_trig_ts    = 16'd0;

    always @(*) begin
        if (!f_past_valid) assume(!rst_n);
    end
    always @(posedge clk) begin
        f_past_valid <= 1'b1;
    end

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            f_triggered <= 1'b0;
            f_done      <= 1'b0;
            f_post_cnt  <= 6'd0;
            f_cycle_ts  <= 16'd0;
            f_trig_ts   <= 16'd0;
        end else if (cfg_hold) begin
            f_triggered <= 1'b0;
            f_done      <= 1'b0;
            f_post_cnt  <= 6'd0;
            f_cycle_ts  <= 16'd0;
            f_trig_ts   <= 16'd0;
        end else begin
            f_cycle_ts <= f_cycle_ts + 16'd1;
            if (rearm) begin
                f_triggered <= 1'b0;
                f_done      <= 1'b0;
                f_post_cnt  <= 6'd0;
                f_trig_ts   <= 16'd0;
            end else if (!f_done) begin
                if (!f_triggered) begin
                    if (trig_in) begin
                        f_triggered <= 1'b1;
                        f_trig_ts   <= f_cycle_ts;
                        f_post_cnt  <= 6'd30;
                    end
                end else if (f_post_cnt == 6'd0) begin
                    f_done <= 1'b1;
                end else begin
                    f_post_cnt <= f_post_cnt - 6'd1;
                end
            end
        end
    end

    always @(posedge clk) begin
        if (f_past_valid && rst_n) begin
            assert(!done || triggered);
            assert(triggered == f_triggered);
            assert(done      == f_done);
            assert(trig_ts   == f_trig_ts);

            if ($past(!rst_n) || $past(rst_n && (cfg_hold || rearm))) begin
                assert(!done);
                assert(!triggered);
                assert(trig_ts == 16'd0);
            end
            if ($past(rst_n && !cfg_hold && !rearm && done)) begin
                assert(done);
                assert(triggered);
                assert(trig_ts == $past(trig_ts));
            end

            cover(!cfg_hold && done && rd_pop);
            cover(!cfg_hold && $past(rst_n && done && rearm) && !done);
        end
    end
endmodule
