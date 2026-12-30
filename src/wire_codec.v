/*
 * Copyright (c) 2026 Shubham Gotawade
 * SPDX-License-Identifier: Apache-2.0
 *
 * Protocol-agnostic wire-speed framing assist:
 *   - Programmable streaming CRC/LFSR (5, 8, 15, 16, or 32-bit; LSB or MSB first)
 *   - Shift-out bit counter (crc_done flag for single-loop FCS emission)
 *   - Configurable run-length bit-stuffer (USB 6x1, CAN 5x identical, HDLC 5x1)
 *   - Hardware line coder (bypass, NRZI diff + SE0, IEEE 802.3 Manchester diff, NRZI SE)
 */

`default_nettype none

module wire_codec (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        cfg_hold,
    input  wire [31:0] crc_poly,
    input  wire [2:0]  crc_wsel,      // 0:5b, 1:8b, 2:15b, 3:16b, 4:32b
    input  wire        crc_lsb,       // 1:LSB-first reflected, 0:MSB-first
    input  wire        crc_init_ones, // 1:all-1s masked to width, 0:all-0s
    input  wire        crc_xor_out,   // 1:invert shifted CRC output bit
    input  wire [1:0]  stuff_mode,    // 0:off, 1:USB(6x1), 2:CAN(5x same), 3:HDLC(5x1)
    input  wire [1:0]  line_mode,     // 0:bypass, 1:NRZI diff+SE0, 2:Manchester diff, 3:NRZI SE
    input  wire        init_nrzi,
    input  wire        crc_step,
    input  wire        crc_shift_out,
    input  wire        crc_reset,
    input  wire        bit_in,
    input  wire        stuff_strobe,
    input  wire        stuff_bit_in,
    input  wire [2:0]  raw_out,
    output wire        crc_out_bit,
    output wire        crc_zero,
    output wire        crc_done,
    output wire        stuff_hit,
    output wire        stuff_val,
    output wire [2:0]  wire_out
);
    reg [31:0] crc_reg;
    reg [5:0]  crc_rem;
    reg [2:0]  run_cnt;
    reg        last_bit;
    reg        has_bit;
    reg        nrzi_state;

    reg [31:0] width_mask;
    reg [5:0]  width_bits;
    reg        msb_bit;
    always @(*) begin
        case (crc_wsel)
            3'd0:    begin width_mask = 32'h0000_001F; width_bits = 6'd5;  msb_bit = crc_reg[4];  end
            3'd1:    begin width_mask = 32'h0000_00FF; width_bits = 6'd8;  msb_bit = crc_reg[7];  end
            3'd2:    begin width_mask = 32'h0000_7FFF; width_bits = 6'd15; msb_bit = crc_reg[14]; end
            3'd3:    begin width_mask = 32'h0000_FFFF; width_bits = 6'd16; msb_bit = crc_reg[15]; end
            default: begin width_mask = 32'hFFFF_FFFF; width_bits = 6'd32; msb_bit = crc_reg[31]; end
        endcase
    end

    wire [31:0] init_val     = crc_init_ones ? width_mask : 32'd0;
    wire        fb_lsb       = crc_reg[0] ^ bit_in;
    wire        fb_msb       = msb_bit    ^ bit_in;
    wire [31:0] crc_next_lsb = ({1'b0, crc_reg[31:1]} ^ (fb_lsb ? crc_poly : 32'd0)) & width_mask;
    wire [31:0] crc_next_msb = ({crc_reg[30:0], 1'b0} ^ (fb_msb ? crc_poly : 32'd0)) & width_mask;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            crc_reg    <= 32'd0;
            crc_rem    <= 6'd0;
            run_cnt    <= 3'd0;
            last_bit   <= 1'b0;
            has_bit    <= 1'b0;
            nrzi_state <= 1'b0;
        end else if (cfg_hold || crc_reset) begin
            crc_reg    <= init_val;
            crc_rem    <= width_bits;
            run_cnt    <= 3'd0;
            last_bit   <= 1'b0;
            has_bit    <= 1'b0;
            nrzi_state <= init_nrzi;
        end else begin
            if (crc_step) begin
                crc_reg <= crc_lsb ? crc_next_lsb : crc_next_msb;
            end else if (crc_shift_out) begin
                crc_reg <= crc_lsb ? {1'b0, crc_reg[31:1]} : ({crc_reg[30:0], 1'b0} & width_mask);
                if (crc_rem != 6'd0) begin
                    crc_rem <= crc_rem - 6'd1;
                end
            end

            if (stuff_strobe) begin
                if (stuff_bit_in == 1'b0) begin
                    nrzi_state <= ~nrzi_state;
                end

                case (stuff_mode)
                    2'd1, 2'd3: begin
                        if (stuff_bit_in) begin
                            run_cnt <= (run_cnt == 3'd7) ? 3'd7 : (run_cnt + 3'd1);
                        end else begin
                            run_cnt <= 3'd0;
                        end
                    end
                    2'd2: begin
                        if (has_bit && (stuff_bit_in == last_bit)) begin
                            run_cnt <= (run_cnt == 3'd7) ? 3'd7 : (run_cnt + 3'd1);
                        end else begin
                            run_cnt <= 3'd1;
                        end
                        last_bit <= stuff_bit_in;
                        has_bit  <= 1'b1;
                    end
                    default: ;
                endcase
            end
        end
    end

    assign crc_out_bit = (crc_lsb ? crc_reg[0] : msb_bit) ^ crc_xor_out;
    assign crc_zero    = ((crc_reg & width_mask) == 32'd0);
    assign crc_done    = (crc_rem == 6'd0);
    assign stuff_val   = (stuff_mode == 2'd2) ? ~last_bit : 1'b0;

    reg stuff_hit_r;
    always @(*) begin
        case (stuff_mode)
            2'd1:    stuff_hit_r = (run_cnt >= 3'd6);
            2'd2:    stuff_hit_r = (run_cnt >= 3'd5);
            2'd3:    stuff_hit_r = (run_cnt >= 3'd5);
            default: stuff_hit_r = 1'b0;
        endcase
    end
    assign stuff_hit = stuff_hit_r;

    wire manch_bit = raw_out[0] ^ ~raw_out[1];
    reg [2:0] wire_out_r;
    always @(*) begin
        case (line_mode)
            2'd1:    wire_out_r = {raw_out[2], raw_out[2] ? 2'b00 : {~nrzi_state, nrzi_state}};
            2'd2:    wire_out_r = {raw_out[2], raw_out[2] ? 2'b00 : {~manch_bit, manch_bit}};
            2'd3:    wire_out_r = {raw_out[2:1], nrzi_state};
            default: wire_out_r = raw_out;
        endcase
    end
    assign wire_out = wire_out_r;
endmodule
