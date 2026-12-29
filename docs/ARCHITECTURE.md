# Micro-P4 Dual Parallel Match-Action Wire Engine — Architecture Spec

## 1. Overview
Two independent, PC-less reactive Match-Action wire engines (`Engine 0`, `Engine 1`) connected by an internal 4-byte synchronous **Token FIFO** for zero-CPU wire-to-wire protocol bridging on IHP 130nm CMOS5L (`8x4` tiles, ~1.0 mm^2).

## 2. Real Pin-to-Pin Latency (60 MHz = 16.67 ns/cycle)
- Input pad + TT mux: ~5 ns
- 2-FF input synchronizer: 2-3 cycles (33.3-50.0 ns)
- Parallel rule match + action register update: 1 cycle (16.67 ns)
- Output pad + TT mux: ~5 ns
- **Total external pin-to-pin latency:** ~60-77 ns (safe for 115200-baud UART, MHz-class SPI Master Modes 0-3, 100/400 kHz I2C Master, WS2812B, and 1-Wire).

## 3. Honest Comparison: RP2040 PIO vs. TIA vs. Match-Action Engine
- **Instruction Density:** RP2040 PIO wins (16 bits/word) vs. our 48 bits/rule (16 rules/engine = 1,536 rule FFs total across 2 engines).
- **Multi-Event Reactivity:** PIO blocks on sequential `WAIT` instructions; our Match-Action fabric evaluates state, pin levels, rising/falling edges, timers, counters, and `shift_bit` simultaneously in 1 cycle with deterministic lowest-index priority.
- **Shared Datapath:** All programmable serial engines still need shift registers, timers, and bit counters; we pair minimal datapaths with an internal Token FIFO so Engine 0 and Engine 1 bridge protocols autonomously.

## 4. Frozen 48-Bit Rule Word (16 Rules per Engine)
- `bits[11:0]`  `match` = `{valid, pin_fall, pin_rise, pin_lvl, shift_bit, tx_valid, cnt_zero, tmr_zero, state[3:0]}`
- `bits[23:12]` `mask`  = bitmask applied as `(events & mask) == (match & mask)`
- `bits[27:24]` `next_state[3:0]`
- `bits[29:28]` `out0_op`: `00`=hold, `01`=0, `10`=1, `11`=`shift_bit`
- `bits[31:30]` `out1_op`: `00`=hold, `01`=0, `10`=1, `11`=toggle
- `bits[33:32]` `out2_op`: `00`=hold, `01`=0, `10`=1, `11`=toggle
- `bits[35:34]` `oe0_op`:  `00`=hold, `01`=release(0), `10`=pull_low(1), `11`=open_drain(`~shift_bit`)
- `bits[37:36]` `oe1_op`:  `00`=hold, `01`=release(0), `10`=pull_low(1), `11`=toggle
- `bits[39:38]` `tmr_op`:  `00`=count, `01`=load `TMR_A`, `10`=load `TMR_B`, `11`=load `TMR_C`
- `bits[41:40]` `cnt_op`:  `00`=hold, `01`=load 8, `10`=dec, `11`=load 7
- `bits[44:42]` `shift_op`: `000`=none, `001`=load TX & pop, `010`=shift out, `011`=shift in, `100`=shift in+out, `101`=push RX, `110`=load TX & clear RX, `111`=push `{7'b0, pin_lvl}`
- `bits[46:45]` `pin_sel`: `00`=IN0, `01`=IN1, `10`=BIDIR0, `11`=BIDIR1
- `bits[47]`    `reserved` (`0`)

## 5. Per-Engine 64-Bit Config Block
- `TMR_A[15:0]`, `TMR_B[15:0]`, `TMR_C[15:0]`
- `CFG[15:0]`: `[0]` eng_enable, `[1]` dir_msb (0=LSB, 1=MSB), `[2]` tx_src_fifo, `[3]` rx_dst_fifo, `[4]` od_mode (locks `uio_out=0`), `[7:5]` init_out[2:0], `[15:8]` reserved.
- Total config shift-chain: 2 engines x (16 x 6 + 8) = 208 bytes (1,664 bits).
