# Rulewire — Verification, Formal, Clock-Drift, Mutation, GLS & Sigrok Report

Every test, formal proof, mutation fault, fuzzer seed, and `sigrok-cli` VCD capture reported below is checked directly into this public repository and reproducible from `git clone`.

---

## 1. Frozen Silicon Signoff Summary (Tag `v2.0-rulewire-silicon`, Commit `978421e`)

| Layer | Command / Tool | Scope | Status |
|---|---|---|---|
| **Static Compiler & Timing Cert** | `make judge-replay` (`p4c.py`, `rulewire_cert.py`) | 37 `.dsl` configs (18 families), 6 electrical hazard classes, 16.667 ns cert | **37/37 OK · 6/6 hazards caught** |
| **Strict Lint** | `make lint` (Verilator 5.054 `-Wall`) | `sync_fifo.v`, `wire_codec.v`, `pin_trace.v`, `ma_engine.v`, `project.v` | **0 warnings** |
| **Unbounded Formal Verification** | `make formal` (SymbiYosys: Yices2 + ABC PDR) | Unbounded `PROVE` + `COVER` across all 5 RTL units | **10/10 PASS (all unbounded)** |
| **Directed RTL & Post-PnR GLS** | `make test-all` / `make gls-all` | `23` CI + `16` extended + `3` external clock-drift tests on RTL & `6.3 MB` routed netlist | **42/42 RTL · 42/42 GLS PASS** |
| **External Clock-Drift DPLL Stress** | `make test-drift` (`test_dpll_drift.py`) | USB `±1.5%` + jitter, CAN `±1.2%` + jitter + HW ACK, decoupled 10BASE-T `+100/-100/+1,000 ppm` | **3/3 RTL · 3/3 GLS PASS** |
| **Mutation & Lockstep Fuzzing** | `make mutate` / `make fuzz` | 26 planted RTL faults + 100-seed pin-by-pin lockstep vs Python golden model | **26/26 (100.0%) KILLED · 237,500 cyc / 0 diff** |
| **Independent Protocol Decode** | `make sigrok` (`sigrok-cli`) | 16 real 60.0 MHz RTL VCD captures across 13 `libsigrokdecode` stacks | **16/16 PASS** |
| **Physical Signoff & Precheck** | LibreLane + Tiny Tapeout (`#53096002401`) | `62.96%` util · `43,989` cells · `71.70 / 112.79 / 146.96 MHz` · `0/0/0` DRC/LVS/Ant | **10/10 PRECHECK PASS** |

---

## 2. Unbounded Formal Proofs (`make formal` — 10/10 PASS)

| Harness | Engine / Mode | Runtime | Key Proved Invariants |
|---|---|---:|---|
| `formal/fv_sync_fifo.v` | `abc pdr` (`PROVE`) + `smtbmc yices` (`COVER` d=14) | 18.0 s | Exact FIFO count, ordering integrity, no overflow/underflow, full/empty boundaries |
| `formal/fv_ma_engine.v` | `smtbmc yices` (`PROVE` + `COVER`) | 1.5 s | Lowest-index `4×4` priority equivalence, unconditional `od_mode=1 => bidir_out==2'b00`, clean `cfg_hold` |
| `formal/fv_wire_codec.v` | `smtbmc yices` (`PROVE` + `COVER`) | 0.9 s | CRC width/shift termination, bit-stuff counter bounds, `crc_reset` preserves DPLL lock |
| `formal/fv_pin_trace.v` | `abc pdr` (`PROVE`) + `smtbmc yices` (`COVER` d=36) | 2.5 s | 32-pre + 32-post capture window integrity, trigger freeze, read pointer bounds |
| `formal/fv_partial_reconfig.v` | `smtbmc yices` (`PROVE` + `COVER`) | 0.8 s | Slice non-interference (`targets 1..6`), `target 7 → 0` clamp, halted `uio_oe==2'b00`, `safe_uio_oe & ~pin_oe_mask == 0`, `$stable(eng0/1_final_out)` glitch-free hold |

*Scope note:* All 10 tasks are unit-level unbounded proofs; top-level Host SPI integration is verified via directed RTL/GLS (`42/42`), mutation (`26/26`), and 237,500-cycle lockstep fuzzing.

---

## 3. External Clock-Drift & Edge-Jitter DPLL Stress (`test/test_dpll_drift.py`)

To eliminate zero-drift self-loopback bias, `test_dpll_drift.py` drives RX pins from completely decoupled external transmitters with fractional phase accumulators and `±16.7 ns` (`±1` clock) edge jitter:

