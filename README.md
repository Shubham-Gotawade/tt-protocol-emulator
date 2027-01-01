# Rulewire

### A 60.0 MHz PC-Less Match-Action Protocol ASIC with Hitless Per-Engine Partial Reconfiguration

**Jane Street × Tiny Tapeout (`ttihp27a`) · IHP 130nm CMOS5L (`8×4` tiles, `1.208 mm²`) · Top Module: `tt_um_shubham_gotawade_proto`**

> **One-sentence thesis:** Rulewire replaces microcontroller instruction fetch and SRAM arbitration jitter with **4 parallel 16-rule × 58-bit match-action engines** (`64 rules/cycle` @ `60.0 MHz`), paired with **dual bidirectional DPLL/NCO/CRC/bit-stuffing wire codecs**, **1-cycle masked byte matchers**, **hardware wire breakpoints + Live Rule Profiler**, and **FPGA-style Hitless Per-Engine Partial Reconfiguration** (`126 B` live swaps with zero downtime and zero SRAM macros).

---

## Why Rulewire? (Architectural Comparison)

Protocol emulators typically fall into two traps: fixed-function peripherals that fail on unplanned post-silicon protocols, or CPU/SRAM-fetch engines whose sequential fetch loops struggle with sub-microsecond wire reactions (10BASE-T Manchester recovery, CAN in-bit hardware ACK, inline wire firewalling).

| Architectural Dimension | RP2040 PIO | SRAM-Backed Fetch Emulators | **Rulewire (This ASIC)** |
|---|---|---|---|
| **Control Model** | 4 sequential PC state machines | Sequential fetch from 2–8 KB SRAM | **Zero PC · 64 parallel 58-bit rules evaluated every 16.67 ns** |
| **Worst-Case Wire Reaction** | Multi-cycle branch + poll | Fetch/arbitration latency | **Deterministic 1 cycle (`16.667 ns`), 0 branch jitter** |
| **High-Speed PHY Framing** | Software CRC & bit-stuffing | Often software or TX-only | **2× bidirectional `wire_codec` (CRC-5/8/15/16/32, USB/CAN/HDLC stuff/destuff, NRZI/Manchester, 16b NCO, 75%-blanked DPLL)** |
| **Multi-Stage Protocol Depth** | 32 instructions/block | Bounded by SRAM macro size | **Unbounded via Hitless Partial Reconfig (`cmd 0x09`: 126 B / 134 B live slice swap while 3 engines + FIFOs stay live)** |
| **On-Chip Debug** | External logic analyzer | External / trace buffer | **4-mode `64×16` `pin_trace` + Live Rule Profiler `{e1_st,e1_r,e0_st,e0_r}` + `auto_trig_flag0` wire breakpoint** |
| **Electrical Safety** | Software-configured pins | Varies | **Formally proved `od_mode` interlock + `pin_oe_mask` + sticky `oe_fault` + `reconfig_guard` + 6/6 static `p4c` checks** |
| **Physical Signoff (`8×4` IHP 130nm)** | Custom 40 nm MCU | Macro keepouts + Magic DRC waivers | **100% pure synchronous DFF stdcells · 0 latches · 0 SRAM waivers · All-corner 60 MHz signoff** |

---

## 60-Second Judge Quickstart

### Track A — Zero-Dependency Compiler, Static Timing Certificate & Bring-Up Dry-Run (`< 2 s`, Python 3 stdlib only)

```bash
# 1. Compile all .dsl programs to exact 524-byte bitstreams, prove 6/6 static electrical
#    hazards are rejected pre-silicon, and verify golden models:
python3 tools/selftest.py

# 2. Emit Static Deterministic Timing & Electrical Safety Certificates across all 21 repo protocols:
python3 tools/rulewire_cert.py --all

# 3. Export a 126-byte hitless partial reconfiguration slice (SPI cmd 0x09 target=1):
python3 tools/rulewire_cert.py programs/wire_firewall.dsl --slice eng0 -o /tmp/fw_eng0.hex

# 4. Dry-run the RP2350 MicroPython demo-board loader, partial hot-swap, and Pin-Trace renderer:
python3 host/tt_runner.py --dry-run
```

### Track B — Full Silicon Verification Stack (inside Tiny Tapeout / IIC-OSIC-TOOLS `eda` container)

