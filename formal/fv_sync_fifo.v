/*
 * Formal verification harness for src/sync_fifo.v
 * Proves: reset safety, count bounds, flag consistency, no overflow/underflow,
 * exact FIFO data ordering against an independent reference model, and cover reachability.
 */
`default_nettype none

module fv_sync_fifo (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       clear,
    input  wire       push,
    input  wire [7:0] din,
    input  wire       pop
);
    wire [7:0] dout;
    wire       valid;
    wire       full;
    wire [2:0] count;

    sync_fifo dut (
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

    reg [7:0] ref_q [0:3];
    reg [2:0] ref_cnt;
    reg       f_past_valid;

    initial begin
        f_past_valid = 1'b0;
        ref_cnt      = 3'd0;
        ref_q[0]     = 8'd0;
        ref_q[1]     = 8'd0;
        ref_q[2]     = 8'd0;
        ref_q[3]     = 8'd0;
    end

    always @(*) begin
        if (!f_past_valid) begin
            assume(!rst_n);
        end
    end

    wire ref_push = push && (ref_cnt < 3'd4);
    wire ref_pop  = pop  && (ref_cnt > 3'd0);

    always @(posedge clk) begin
        f_past_valid <= 1'b1;
    end

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            ref_cnt  <= 3'd0;
            ref_q[0] <= 8'd0;
            ref_q[1] <= 8'd0;
            ref_q[2] <= 8'd0;
            ref_q[3] <= 8'd0;
        end else if (clear) begin
            ref_cnt <= 3'd0;
        end else begin
            case ({ref_push, ref_pop})
                2'b10: begin
                    ref_q[ref_cnt[1:0]] <= din;
                    ref_cnt <= ref_cnt + 3'd1;
                end
                2'b01: begin
                    ref_q[0] <= ref_q[1];
                    ref_q[1] <= ref_q[2];
                    ref_q[2] <= ref_q[3];
                    ref_cnt  <= ref_cnt - 3'd1;
                end
                2'b11: begin
                    ref_q[0] <= (ref_cnt == 3'd1) ? din : ref_q[1];
                    ref_q[1] <= (ref_cnt == 3'd2) ? din : ref_q[2];
                    ref_q[2] <= (ref_cnt == 3'd3) ? din : ref_q[3];
                    ref_q[3] <= (ref_cnt == 3'd4) ? din : ref_q[3];
                end
                default: ;
            endcase
        end
    end

    always @(posedge clk) begin
        if (f_past_valid) begin
            assert(count <= 3'd4);
            assert(count == ref_cnt);
            assert(valid == (count != 3'd0));
            assert(full  == (count == 3'd4));

            if (valid) begin
                assert(dout == ref_q[0]);
            end

            if ($past(!rst_n) || $past(clear)) begin
                assert(count == 3'd0);
                assert(!valid);
                assert(!full);
            end

            if ($past(rst_n && !clear && full && push && !pop) && rst_n) begin
                assert(count == 3'd4);
                assert(dout == $past(dout));
            end
            if ($past(rst_n && !clear && !valid && pop && !push) && rst_n) begin
                assert(count == 3'd0);
            end

            cover(rst_n && full);
            cover(rst_n && !clear && push && pop && (count == 3'd2));
            cover(rst_n && $past(rst_n && clear && (count > 3'd0)) && (count == 3'd0));
        end
    end
endmodule
