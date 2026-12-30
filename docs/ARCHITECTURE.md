# Micro-P4 v1.0 Quad — Architecture Specification

## 1. Design Philosophy & Trade-Offs

Micro-P4 Quad is a **PC-less Parallel Match-Action Wire Engine** targeting **IHP 130nm CMOS5L** (`8x4` tiles, `1.208 mm²` core, **60 MHz**). Every design choice optimizes for **post-silicon generality** (arbitrary serial protocols without RTL edits), **deterministic single-cycle reactivity**, and **pure standard-cell routability** without SRAM macro congestion walls.

### Honest Comparison: RP2040 PIO vs. TIA vs. Micro-P4 Quad

| Dimension | RP2040 PIO | Triggered Instruction Arch (TIA) | **Micro-P4 v1.0 Quad (This ASIC)** |
|---|---|---|---|
| **Code Density** | **Best** (16-bit instructions, 32-word shared RAM) | Medium (predicate + op words) | Lower (56-bit parallel rules, 64 rules = 3,584 FFs) |
| **Multi-Event Reactivity** | Blocks on sequential `WAIT` / `JMP` | Parallel trigger predicates | **1-cycle simultaneous match** over state, pin lvl/rise/fall, timer, counter, FIFO, shift bit, cross-engine flag, and codec event |
| **High-Speed Framing (10BASE-T / USB / CAN)** | Software bit-stuffing / external CPU CRC | Depends on functional units | **Hardware `wire_codec` assist** (CRC-5/8/15/16/32 + 5/6-bit stuffer + diff NRZI/Manchester) controlled by 2-bit rule ops |
| **Zero-CPU Chaining** | Host DMA required between SMs | Inter-PE channels | **2× 8-byte Token FIFOs + 4-bit 1-cycle Shared Event Bus** |
| **On-Silicon Observability** | External logic analyzer required | Debug scan | **Built-in 64×16-bit triggered `pin_trace` + 16-bit timestamp** |

---

## 2. Real Pin-to-Pin Latency Budget (@ 60 MHz = 16.67 ns/cycle)

* **Input pad + Tiny Tapeout mux:** ~5 ns
* **2-FF metastability synchronizer + edge detect:** 2–3 cycles (33.3–50.0 ns)
* **Parallel 16-rule match + lowest-index priority + registered action:** 1 cycle (16.67 ns)
* **Output pad + Tiny Tapeout mux:** ~5 ns
* **Total external reactive pin-to-pin latency:** **~60–77 ns**.
* **Synchronous TX timing precision (0-jitter):**
  * **10BASE-T Ethernet TX:** `3 cycles/half-bit = 50.00 ns` (`10.000 Mbps` exact)
  * **USB 1.1 Low-Speed TX:** `40 cycles/bit = 666.67 ns` (`1.5000 Mbps` exact, `80-cycle` SE0 EOP)
  * **CAN 2.0A TX:** `60 cycles/bit = 1,000.0 ns` (`1.000 Mbps` exact)
  * **WS2812B LED:** `24 cycles = 400 ns` (`T0H`), `48 cycles = 800 ns` (`T1H`)

---

## 3. Frozen 56-Bit Rule Word (`16 Rules × 4 Engines = 64 Parallel Rules`)

Each rule occupies **7 bytes** (little-endian) inside its engine's 120-byte slice:

| Bits | Field | Encoding / Semantics |
|---|---|---|
| `[13:0]` | `match` | `{codec_ev, flag_in, valid(1), pin_fall, pin_rise, pin_lvl, shift_bit, tx_valid, cnt_zero, tmr_zero, state[3:0]}` |
| `[27:14]` | `mask` | Rule fires iff `match[11]==1` and `(events & mask) == (match & mask)` |
| `[31:28]` | `next_state` | 4-bit next state register (`0..15`) |
| `[33:32]` | `out0_op` | `00`=hold, `01`=0, `10`=1, `11`=`eff_shift_bit` (overridden by `stuff_inject` or `wire_op=crc_out`) |
| `[35:34]` | `out1_op` | `00`=hold, `01`=0, `10`=1, `11`=toggle |
| `[37:36]` | `out2_op` | `00`=hold, `01`=0, `10`=1, `11`=toggle |
| `[39:38]` | `oe0_op` | `00`=hold, `01`=release(0), `10`=pull(1), `11`=open_drain(`~eff_shift_bit`) |
| `[41:40]` | `oe1_op` | `00`=hold, `01`=release(0), `10`=pull(1), `11`=toggle |
| `[43:42]` | `tmr_op` | `00`=decrement if >0, `01`=load `TMR_A`, `10`=load `TMR_B`, `11`=load `TMR_C` |
| `[45:44]` | `cnt_op` | `00`=hold, `01`=load `8`, `10`=decrement if >0, `11`=load `7` |
| `[48:46]` | `shift_op` | `000`=nop, `001`=load TX & pop, `010`=shift out, `011`=shift in, `100`=shift io, `101`=push RX, `110`=`load_tx_shift` (zero-gap pop + emit first bit + pre-shift), `111`=push `{7'b0, win_plvl}` |
| `[50:49]` | `pin_sel` | `00`=`IN0`, `01`=`IN1`, `10`=`BIDIR0`, `11`=`BIDIR1` |
| `[52:51]` | `wire_op` | `00`=nop, `01`=`crc_step`, `10`=`crc_out` (shift next CRC bit), `11`=`crc_reset` |
| `[54:53]` | `flag_op` | `00`=nop, `01`=set `shared_flags[eng_id]`, `10`=clear `shared_flags[eng_id]`, `11`=fire `pin_trace` trigger |
| `[55]` | `stuff_inject` | `1`=drive `codec_stuff_val` on `out0` & update bit-stuffer/NRZI without stepping CRC |