| Test | Protocol & Rate | Applied Frequency Offset & Jitter | RTL Result | Post-PnR GLS Result |
|---|---|---|---|---|
| `test_d1` | USB 1.1 LS RX (`1.500 Mbps`) | `+15,000 ppm` & `-15,000 ppm` (`±1.5%`) + `±16.7 ns` jitter | **PASS** (exact 6 B + 6×1 destuff) | **PASS** (`143.8 s`) |
| `test_d2` | CAN 2.0A RX + HW ACK (`1.000 Mbps`) | `+12,000 ppm` & `-12,000 ppm` (`±1.2%`) + `±16.7 ns` jitter | **PASS** (`40` cyc ACK / `0` corrupt) | **PASS** (`101.6 s`) |
| `test_d3` | Decoupled 10BASE-T RX (`10.000 Mbps`) | `+100 ppm`, `-100 ppm` (IEEE spec), `+1,000 ppm` (`10×` spec) | **PASS** (10 B + IEEE CRC-32) | **PASS** (`103.2 s`) |

---

## 4. Anti-Vacuity Mutation Suite (`make mutate` — 26/26, 100.0% KILLED)

Every injected RTL defect—spanning FIFO pointers (`M01–M03`), synchronizer edges (`M04`), `4×4` priority tree (`M05`), timer/shift/open-drain safety (`M06–M11`), CRC/Manchester/USB stuffing/NRZI (`M12–M16`), `pin_trace` (`M17–M18`), Token FIFO & `pin_oe_mask` (`M19–M20`), 1-cycle `byte_eq` (`M21`), 75%-blanked Manchester DPLL (`M22`), NRZI DPLL (`M23`), fractional NCO (`M24`), and `reconfig_guard` glitch-free hold & slice non-interference (`M25–M26`)—is deterministically killed by the Cocotb regression suite.

---

## 5. Independent `sigrok-cli` Protocol Decode Ledger (`make sigrok` — 16/16 PASS)

Real 60.0 MHz Icarus Verilog RTL VCD dumps (`build/vcd_rtl/`) decoded directly by upstream `sigrok-cli`:

| # | Protocol | `sigrok-cli` Decoder Chain | Verified Tokens |
|---:|---|---|---|
| 01 | UART TX 115.2k | `uart:rx=tx:baudrate=115200` | `48`, `49` (`"HI"`) |
| 02 | UART NCO 921.6k (16 B Burst) | `uart:rx=tx:baudrate=921600` | `52 55 4C 45 57 49 21` (`RULEWIRE_60MHZ!!`) |
| 03 | SPI Master Mode 0 | `spi:clk=sclk:mosi=mosi:cs=cs` | `A5` |
| 04 | SPI Flash Target (`0x9F`) | `spi:...,spiflash` | `9F`, `EF`, `40`, `18` |
| 05 | I2C Master Write | `i2c:scl=scl:sda=sda` | `Start`, `53`, `Stop` |
| 06 | I2C Master Read | `i2c:scl=scl:sda=sda` | `Start`, `53`, `6D`, `NACK`, `Stop` |
| 07 | I2C Target Clock-Stretch | `i2c:scl=scl:sda=sda` | `Start`, `52`, `ACK`, `Stop` |
| 08 | IEEE 1149.1 JTAG TAP | `jtag:tck=tck:tms=tms:tdi=tdi:tdo=tdi` | `RUN-TEST/IDLE`, `SELECT-DR-SCAN`, `CAPTURE-DR`, `SHIFT-DR`, `UPDATE-DR` |
| 09 | Philips I2S Stereo PCM | `i2s:sck=sck:ws=ws:sd=sd` | `000000a5`, `0000003c`, `000000f1`, `00000028` |
| 10 | USB 1.1 LS Signalling | `usb_signalling:dp=dp:dm=dm:signalling=low-speed` | `SOP`, `EOP` |
| 11 | DMX512-A Stage Lighting | `dmx512:dmx=dmx` | `Break`, `MAB`, `Start code`, `0xff`, `0x7f` |
| 12 | MIDI 1.0 (31,250 Exact) | `uart:rx=midi:baudrate=31250,midi` | `note on`, `60`, `127` |
| 13 | Modbus RTU + HW CRC-16 | `uart:rx=tx:baudrate=500000,modbus` | `Slave ID: 1`, `Read Holding Registers`, `Byte count: 2` |
| 14 | PS/2 Open-Drain + Parity | `ps2:clk=clk:data=data` | `Data: 1c`, `Parity OK` |
| 15 | WS2812B 800 kHz RGB LED | `rgb_led_ws281x:din=din` | `55aaf0` |
| 16 | Wiegand Dual-Rail RFID | `wiegand:d0=d0:d1=d1` | `wiegand-1: 0`, `wiegand-1: 1` |
