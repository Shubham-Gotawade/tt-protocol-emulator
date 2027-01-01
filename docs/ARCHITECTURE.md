# Rulewire — Architecture, 58-Bit ISA & Partial Reconfiguration Specification

**Top Module:** `tt_um_shubham_gotawade_proto` · **Target:** IHP 130nm CMOS5L (`ihp-sg13cmos5l`, `8×4` tiles, `1.208 mm²`) · **Clock:** `60.0 MHz` (`16.667 ns`) all-corner signoff · **Storage:** 100% pure synchronous DFFs (0 latches, 0 SRAM macros).

---

## 1. Architectural Thesis

Rulewire models a physical wire protocol as a **reactive match-action pipeline**, inspired by line-rate network switch ASICs rather than microcontrollers:

1. **Zero Program Counter:** Four independent engines (`ENG0..ENG3`) evaluate **64 parallel 58-bit rules every clock cycle** (`4 × 16` rules). No instruction fetch, no pipeline stalls, and zero branch jitter (`1 cycle = 16.667 ns` worst-case reaction).
2. **Protocol-Agnostic Wire Framing (`wire_codec.v`):** ENG0 and ENG1 each attach to a bidirectional framing lane providing programmable CRC-5/8/15/16/32, TX/RX bit-stuffing and destuffing, NRZI/Manchester line coding, a 16-bit fractional NCO, and an 8-bit edge-resync hardware DPLL. Zero protocol FSMs are hardcoded in RTL.
3. **Hitless Per-Engine Partial Reconfiguration (`reconfig_guard`):** Eliminates the traditional DFF-capacity ceiling without spending ~200,000 µm² on an SRAM macro. Any single engine (`126 B`) or engine+codec pair (`134 B`) can be hot-swapped live via SPI `cmd 0x09` while the remaining 3 engines, all 4 FIFOs, DPLLs, `shared_flags`, and `pin_trace` keep running uninterrupted at 60.0 MHz.

---

## 2. Partitioned 524-Byte (`4,192`-Bit) Configuration Chain

The synchronous shift register `cfg_chain[4191:0]` is partitioned on exact byte boundaries with 7 independent shift-enables and 6 single-bit boundary muxes:

| Bit Range | Byte Range | Size | Block | `cmd 0x09` Targets Shifting This Slice |
|---|---|---|---|---|
| `[1007:0]` | `0..125` | 126 B | **Engine 0** (`16 × 58b` rules + 80b config) | `0` (Full), `1` (`ENG0`), `5` (`ENG0+WC0`) |
| `[2015:1008]` | `126..251` | 126 B | **Engine 1** (`16 × 58b` rules + 80b config) | `0` (Full), `2` (`ENG1`), `6` (`ENG1+WC1`) |
| `[3023:2016]` | `252..377` | 126 B | **Engine 2** (`16 × 58b` rules + 80b config) | `0` (Full), `3` (`ENG2`) |
| `[4031:3024]` | `378..503` | 126 B | **Engine 3** (`16 × 58b` rules + 80b config) | `0` (Full), `4` (`ENG3`) |
| `[4095:4032]` | `504..511` | 8 B | **Wire Codec 0** (CRC/stuff/line/DPLL/NCO) | `0` (Full), `5` (`ENG0+WC0`) |
| `[4159:4096]` | `512..519` | 8 B | **Wire Codec 1** (CRC/stuff/line/DPLL/NCO) | `0` (Full), `6` (`ENG1+WC1`) |
| `[4191:4160]` | `520..523` | 4 B | **Global** (`pin_oe_mask`, `trace_src`, `auto_trig_*`) | `0` (Full only — protected from live partial shifts) |

### Hitless Partial Reconfiguration Isolation (`reconfig_guard`)
- **Reset Default (`cfg_target = 0`):** Full 524-byte legacy load; clears FIFOs, `shared_flags`, `oe_fault`, and `pin_trace`, and forces `uio_oe = 8'h00`. Illegal target `7` is hardware-clamped to `0`.
- **Live Partial Load (`cfg_target = 1..6`):**
  - Only the targeted engine enters `cfg_hold=1` (resetting to `state=0` when `cfg_en` drops) and has its 2 bidirectional `uio_oe` bits forced to `2'b00`.
  - Dedicated outputs (`uo[2:0]` for ENG0, `uo[5:3]` for ENG1) are frozen by `eng0_out_hold` / `eng1_out_hold` registers during the shift so external wires see **zero glitches**.
  - All 4 FIFOs (`HOST_TX`, `HOST_RX`, `TOK0`, `TOK1`), non-targeted `shared_flags` bits, non-targeted engines/DPLLs, and `pin_trace` remain live at 60.0 MHz.
  - All invariants above are mathematically proved via unbounded SymbiYosys k-induction in `formal/fv_partial_reconfig.v`.

---

## 3. 58-Bit Match-Action Rule Encoding & 60.0 MHz Timing Closure