**Lowest-Index Priority:** When multiple rules match on the same cycle, the lowest rule index (`0..15`) deterministically wins.

---

## 4. 3,968-Bit (496-Byte) Serial Bitstream Map

Shifted LSB-first via `HOST_CFG_EN=1`, `HOST_SCLK`, `HOST_MOSI`:

| Byte Range | Bit Range | Contents |
|---|---|---|
| `0..119` | `[959:0]` | **Engine 0** (`16 × 7B` rules + `8B` header: `tmr_a/b/c[15:0]`, `cfg0`, `cfg1`) |
| `120..239` | `[1919:960]` | **Engine 1** (120 bytes) |
| `240..359` | `[2879:1920]` | **Engine 2** (120 bytes) |
| `360..479` | `[3839:2880]` | **Engine 3** (120 bytes) |
| `480..485` | `[3887:3840]` | **Wire Codec 0** (6 bytes: `crc_poly[31:0]`, `wsel[2:0]`, `lsb`, `init_ones`, `xor_out`, `stuff_mode[1:0]`, `line_mode[1:0]`, `init_nrzi`, `enable`) |
| `486..491` | `[3935:3888]` | **Wire Codec 1** (6 bytes) |
| `492..495` | `[3967:3936]` | **Global Config**: byte 492 = `pin_oe_mask[7:0]`, byte 493 bit 0 = `trace_src` (`0`: `uio_in`, `1`: `safe_uio_oe`), bytes 494–495 reserved (`0`) |

**Per-Engine Header (`cfg0`, `cfg1`):**
* `cfg0`: `[0]` `eng_enable`, `[1]` `dir_msb`, `[3:2]` `tx_src_sel` (`0`=Host TX, `1`=TOK0, `2`=TOK1), `[5:4]` `rx_dst_sel` (`0`=Host RX, `1`=TOK0, `2`=TOK1), `[6]` `od_mode`, `[7]` `pp_bidir`.
* `cfg1`: `[2:0]` `init_out`, `[4:3]` `flag_sel` (which bit of `shared_flags[3:0]` feeds `flag_in`), `[6:5]` `codec_ev_sel` (`0`=`stuff_hit`, `1`=`crc_done`, `2`=`crc_zero`), `[7]` reserved.

---

## 5. Host SPI Command Map (`HOST_DATA_EN=1`, Mode 0, 2 Bytes/Transaction)

* **MISO Byte 0 (always):** `status_byte = {oe_fault, trace_done, host_rx_valid, !host_tx_full, tok0_valid, tok1_valid, eng1_active|eng3_active, eng0_active|eng2_active}`.
* **MOSI Byte 0 (`cmd`) & MISO Byte 1:**
  * `0x00`: Status poll only
  * `0x01`: Push MOSI Byte 1 → `HOST_TX` FIFO
  * `0x02`: Pop `HOST_RX` FIFO → MISO Byte 1
  * `0x03`: Simultaneous TX push + RX pop
  * `0x04`: Pop next byte from 64×16-bit `pin_trace` buffer (chronological oldest-to-newest, 128 bytes total)
  * `0x05` / `0x06`: Read `trace_trig_ts[7:0]` / `trace_trig_ts[15:8]`
  * `0x07`: Re-arm `pin_trace` & clear sticky `oe_fault`
  * `0x08`: Software-trigger `pin_trace`

---

## 6. Hardware Safety Guarantees (Formally Verified)

1. **Unconditional Open-Drain Dominance (`fv_ma_engine`, SymbiYosys `PROVE` k-induction):** Whenever `od_mode == 1`, `bidir_out` is hard-gated to `2'b00` even if `pp_bidir == 1` is simultaneously set in a malformed bitstream.
2. **Global Pin-Ownership Guard (`project.v`, `test_12`):** `uio_oe = cfg_en ? 8'd0 : (raw_uio_oe & pin_oe_mask)`. Any masked drive attempt is suppressed before reaching the pads and latches sticky `oe_fault` (`status[7]`).
3. **Differential Pair & SE0 Safety (`fv_wire_codec`, SymbiYosys `PROVE` k-induction):** In NRZI differential and Manchester differential modes, active `wire_out[1:0]` is strictly complementary (`wire_out[1] == ~wire_out[0]`), and `raw_out[2] == 1` unconditionally forces `2'b00` (clean USB SE0 / 10BASE-T `TP_IDL`).
4. **Trace Freeze-on-Done (`fv_pin_trace`, SymbiYosys `PROVE` `abc pdr`):** Once 32 post-trigger samples complete (`done == 1`), `wr_ptr` and `trig_ts` freeze completely until explicit `rearm`, `cfg_hold`, or `rst_n`.

---

## 7. Silicon PPA Signoff History

<!-- PPA_TABLE_START -->
| Milestone | Stdcell Util | Stdcell Count | Slow Corner (`1.08V, 125C`) Setup Slack / Fmax | Fast Corner (`1.32V, -40C`) Hold Slack | DRC / LVS / Ant | Post-PnR GLS (`GATES=yes`) |
|---|---|---|---|---|---|---|
| **v0.5 Baseline** (2 engines, Run `#4`, tag `v0.5-baseline-gls`) | **18.53%** | 10,921 | **+7.08 ns** (`77.40 MHz`) | **+0.103 ns** | **0 / 0 / 0** | **8/8 PASS** (local + CI) |
| **v1.0 Quad** (4 engines + `wire_codec` + `pin_trace`, Run `#5`) | **54.73%** | 34,942 | **+2.73 ns** (`57.92 MHz`) | **+0.098 ns** | **0 / 0 / 0** | **13/13 local + 12/12 CI PASS** |
<!-- PPA_TABLE_END -->