```bash
# Verilator -Wall (0 warnings) + 10/10 SymbiYosys formal PROVE/COVER + 23/23 Cocotb RTL + 26/26 (100%) Mutation Kill:
make lint
make formal
make -C test -B
python3 tools/mutate.py

# Post-PnR Gate-Level Simulation on the routed ihp-sg13cmos5l netlist:
make -C test GATES=yes
```

---

## Flagship Hardware Demos (Zero Hardcoded Protocol FSMs)

Every protocol compiles from human-readable `.dsl` to a **524-byte** full image (or **126 B / 134 B** live hot-swap slice). Across the repository and extended verification harness, **37 protocols** compile and pass **39/39 Cocotb tests**, with **16/16 real 60.0 MHz RTL VCDs** independently decoded by third-party `sigrok-cli`.

| Flagship Demo | `.dsl` Program | Verified Silicon Capability |
|---|---|---|
| **10.000 Mbps 10BASE-T Loopback** | `ethernet_10baset_loopback.dsl` | ENG0 Manchester TX + CRC-32 → ENG1 75%-blanked HW DPLL + 1-cycle SFD `0xD5` `byte_eq` + Live Rule Profiler (`16` unique states) |
| **Zero-Downtime Wire Firewall Hot-Patch** | `wire_firewall.dsl` + `test_pr1` | ENG0 drops forbidden `0xDE`, fires `auto_trig_flag0` breakpoint; host live-swaps `0xDE → 0xAD` (126 B) while ENG1 transmits UART with **0 bit errors & 0 glitches** |
| **Unbounded 3-Stage Ping-Pong Paging** | `test_pr2` | Pages 3 live protocol stages across `ENG0 → ENG1 → ENG0` via `cmd 0x09` while preserving `TOK0`/`TOK1`/`HOST_RX` and active pins |
| **CAN 2.0A 1 Mbps In-Bit HW ACK** | `can_rx_inbit_ack.dsl` | ENG0 NRZ DPLL + 5-same destuffer → `TOK0` → ENG1 live CRC-15 → ENG0 drives dominant ACK inside the ACK slot (0 ACK on corrupted frame) |
| **USB 1.1 Low-Speed 1.5 Mbps RX/TX** | `usb_ls_rx.dsl`, `usb_ls_tx.dsl` | NRZI HW DPLL + 6×1 hardware bit-stuffing/destuffing + `byte_eq` SYNC `0x80` + CRC-16 + SE0 EOP (`sigrok` PASS) |
| **I2C Target Clock-Stretch + Master R/W** | `i2c_target_stretch.dsl`, `i2c_master.dsl` | Unconditional `od_mode` open-drain interlock, 1-cycle 7-bit address match (`0x52`), 225-cycle hardware SCL stretch (`sigrok` PASS) |
| **SPI Flash Target (`0x9F` JEDEC ID)** | `spi_flash_target.dsl`, `spi_mode0..3.dsl` | 1-cycle opcode `byte_eq` returning `0xEF 0x40 0x18` (`sigrok` `spiflash` PASS) + all 4 SPI CPOL/CPHA modes |
| **Fractional NCO 921.6k UART Burst** | `uart_nco_921600_tx.dsl` | 16-bit fractional NCO (`rx_mode=0`) draining full 16-byte `HOST_TX` FIFO (`b'RULEWIRE_60MHZ!!'`, `sigrok` PASS) |
| **Unplanned Post-Silicon Diversity** | `ws2812b.dsl`, `onewire_master.dsl`, `quad_concurrent.dsl`, + 16 extended | WS2812B 800 kHz, 1-Wire R/W, JTAG TAP, I2S Stereo PCM, DMX512-A, MIDI 31,250 baud (0.000% error), Modbus RTU + HW CRC-16, PS/2 odd parity, NEC IR, HDLC/AX.25, Wiegand RFID |

---

## 6-Layer Verification Pyramid