Each engine holds 16 rules of **58 bits** (`30-bit` match predicate + `28-bit` action vector) plus **80 bits** of per-engine configuration (`tmr_a/b/c`, `match_val`, `match_mask`, `tx_src_fifo`, `rx_dst_fifo`, `flag_sel`, `codec_ev_sel`, `tmr_src`, `od_mode`, `dir_msb`, `init_out`, `enable`):

- **Match Predicate (30 bits):** Exact 4-bit `state`, 2-bit pin selector + pin level/edge mask, `tmr_zero`, `cnt_zero`, `tx_valid`, `shift_bit`, `shared_flags[flag_sel]`, `codec_ev`, and **1-cycle masked `byte_eq`** (`((shift_reg ^ match_val) & match_mask) == 8'd0`).
- **Action Vector (28 bits):** `next_state[3:0]`, `out0/1/2` ops (hold/0/1/shift_bit/crc_out/stuff_val), `oe0/1` ops, `tmr_op` (hold/load A/B/C), `cnt_op` (hold/load8/load7/dec), `shift_op` (hold/load_tx/shift_out/shift_in/push_rx/load_tx_and_shift/push_rx_bit), `wire_op` (CRC step/shift_out/reset), `flag_op` (set/clr/trace_trig), and `stuff_inject`.

### Timing Closure Surgery (`16.667 ns` All-Corner Signoff)
1. **Balanced Depth-4 `4×4` Hierarchical One-Hot Priority Tree:** Splits the 16 rule hits into four 4-rule groups with parallel local one-hot encoders and a 4-way group selector, slashing priority depth from 16 cascaded muxes to 4 levels.
2. **Pre-Registered Zero Predicates:** `tmr_zero_r`, `cnt_zero_r`, `crc_zero_r`, and `crc_done_r` are evaluated on the prior clock edge (`tmr == 16'd1 && dec`), removing wide 16-bit comparators from the rule-match critical path.
3. **Result:** Worst-case slow corner (`1.08 V, 125 °C`) closes at **66.82 MHz (`+1.701 ns` setup, `+0.596 ns` hold)**; typical reaches **105.04 MHz**; fast reaches **155.31 MHz**.

---

## 4. Bidirectional Wire Codecs (`wire_codec.v`)

Attached to ENG0 and ENG1 (8 bytes of configuration each):
- **Programmable CRC Engine:** Arbitrary 32-bit polynomial, width select (`5, 8, 15, 16, 32` bits), LSB/MSB reflection, all-0 or all-1 init, optional final XOR-out invert. `crc_reset` resets CRC state while **preserving DPLL lock**.
- **TX/RX Bit-Stuffer & Destuffer:** Mode `1` = USB `6×1`, Mode `2` = CAN `5-same`, Mode `3` = HDLC `5×1`.
- **Line Coder:** Bypass, differential NRZI + SE0, differential IEEE 802.3 Manchester, single-ended NRZI.
- **Fractional NCO (`rx_mode = 0`):** 16-bit phase accumulator (`rate_cfg`) generating exact baud ticks (e.g., 921,600 baud from 60.0 MHz).
- **8-Bit Edge-Resync Hardware DPLL (`rx_mode = 1..3`):** `1` = NRZ (CAN 1 Mbps), `2` = NRZI (USB LS 1.5 Mbps), `3` = **75%-blanked IEEE 802.3 Manchester** (10.000 Mbps 10BASE-T RX).

---

## 5. FIFOs, On-Chip Logic Analyzer & Hardware Safety

- **FIFOs (`sync_fifo.v`):** `HOST_TX` (16 B), `HOST_RX` (16 B), `TOK0` (8 B), `TOK1` (8 B) with 1-cycle cross-engine `shared_flags[3:0]`.
- **4-Mode `64×16` `pin_trace.v`:** Captures 32 pre-trigger + 32 post-trigger samples plus 16-bit timestamp:
  - `trace_src = 0`: Raw wire pins (`uio_in`, `eng1_out`, `eng0_out`, `ui_in[5:4]`)
  - `trace_src = 1`: Active `safe_uio_oe` + outputs
  - `trace_src = 2`: **Live Rule Profiler** `{e1_state, e1_win_rule, e0_state, e0_win_rule}`
  - `trace_src = 3`: Hardware telemetry (`oe_fault`, `shared_flags`, `crc_zero`, `stuff_hit`, `byte_eq`, engine activity)
  - Armed by any rule `flag=trace_trig`, SPI `cmd 0x08`, `auto_trig_oe` (on `oe_violation`), or `auto_trig_flag0` (on `e0_fset`).
- **Dual-Layer Electrical Safety:** Unconditional open-drain interlock (`od_mode=1` hard-forces `bidir_out=2'b00`), `pin_oe_mask` with sticky `oe_fault`, `reconfig_guard` per-slice Hi-Z, plus 6 compile-time static hazard checks in `tools/p4c.py`.
