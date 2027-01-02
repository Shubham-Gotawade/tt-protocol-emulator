# Rulewire

### A 60.0 MHz PC-Less Match-Action Wire Fabric ASIC (`tt_um_shubham_gotawade_proto`)

**Tiny Tapeout `ttihp27a` · IHP 130nm CMOS5L (`8×4` tiles, `1.208 mm²`) · Frozen Silicon Tag: `v2.0-rulewire-silicon` (`978421e`) · [Interactive Silicon & Waveform Site](https://shubham-gotawade.github.io/tt-protocol-emulator/)**

Rulewire pairs **four parallel 16-rule × 58-bit match-action engines** (`64 rules/cycle` @ `60.0 MHz`, zero program counter) with **two bidirectional hardware framing codecs** (`wire_codec.v`: CRC-5/8/15/16/32, USB/CAN/HDLC bit-stuffing & destuffing, 16-bit fractional NCO, 8-bit edge-resync DPLL), **1-cycle masked byte comparators**, a **4-mode `64×16` `pin_trace` rule profiler**, and **hitless per-engine partial reconfiguration** (`reconfig_guard`, SPI `cmd 0x09`). Every storage element is a pure synchronous flip-flop—zero latches and zero SRAM macros.

---

## Reproducing Every Claimed Metric

Every `.dsl` program (`37` configurations across `18` distinct protocol families), Cocotb suite (`42` tests), unbounded SymbiYosys proof (`10/10`), mutation fault (`26/26`), 100-seed lockstep fuzzer, and 16-protocol `sigrok-cli` harness lives directly in this public repository.

### Track A — Zero-Dependency Replay (`< 3 s`, Python 3 stdlib only)

```bash
# Compiles all 37 public .dsl configs to 524 B, verifies 6/6 static electrical hazard rejections,
# emits 16.667 ns deterministic timing certificates for 37/37 programs, and dry-runs RP2350 bring-up:
make judge-replay
```

### Track B — Full Silicon Verification Stack (inside Tiny Tapeout / IIC-OSIC-TOOLS `eda` container)

```bash
make lint          # Verilator -Wall: 0 warnings across all 5 RTL files
make formal        # SymbiYosys (Yices2 + ABC PDR): 10/10 literal unbounded PROVE + COVER
make test-all      # 42/42 Cocotb RTL (23 CI + 16 extended + 3 external clock-drift DPLL tests)
make gls-all       # 42/42 Post-PnR Gate-Level Simulation on routed 43,989-cell netlist
make mutate        # 26/26 (100.0%) planted RTL faults killed (incl. reconfig_guard)
make fuzz          # 100/100 randomized lockstep seeds (237,500 cycles, 0 pin mismatches)
make sigrok        # 16/16 real 60.0 MHz RTL VCDs decoded by third-party sigrok-cli
```

---

## Architecture & Intentional Trade-Offs

| Dimension | RP2040 / RP2350 PIO | SRAM-Backed Fetch Emulators | **Rulewire (This ASIC)** |
|---|---|---|---|
| **Execution Model** | 4 sequential PC state machines | Sequential fetch from 2–8 KB SRAM | **Zero PC · 64 parallel 58-bit rules evaluated every 16.667 ns** |
| **Wire Reaction Latency** | Multi-cycle branch + poll | Fetch / arbitration latency | **1 cycle (`16.667 ns`), 0 branch jitter** |
| **Domain-Specific Framing** | Host SW CRC & bit-stuffing | SW or TX-only in many designs | **2× bidirectional `wire_codec` (CRC-5..32, USB/CAN/HDLC stuff/destuff, NRZI/Manchester, 16b NCO, 8b DPLL)** |
| **Live Policy Updates** | Halt & reload | Full reload | **Hitless `126 B` / `134 B` per-engine hot-swap (`cmd 0x09`, `reconfig_guard`, `~67.2 µs` @ 15 MHz SPI)** |
| **On-Chip Debug** | External analyzer | External / trace buffer | **`64×16` 4-mode `pin_trace` + Live Rule Profiler `{e1_st,e1_r,e0_st,e0_r}` + `auto_trig_flag0`** |
| **Electrical Safety** | Software-configured pins | Varies | **Formally proved `od_mode` interlock + `pin_oe_mask` + sticky `oe_fault` + `reconfig_guard` + 6/6 static `p4c` checks** |
| **130nm Physical Signoff** | 40 nm MCU | SRAM macro keepouts / PDN scripts | **100% pure synchronous DFF stdcells · 0 latches · 0 SRAM waivers · 10/10 Precheck · 71.70 MHz slow Fmax** |

---

## Protocol Coverage (18 Distinct Families · 37 Public `.dsl` Configurations)

| Protocol Family | Public `.dsl` Programs (`programs/`) | Verification Proof |
|---|---|---|
| **IEEE 802.3 10BASE-T (10 Mbps)** | `ethernet_10baset_tx.dsl`, `ethernet_10baset_full_tx.dsl`, `ethernet_10baset_loopback.dsl` | TX→RX on-chip loopback + **external RX at `+100 / -100 / +1,000 ppm`** (RTL + GLS) |
| **USB 1.1 Low-Speed (1.5 Mbps)** | `usb_ls_tx.dsl`, `usb_ls_rx.dsl` | NRZI DPLL + 6×1 stuff/destuff + SE0 + **`±1.5%` clock drift & jitter** (RTL + GLS + `sigrok`) |
| **CAN 2.0A (1.0 Mbps)** | `can_tx.dsl`, `can_rx_inbit_ack.dsl` | 5-same stuff/destuff + live CRC-15 + 1-cycle in-bit HW ACK at **`±1.2%` drift & jitter** (RTL + GLS) |
| **I2C (Master R/W + Target)** | `i2c_master.dsl`, `i2c_master_read.dsl`, `i2c_target_stretch.dsl` | Unconditional `od_mode`, 7-bit `byte_eq`, 225-cycle SCL clock stretch (`sigrok` 3/3) |
| **SPI (Modes 0–3, Slave, Flash)** | `spi_mode0..3.dsl`, `spi_slave.dsl`, `spi_flash_target.dsl` | All 4 CPOL/CPHA modes + 1-cycle `0x9F` JEDEC ID response (`sigrok` `spiflash`) |
| **UART & Fractional NCO** | `uart_tx.dsl`, `uart_rx.dsl`, `uart_nco_921600_tx.dsl`, `uart_rx_crc16_verify.dsl` | 115.2k + 921.6k NCO 16-byte burst (`+0.036%` error) + live CRC-16 check (`sigrok` 2/2) |
| **Industrial & Lighting** | `modbus_rtu_tx.dsl`, `dmx512_tx.dsl`, `hdlc_ax25_tx.dsl` | Modbus HW CRC-16, DMX512 `92 µs` BREAK + `12 µs` MAB, HDLC 5×1 stuffing (`sigrok` 2/2) |
| **Audio, Test & Legacy** | `i2s_audio_tx.dsl`, `jtag_master.dsl`, `midi_tx.dsl`, `ps2_device_tx.dsl`, `ps2_host_rx.dsl` | I2S stereo, IEEE 1149.1 JTAG TAP, exact 31,250 baud MIDI, PS/2 HW odd parity (`sigrok` 4/4) |
| **1-Wire, Pulse, IR & RFID** | `onewire_master.dsl`, `onewire_read_slot.dsl`, `ws2812b.dsl`, `nec_ir_tx.dsl`, `nec_ir_rx.dsl`, `wiegand26_tx.dsl` | Open-drain 1-Wire R/W, WS2812B 800 kHz, NEC IR TX/RX glitch filter, Wiegand-26 (`sigrok` 2/2) |
| **Bridges, Firewall & Live Swap** | `uart_to_spi_bridge.dsl`, `quad_concurrent.dsl`, `wire_firewall.dsl` (+ `test_pr1..3`) | Zero-downtime `126 B` firewall hot-patch (`0xDE → 0xAD`) mid-UART frame + 3-stage ping-pong paging (RTL + GLS) |

---

## Verification Matrix (Frozen Commit `978421e`)

| Layer | Command / Tool | Verified Result |
|---|---|---|
| **Static Compiler & Timing Cert** | `make judge-replay` (`tools/p4c.py`, `tools/rulewire_cert.py`) | **37/37** `.dsl` → `524 B` · **6/6** hazards rejected · **16.667 ns** worst-case latency |
| **Strict RTL Lint** | `make lint` (Verilator 5.054 `-Wall`) | **0 warnings** across all 5 RTL files (`sync_fifo`, `wire_codec`, `pin_trace`, `ma_engine`, `project`) |
| **Unbounded Formal Verification** | `make formal` (SymbiYosys: Yices2 + ABC PDR) | **10/10 PASS** — literal unbounded `PROVE` + `COVER` across all 5 units (incl. `sync_fifo` via `abc pdr` and `reconfig_guard`) |
| **Functional RTL & Post-PnR GLS** | `make test-all` / `make gls-all` (Cocotb + Icarus) | **42/42 RTL PASS** + **42/42 Post-PnR GLS PASS** on the routed `6.3 MB` (`43,989`-cell) netlist |
| **External Clock-Drift DPLL Stress** | `make test-drift` (`test/test_dpll_drift.py`, RTL + GLS) | **3/3 PASS** — USB LS `±1.5%` + `±16.7 ns` jitter, CAN `±1.2%` + jitter + HW ACK, decoupled external 10BASE-T `+100 / -100 / +1,000 ppm` |
| **Mutation Testing & Lockstep Fuzz** | `make mutate` / `make fuzz` | **26/26 (100.0%)** mutants killed · **100/100** seeds (**237,500 cycles**, **0** pin mismatches) |
| **Third-Party Protocol Decode** | `make sigrok` (`sigrok-cli` on real 60.0 MHz RTL VCDs) | **16/16 PASS** across 13 independent `libsigrokdecode` stacks |

---

## Final Physical Signoff (`ihp-sg13cmos5l`, `8×4` Tiles, `1.208 mm²`)

Signed off in **GDS Run `#53096002401`** (commit `978421e`, tag `v2.0-rulewire-silicon`, `PL_TARGET_DENSITY_PCT=70`). Worst-case 60.0 MHz (`16.667 ns`) closure is achieved via pre-registered zero flags (`tmr_zero_r`, `cnt_zero_r`, `crc_zero_r`, `crc_done_r`) and a depth-4 `4×4` hierarchical one-hot priority tree.

| Corner | PVT Conditions | Achieved Fmax | Setup Slack (@ 16.667 ns) | Hold Slack |
|---|---|---|---|---|
| **Slow (SS)** | `1.08 V, 125 °C` | **71.70 MHz** | **`+2.72 ns`** | **`+0.597 ns`** |
| **Typical (TT)** | `1.20 V, 25 °C` | **112.79 MHz** | **`+7.80 ns`** | **`+0.281 ns`** |
| **Fast (FF)** | `1.32 V, -40 °C` | **146.96 MHz** | **`+9.86 ns`** | **`+0.105 ns`** |

- **Physical Metrics (`#53096002401`):** **`62.96%`** utilization · **`43,989`** standard cells · **`760,702 µm²`** cell area · **`29.78 mW`** typical power · **`99`** antenna diodes · **0 Magic DRC / 0 Netgen LVS / 0 Antenna / 0 KLayout DRC** · **`10/10` Tiny Tapeout Precheck PASS**.

---

## Explicit Engineering Boundaries & Limitations

1. **Intentional domain-specific codec split:** Rather than claiming arbitrary PHY universality, Rulewire pairs a general 1-cycle match-action controller with two dedicated `wire_codec` blocks (CRC-5..32, USB/CAN/HDLC stuffing, NRZ/NRZI/Manchester DPLL, NCO). Unplanned framing schemes outside those primitives (e.g., 8b/10b or MLT-3) are bounded by the 16-rule/engine table budget.
2. **Partial reconfiguration latency (`67.2 µs @ 15 MHz SPI`):** A `126 B` live engine swap via `cmd 0x09` is slower than fast bus inter-frame gaps (9.6 µs 10BASE-T IFG, 3 µs CAN intermission). It is designed for **hitless policy hot-patching** (e.g., updating a live firewall rule while peer engines stay on-air) and **multi-phase mode transitions**, not sub-10 µs inter-packet switching.
3. **Unit-level formal scope:** All `10/10` SymbiYosys tasks are unbounded unit proofs (`sync_fifo`, `ma_engine`, `wire_codec`, `pin_trace`, `reconfig_guard`). Full-chip Host SPI integration is verified via directed RTL/GLS (`42/42`), mutation (`26/26`), and 237,500-cycle lockstep fuzzing rather than monolithic top-level formal.
4. **3.3 V CMOS digital I/O & 2-FF sync:** Analog/differential PHYs sit off-chip on standard Pmods, and external inputs incur 2-cycle (`33.3 ns`) synchronization plus Tiny Tapeout's ~10 ns mux round-trip (flagged statically by `tools/p4c.py`).
5. **Pre-silicon verification status:** All waveforms and `sigrok-cli` decodes come from 60.0 MHz RTL and Post-PnR gate-level simulations; physical silicon bring-up awaits `ttihp27a` tapeout return using `host/tt_runner.py` on the RP2350 demo board.

---

## Documentation Index

- **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)** — Microarchitecture, 58-bit rule ISA, timing closure, bidirectional `wire_codec`, and `reconfig_guard` specification.
- **[docs/DSL_GUIDE.md](docs/DSL_GUIDE.md)** — Rulewire DSL reference, `p4c.py` static safety checks, and `rulewire_cert.py` certificate & partial-slice CLI.
- **[docs/VERIFICATION.md](docs/VERIFICATION.md)** — Complete verification report (42/42 RTL + GLS, 10/10 unbounded formal, clock-drift DPLL stress, 26/26 mutation, 100-seed fuzz, 16/16 `sigrok-cli`).
- **[docs/info.md](docs/info.md)** — Official Tiny Tapeout datasheet.
- **[host/README_PMOD.md](host/README_PMOD.md)** — RP2350 demo-board bring-up, Pmod wiring, and `pin_trace` → VCD → `sigrok-cli` workflow.
