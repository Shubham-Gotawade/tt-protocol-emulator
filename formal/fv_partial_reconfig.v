/*
 * Formal verification harness for Rulewire Hitless Partial Reconfiguration
 * Guard (reconfig_guard in src/project.v).
 *
 * Proves (unbounded k-induction):
 *   1. Legacy Full-Chip Safety: target 0 or illegal target 7 under cfg_en
 *      holds all engines/codecs, forces safe_uio_oe == 0, clears oe_violation.
 *   2. Strict Slice Non-Interference: each partial target (1..6) holds ONLY
 *      its designated engine/codec slice; all other engines/codecs keep running.
 *   3. Unconditional Pad & Pin-Ownership Safety: halted engines always output
 *      2'b00 on uio_oe; unmasked OE bits are never driven (safe_uio_oe & ~mask == 0).
 *   4. Glitch-Free Output Hold: while ENG0 or ENG1 is undergoing partial hot-swap,
 *      its dedicated uo_out pins remain strictly $stable despite arbitrary toggling
 *      of raw outputs during shift-chain loading.
 */

`default_nettype none

module fv_partial_reconfig (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       cfg_en,
    input  wire [2:0] cfg_target,
    input  wire [7:0] raw_uio_oe,
    input  wire [7:0] pin_oe_mask,
    input  wire [2:0] eng0_raw_out,
    input  wire [2:0] eng1_raw_out
);
    wire       full_cfg, e0_cfg, e1_cfg, e2_cfg, e3_cfg, wc0_cfg_en, wc1_cfg_en;
    wire [7:0] safe_uio_oe;
    wire       oe_violation;
    wire [2:0] eng0_final_out, eng1_final_out;

    reconfig_guard dut (
        .clk(clk), .rst_n(rst_n),
        .cfg_en(cfg_en), .cfg_target(cfg_target),
        .raw_uio_oe(raw_uio_oe), .pin_oe_mask(pin_oe_mask),
        .eng0_raw_out(eng0_raw_out), .eng1_raw_out(eng1_raw_out),
        .full_cfg(full_cfg),
        .e0_cfg(e0_cfg), .e1_cfg(e1_cfg), .e2_cfg(e2_cfg), .e3_cfg(e3_cfg),
        .wc0_cfg_en(wc0_cfg_en), .wc1_cfg_en(wc1_cfg_en),
        .safe_uio_oe(safe_uio_oe), .oe_violation(oe_violation),
        .eng0_final_out(eng0_final_out), .eng1_final_out(eng1_final_out)
    );

`ifdef FORMAL
    reg f_past_valid = 1'b0;
    always @(posedge clk) f_past_valid <= 1'b1;

    always @(posedge clk) begin
        if (!f_past_valid) begin
            assume (!rst_n);
        end
        // Hardware invariant from project.v SPI FSM: cfg_target cannot change while cfg_en=1.
        if (f_past_valid && rst_n && $past(rst_n) && cfg_en && $past(cfg_en)) begin
            assume ($stable(cfg_target));
        end
    end

    always @(posedge clk) begin
        if (rst_n) begin
            // 1. Unconditional Pin-Ownership Mask Enforcement
            assert ((safe_uio_oe & ~pin_oe_mask) == 8'd0);

            // 2. Idle (cfg_en=0) => zero holds, full pass-through
            if (!cfg_en) begin
                assert (!full_cfg && !e0_cfg && !e1_cfg && !e2_cfg && !e3_cfg);
                assert (!wc0_cfg_en && !wc1_cfg_en);
                assert (eng0_final_out == eng0_raw_out);
                assert (eng1_final_out == eng1_raw_out);
            end

            // 3. Full-chip (target 0) & illegal target 7 fallback safety
            if (cfg_en && (cfg_target == 3'd0 || cfg_target == 3'd7)) begin
                assert (full_cfg && e0_cfg && e1_cfg && e2_cfg && e3_cfg && wc0_cfg_en && wc1_cfg_en);
                assert (safe_uio_oe == 8'd0);
                assert (!oe_violation);
            end

            // 4. Strict Per-Slice Non-Interference
            if (cfg_en && cfg_target == 3'd1) begin
                assert (!full_cfg && e0_cfg && !e1_cfg && !e2_cfg && !e3_cfg && !wc0_cfg_en && !wc1_cfg_en);
            end
            if (cfg_en && cfg_target == 3'd2) begin
                assert (!full_cfg && !e0_cfg && e1_cfg && !e2_cfg && !e3_cfg && !wc0_cfg_en && !wc1_cfg_en);
            end
            if (cfg_en && cfg_target == 3'd3) begin
                assert (!full_cfg && !e0_cfg && !e1_cfg && e2_cfg && !e3_cfg && !wc0_cfg_en && !wc1_cfg_en);
            end
            if (cfg_en && cfg_target == 3'd4) begin
                assert (!full_cfg && !e0_cfg && !e1_cfg && !e2_cfg && e3_cfg && !wc0_cfg_en && !wc1_cfg_en);
            end
            if (cfg_en && cfg_target == 3'd5) begin
                assert (!full_cfg && e0_cfg && !e1_cfg && !e2_cfg && !e3_cfg && wc0_cfg_en && !wc1_cfg_en);
            end
            if (cfg_en && cfg_target == 3'd6) begin
                assert (!full_cfg && !e0_cfg && e1_cfg && !e2_cfg && !e3_cfg && !wc0_cfg_en && wc1_cfg_en);
            end

            // 5. Per-engine bidirectional Hi-Z guarantee while halted
            if (e0_cfg) assert (safe_uio_oe[1:0] == 2'b00);
            if (e1_cfg) assert (safe_uio_oe[3:2] == 2'b00);
            if (e2_cfg) assert (safe_uio_oe[5:4] == 2'b00);
            if (e3_cfg) assert (safe_uio_oe[7:6] == 2'b00);

            // 6. Glitch-Free Dedicated Output Hold during Live Partial Reconfig
            if (f_past_valid && $past(rst_n)) begin
                if (e0_cfg && !full_cfg && !$past(full_cfg)) begin
                    assert ($stable(eng0_final_out));
                end
                if (e1_cfg && !full_cfg && !$past(full_cfg)) begin
                    assert ($stable(eng1_final_out));
                end
            end

            // Reachability covers (non-vacuous live hot-swap while raw_out toggles)
            if (f_past_valid && $past(rst_n)) begin
                cover (e0_cfg && !full_cfg && $past(e0_cfg && !full_cfg) && (eng0_raw_out != eng0_final_out));
                cover (e1_cfg && !full_cfg && $past(e1_cfg && !full_cfg) && (eng1_raw_out != eng1_final_out));
                cover (cfg_en && cfg_target == 3'd5 && (safe_uio_oe[3:2] != 2'b00));
                cover (cfg_en && cfg_target == 3'd6 && (safe_uio_oe[1:0] != 2'b00));
            end
        end
    end
`endif
endmodule
