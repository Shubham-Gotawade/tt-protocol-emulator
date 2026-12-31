# Micro-P4 v1.0 Quad — Architecture & ISA Specification

> **Target Silicon:** IHP 130nm CMOS5L (`ihp-sg13cmos5l`) · `8×4` Tiny Tapeout Tiles (`1.208 mm²` core) · `60.0 MHz` nominal clock · Zero SRAM macros (`100%` standard cells)
> **Interactive 3D GDS Layout:** [Open WebGL Silicon Viewer ↗](https://shubham-gotawade.github.io/tt-protocol-emulator/)

<p align="center">
  <img src="assets/architecture.svg" alt="Micro-P4 v1.0 Quad Microarchitecture" width="100%">
</p>

---

## 1. Design Philosophy & Architectural Trade-Offs

Micro-P4 Quad rejects both **hardcoded peripheral blocks** and **program-counter instruction fetch**. Instead, it implements a **4-engine Parallel Match-Action Wire Fabric** where every engine evaluates 16 hardware rules simultaneously every clock cycle, resolving ties deterministically by lowest rule index (`0..15`).

### Honest Comparison: RP2040 PIO vs. TIA vs. Micro-P4 v1.0 Quad

| Architectural Dimension | RP2040 PIO | Triggered Instruction Arch (TIA) | **Micro-P4 v1.0 Quad (This ASIC)** |
|---|---|---|---|
| **Program Density** | **Best** (16-bit instructions, 32-word shared RAM) | Medium (predicate + op words) | Lower (56-bit parallel rules, 64 rules = 3,584 FFs) |
| **Multi-Event Reactivity** | Blocks sequentially on `WAIT` / `JMP` | Parallel trigger predicates | **1-cycle simultaneous match** across state, pin lvl/rise/fall, timer, counter, FIFO, shift bit, cross-engine flag, and codec event |
| **High-Speed Framing (10BASE-T / USB / CAN)** | Software bit-stuffing / external CPU CRC | Depends on functional units | **Dual protocol-agnostic `wire_codec` blocks** (CRC-5/8/15/16/32 + 5/6-bit stuffer + diff NRZI/Manchester) steered by 2-bit rule ops |
| **Zero-CPU Protocol Chaining** | Host DMA required between state machines | Inter-PE channels | **2× 8-byte Token FIFOs (`TOK0`/`TOK1`) + 1-cycle 4-bit `shared_flags[3:0]`** |
| **On-Silicon Observability** | External logic analyzer required | Debug scan | **Built-in 64×16-bit triggered `pin_trace` + 16-bit cycle timestamp** |
| **ASIC Routability (130nm `8×4`)** | N/A (custom 40nm MCU) | Complex crossbar | **Pure standard-cell (`54.73%` util, `0` DRC/LVS/Antenna, `0` SRAM macro walls)** |

---

## 2. Latency Budget & Synchronous Timing Precision (`60.0 MHz` = `16.667 ns/cycle`)

### Reactive Pin-to-Pin Latency (External Input → Synchronized Reaction)
| Pipeline Stage | Delay | Notes |
|---|---|---|
| Input pad + Tiny Tapeout mux | `~5.0 ns` | Standard TT shuttle mux routing |
| 2-FF metastability synchronizer + edge detect | `33.3 – 50.0 ns` | 2–3 clock cycles (`sync1 → sync2 → sync3`) |
| Parallel 16-rule match + lowest-index priority + registered action | `16.67 ns` | Single-cycle deterministic update |
| Output pad + Tiny Tapeout mux | `~5.0 ns` | Registered output (`wire_codec` combinational mux) |
| **Total Reactive Pin-to-Pin Latency** | **`~60 – 77 ns`** | Clean for 115.2k UART, MHz SPI, 100/400 kHz I2C, 1-Wire |

### Synchronous TX Precision (`0`-Cycle Jitter)
| Protocol | Timer Reload (`tmr_a` / `tmr_b`) | Exact Cycle Count | Effective Rate @ 60.000 MHz | Frequency Error |
|---|---|---|---|---|
| **IEEE 802.3 10BASE-T TX** | `tmr_a = 2` | `3` cyc / half-bit (`50.00 ns`) | **`10.000 Mbps`** | **`0.00%`** |
| **USB 1.1 Low-Speed TX** | `tmr_a = 39`, `tmr_b = 79` | `40` cyc / bit, `80` cyc SE0 | **`1.5000 Mbps`** | **`0.00%`** |
| **CAN 2.0A TX** | `tmr_a = 59` | `60` cyc / bit (`1,000 ns`) | **`1.000 Mbps`** | **`0.00%`** |
| **WS2812B LED** | `tmr_a = 23`, `tmr_b = 47`, `tmr_c = 50` | `24` cyc `T0H` / `48` cyc `T1H` | **`800.0 kHz`** | **`0.00%`** |
| **UART 115,200 baud** | `tmr_a = 259`, `tmr_b = 520` | `521` cyc / bit (`8.683 µs`) | **`115,163 baud`** | **`-0.03%`** |

---

## 3. Frozen 56-Bit Rule Word & 496-Byte Serial Bitstream

<p align="center">
  <img src="assets/rule_isa.svg" alt="56-Bit Rule Word and 496-Byte Serial Bitstream Map" width="100%">
</p>

### 3.1 Rule Bitfield Reference (`16 Rules × 4 Engines = 64 Parallel Rules`)

Each rule occupies **7 bytes** (little-endian) inside its engine's 120-byte slice:

| Bits | Field | Encoding / Hardware Semantics |
|---|---|---|
| `[13:0]` | `match` | `{codec_ev, flag_in, valid(1), pin_fall, pin_rise, pin_lvl, shift_bit, tx_valid, cnt_zero, tmr_zero, state[3:0]}` |
| `[27:14]` | `mask` | Rule matches iff `match[11] == 1` and `(events & mask) == (match & mask)` |
| `[31:28]` | `next_state` | 4-bit next state register (`0..15`) |
| `[33:32]` | `out0_op` | `00`=hold, `01`=0, `10`=1, `11`=`eff_shift_bit` (overridden by `stuff_inject` or `wire_op=crc_out`) |
| `[35:34]` | `out1_op` | `00`=hold, `01`=0, `10`=1, `11`=toggle |
| `[37:36]` | `out2_op` | `00`=hold, `01`=0, `10`=1, `11`=toggle |
| `[39:38]` | `oe0_op` | `00`=hold, `01`=release(`0`), `10`=pull(`1`), `11`=open_drain(`~eff_shift_bit`) |
| `[41:40]` | `oe1_op` | `00`=hold, `01`=release(`0`), `10`=pull(`1`), `11`=toggle |
| `[43:42]` | `tmr_op` | `00`=decrement if `>0`, `01`=load `TMR_A`, `10`=load `TMR_B`, `11`=load `TMR_C` |
| `[45:44]` | `cnt_op` | `00`=hold, `01`=load `8`, `10`=decrement if `>0`, `11`=load `7` |
| `[48:46]` | `shift_op` | `000`=nop, `001`=load TX & pop, `010`=shift out, `011`=shift in, `100`=shift io, `101`=push RX, `110`=`load_tx_shift` (zero-gap pop + emit first bit + pre-shift), `111`=push `{7'b0, win_plvl}` |
| `[50:49]` | `pin_sel` | `00`=`IN0`, `01`=`IN1`, `10`=`BIDIR0`, `11`=`BIDIR1` |
| `[52:51]` | `wire_op` | `00`=nop, `01`=`crc_step`, `10`=`crc_out` (shift next CRC bit), `11`=`crc_reset` |
| `[54:53]` | `flag_op` | `00`=nop, `01`=set `shared_flags[eng_id]`, `10`=clear `shared_flags[eng_id]`, `11`=pulse `pin_trace` trigger |
| `[55]` | `stuff_inject` | `1`=drive `codec_stuff_val` on `out0` & update stuffer/NRZI without stepping CRC |

### 3.2 Per-Engine Header & Global Configuration (`3,968 Bits = 496 Bytes`)

| Byte Range | Bit Range | Block | Layout |
|---|---|---|---|
| `0..119` | `[959:0]` | **Engine 0** | `16 × 7B` rules + `tmr_a/b/c[15:0]` + `cfg0` + `cfg1` |
| `120..239` | `[1919:960]` | **Engine 1** | Identical 120-byte slice |
| `240..359` | `[2879:1920]` | **Engine 2** | Identical 120-byte slice |
| `360..479` | `[3839:2880]` | **Engine 3** | Identical 120-byte slice |
| `480..485` | `[3887:3840]` | **Wire Codec 0** | `crc_poly[31:0]`, `{stuff_mode[1:0], xor_out, init_ones, lsb, wsel[2:0]}`, `{4'b0, enable, init_nrzi, line_mode[1:0]}` |
| `486..491` | `[3935:3888]` | **Wire Codec 1** | Identical 6-byte codec config |
| `492..495` | `[3967:3936]` | **Global Config** | Byte 492 = `pin_oe_mask[7:0]`, Byte 493[0] = `trace_src` (`0`: `uio_in`, `1`: `safe_uio_oe`), Bytes 494–495 = `0x00` |

* **`cfg0`:** `[0]` `eng_enable`, `[1]` `dir_msb` (`0`=LSB, `1`=MSB), `[3:2]` `tx_src_sel` (`0`=Host TX, `1`=TOK0, `2`=TOK1), `[5:4]` `rx_dst_sel` (`0`=Host RX, `1`=TOK0, `2`=TOK1), `[6]` `od_mode`, `[7]` `pp_bidir`.
* **`cfg1`:** `[2:0]` `init_out`, `[4:3]` `flag_sel` (selects `shared_flags[flag_sel]` → `flag_in`), `[6:5]` `codec_ev_sel` (`0`=`stuff_hit`, `1`=`crc_done`, `2`=`crc_zero`), `[7]` reserved.

---

## 4. Pinout & Host SPI Protocol

### 4.1 24-Pin Tiny Tapeout Allocation

| Pin Group | Pins | Assignment | Notes |
|---|---|---|---|
| **Host SPI** | `ui[3:0]` | `ui[0]`=`HOST_CFG_EN`, `ui[1]`=`HOST_SCLK`, `ui[2]`=`HOST_MOSI`, `ui[3]`=`HOST_DATA_EN` | 2-FF synchronized inside ASIC |
| **Host Return** | `uo[7:6]` | `uo[6]`=`HOST_MISO`, `uo[7]`=`HOST_IRQ` (`host_rx_valid \| trace_done \| oe_fault`) | Mode 0 SPI return + status interrupt |
| **Protocol Inputs** | `ui[7:4]` | `ui[4]`=`E0_IN0`, `ui[5]`=`E0_IN1`, `ui[6]`=`E1_IN0`, `ui[7]`=`E1_IN1` | Dedicated high-speed RX/MISO inputs |
| **Wire Codec Outputs** | `uo[5:0]` | `uo[2:0]`=Engine 0 / `wire_codec 0`, `uo[5:3]`=Engine 1 / `wire_codec 1` | 10BASE-T diff, USB D-/D+/SE0, CAN, UART/SPI |
| **Bidirectional I/O** | `uio[7:0]` | `uio[1:0]`=ENG0, `uio[3:2]`=ENG1, `uio[5:4]`=ENG2, `uio[7:6]`=ENG3 | Protected by `od_mode` interlock & `pin_oe_mask` |

### 4.2 Host SPI Data & Trace Commands (`HOST_DATA_EN = 1`, Mode 0, 16-Bit Transfer)

Every 2-byte transfer shifts out **`status_byte`** on MISO Byte 0:
`status_byte = {oe_fault, trace_done, host_rx_valid, !host_tx_full, tok0_valid, tok1_valid, eng1_active|eng3_active, eng0_active|eng2_active}`

| `cmd` (MOSI Byte 0) | MOSI Byte 1 | MISO Byte 1 | Hardware Action |
|---|---|---|---|
| `0x00` | `0x00` | `0x00` | Poll live `status_byte` only |
| `0x01` | `tx_data` | `0x00` | Push `tx_data` → `HOST_TX` FIFO |
| `0x02` | `0x00` | `rx_data` | Pop `HOST_RX` FIFO → MISO Byte 1 |
| `0x03` | `tx_data` | `rx_data` | Simultaneous `HOST_TX` push + `HOST_RX` pop |
| `0x04` | `0x00` | `trace_byte` | Pop next chronological byte from 64×16-bit `pin_trace` buffer (128 bytes total) |
| `0x05` / `0x06` | `0x00` | `ts[7:0]` / `ts[15:8]` | Read 16-bit cycle timestamp captured at `pin_trace` trigger |
| `0x07` | `0x00` | `0x00` | Re-arm `pin_trace` and clear sticky `oe_fault` |
| `0x08` | `0x00` | `0x00` | Software-trigger `pin_trace` capture immediately |

---

## 5. Formally Proved Hardware Safety Interlocks

Four electrical and operational safety guarantees are enforced unconditionally in silicon and mathematically verified in [`docs/VERIFICATION.md`](VERIFICATION.md):

1. **Unconditional Open-Drain Dominance (`fv_ma_engine`, unbounded k-induction):** Whenever `od_mode == 1`, `bidir_out` is forced to `2'b00` even if `pp_bidir == 1` is simultaneously set in a malformed bitstream—making push-pull bus contention on I2C or 1-Wire physically impossible.
2. **Global Pin-Ownership Guard (`project.v`, `test_12`):** `safe_uio_oe = cfg_en ? 8'h00 : (raw_uio_oe & pin_oe_mask)`. Unauthorized drives are suppressed before the output pads and latch sticky `oe_fault` (`status[7]`).
3. **Differential Pair & SE0 Safety (`fv_wire_codec`, unbounded k-induction):** In NRZI differential and Manchester differential modes, active `wire_out[1:0]` is strictly complementary (`wire_out[1] == ~wire_out[0]`), and asserting `raw_out[2] == 1` unconditionally forces `2'b00` (clean USB SE0 / 10BASE-T `TP_IDL`).
4. **Trace Freeze-on-Done (`fv_pin_trace`, unbounded `abc pdr`):** Once 32 post-trigger samples complete (`done == 1`), `wr_ptr` and `trig_ts` freeze completely until explicit `rearm`, `cfg_hold`, or `rst_n`.

---

## 6. Silicon PPA Signoff History (`ihp-sg13cmos5l`, `8×4` Tiles)

<!-- PPA_TABLE_START -->
| Milestone | Stdcell Util | Stdcell Count | Slow (`1.08V, 125°C`) Fmax / Setup | Typical (`1.20V, 25°C`) Fmax | Fast (`1.32V, -40°C`) Hold | Total Power | DRC / LVS / Ant | Post-PnR GLS (`GATES=yes`) |
|---|---|---|---|---|---|---|---|---|
| **v0.5 Baseline** (2 engines, Run `#4`, `v0.5-baseline-gls`) | **18.53%** | 10,921 | **77.40 MHz** (`+7.08 ns`) | **124.2 MHz** | **+0.103 ns** | 8.18 mW | **0 / 0 / 0** | **8/8 PASS** (local + CI) |
| **v1.0 Quad** (4 engines + `wire_codec` + `pin_trace`, Run `#7`, `v1.0-rtl-freeze`) | **54.73%** | 34,942 | **57.92 MHz** (`+2.73 ns` @ 20 ns) | **91.67 MHz** | **+0.098 ns** | 23.58 mW | **0 / 0 / 0** | **13/13 local + 13/13 CI PASS** |
<!-- PPA_TABLE_END -->