| Layer | Tool / Harness | Verified Result |
|---|---|---|
| **1. Static Compiler & Timing Guard** | `tools/p4c.py` + `tools/rulewire_cert.py` | **6/6 electrical hazards caught** · **16.667 ns** worst-case reaction · **0** branch jitter |
| **2. Strict Lint** | Verilator 5.054 (`make lint`, `-Wall`) | **0 warnings** across all 5 RTL files (`tt_um_shubham_gotawade_proto` + `reconfig_guard`) |
| **3. Formal Proof & Reachability** | SymbiYosys (`make formal`, Yices2 + ABC PDR) | **10/10 PASS** (unbounded `PROVE` + `COVER` across `sync_fifo`, `ma_engine`, `wire_codec`, `pin_trace`, and `reconfig_guard`) |
| **4. Directed RTL + Post-PnR GLS** | Cocotb + Icarus Verilog (`test/`) | **23/23 CI** (`test`, `test_rulewire`, `test_partial_reconfig`) + **16/16 extended** = **39/39 PASS** |
| **5. Anti-Vacuity Mutation & Fuzzing** | `tools/mutate.py` + `test_lockstep_100.py` | **26/26 (100.0%) mutants KILLED** · **100/100 fuzz seeds** (**237,500 cycles**, **0** pin mismatches) |
| **6. Independent Third-Party Decode** | `sigrok-cli` on real 60.0 MHz RTL VCDs | **16/16 PASS** (UART, NCO 921.6k, SPI, SPI Flash, I2C W/R/Target, JTAG, I2S, USB LS, DMX512, MIDI, Modbus, PS/2, WS2812B, Wiegand) |

---

## Multi-Corner Silicon Signoff (`ihp-sg13cmos5l`, `8×4` Tiles, `1.208 mm²`)

Timing closure at **60.0 MHz (`16.667 ns`)** across all PVT corners is achieved by replacing a linear 16-rule priority chain with a balanced **depth-4 `4×4` hierarchical one-hot priority tree** and pre-registering `tmr_zero_r`, `cnt_zero_r`, `crc_zero_r`, and `crc_done_r`.

| Corner | PVT Conditions | Achieved Fmax | Setup Slack (@ 16.667 ns) | Hold Slack |
|---|---|---|---|---|
| **Slow (SS)** | `1.08 V, 125 °C` | **66.82 MHz** | **`+1.701 ns`** | **`+0.596 ns`** |
| **Typical (TT)** | `1.20 V, 25 °C` | **105.04 MHz** | **`+7.146 ns`** | **`+0.280 ns`** |
| **Fast (FF)** | `1.32 V, -40 °C` | **155.31 MHz** | **`+10.228 ns`** | **`+0.104 ns`** |

- **Physical Baseline (`a6628ad`, GDS Run `#52961557830`):** `63.39%` utilization · `44,608` standard cells · `765,896 µm²` cell area · `29.90 mW` typical power · **0 Magic DRC / 0 Netgen LVS / 0 Antenna** · `20/20` CI Post-PnR GLS PASS. *(Final GDS re-signoff with `reconfig_guard` and `PL_TARGET_DENSITY_PCT=70` syncs directly into these tables upon completion.)*

---

## Honest Engineering Boundaries

1. **Digital 3.3 V CMOS I/O only:** Differential/analog PHYs (10BASE-T magnetics, USB 1.5 kΩ pull-up, CAN transceiver, I2C pull-ups) sit off-chip on standard Pmods.
2. **Per-engine rule table capacity (16 rules/engine):** Rather than adding an SRAM macro (which would cut the fabric from 4 engines to 2 and add fetch latency + DRC waivers), Rulewire executes 64 rules in parallel and scales beyond 16 rules via **Hitless Per-Engine Partial Reconfiguration** (`cmd 0x09`, 126 B / 134 B live slices, ~67 µs at 15 MHz SPI).
3. **2-FF input synchronizer latency:** External asynchronous wire inputs traverse a 2-cycle (`33.3 ns`) metastability synchronizer before hitting `ma_engine` and `wire_codec` DPLLs — cleanly handling up to 10 Mbps Manchester and 1–1.5 Mbps NRZ/NRZI without metastability failures.

---

## Repository & Documentation Index

- **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)** — Full microarchitecture, 58-bit rule ISA, timing-closure surgery, bidirectional `wire_codec`, and Hitless Partial Reconfiguration (`reconfig_guard`) specification.
- **[docs/DSL_GUIDE.md](docs/DSL_GUIDE.md)** — Rulewire DSL reference, `p4c.py` 6-class static safety verifier, `rulewire_cert.py` timing certificate & partial slice exporter.
- **[docs/VERIFICATION.md](docs/VERIFICATION.md)** — 6-layer verification report (Cocotb, SymbiYosys formal, 26-mutant anti-vacuity log, lockstep fuzzing, 16-protocol `sigrok-cli` ledger).
- **[docs/info.md](docs/info.md)** — Official Tiny Tapeout silicon datasheet.
- **[host/README_PMOD.md](host/README_PMOD.md)** — RP2350 demo-board bring-up, Pmod wiring, and `pin_trace` → VCD → `sigrok-cli` workflow.
