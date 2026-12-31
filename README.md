<div align="center">

[![GDS](../../workflows/gds/badge.svg)](../../actions/workflows/gds.yaml)
[![Docs](../../workflows/docs/badge.svg)](../../actions/workflows/docs.yaml)
[![Tests](../../workflows/test/badge.svg)](../../actions/workflows/test.yaml)
[![FPGA](../../workflows/fpga/badge.svg)](../../actions/workflows/fpga.yaml)

# Micro-P4 Quad

### A PC-Less, 64-Rule/Cycle Parallel Match-Action Protocol Emulator ASIC
**IHP 130nm CMOS5L (`ihp-sg13cmos5l`) · `8×4` Tiles (`1.208 mm²`) · `60.0 MHz` · Jane Street × Tiny Tapeout Competition**

[**Explore Interactive 3D Silicon GDS Layout ↗**](https://shubham-gotawade.github.io/tt-protocol-emulator/) &nbsp;·&nbsp;
[Architecture Spec](docs/ARCHITECTURE.md) &nbsp;·&nbsp;
[Verification & Formal Report](docs/VERIFICATION.md) &nbsp;·&nbsp;
[DSL Programmer's Guide](docs/DSL_GUIDE.md) &nbsp;·&nbsp;
[RP2350 Bring-Up](host/README_PMOD.md)

</div>

---

## Executive Thesis: Why a Parallel Match-Action Fabric?

Most programmable protocol emulators fall into one of two traps: **fixed peripheral macros** (fast, but useless for unplanned post-silicon protocols) or **sequential CPU / PIO instruction loops** (flexible, but prone to branch-latency jitter, SRAM macro routing congestion, and awkward software bit-stuffing/CRC).

**Micro-P4 v1.0 Quad** takes a third path inspired by line-rate network switch pipelines: **zero program counter, zero instruction fetch, zero SRAM macros**. Instead, **4 independent reactive wire engines** evaluate **64 parallel 56-bit match-action rules every single clock cycle** (`4 × 16` rules) with deterministic lowest-index priority—paired with **two protocol-agnostic wire framing codecs** (software-programmable CRC-5/8/15/16/32, USB/CAN/HDLC bit-stuffing, and NRZI/Manchester line coding), **four 8-byte synchronous FIFOs**, a **1-cycle 4-bit shared event bus**, an **on-chip 64×16-bit triggered logic analyzer (`pin_trace`)**, and **formally proved electrical safety interlocks**.

> **Zero protocol state machines are hardcoded in Verilog.** UART, SPI Modes 0–3, I2C, Zero-CPU UART→SPI bridging, WS2812B, 10.000 Mbps IEEE 802.3 10BASE-T TX, 1.5000 Mbps USB 1.1 Low-Speed TX, 1-Wire, and 1.000 Mbps CAN 2.0A TX all compile via `tools/p4c.py` into identical **496-byte bitstreams** running on the exact same frozen silicon.

<p align="center">
  <img src="docs/assets/architecture.svg" alt="Micro-P4 v1.0 Quad Microarchitecture" width="100%">
</p>

---

## Interactive 3D Silicon Layout & Die Signoff

The routed `8×4` tile GDSII layout (`34,942` IHP 130nm CMOS5L standard cells, `54.73%` utilization, `0` DRC / `0` LVS / `0` Antenna) is published live via Tiny Tapeout's WebGL silicon viewer:

| Live Silicon Artifact | Link / Command | Key Signoff Numbers |
|---|---|---|
| **Interactive 3D GDS Viewer** | [**Open 3D Silicon View on GitHub Pages ↗**](https://shubham-gotawade.github.io/tt-protocol-emulator/) | Inspect metal layers M1–M5, standard-cell placement density, and power grid in 3D |
| **Tiny Tapeout Datasheet** | [`docs/info.md`](docs/info.md) | 24-pin TT interface (`ui[7:0]`, `uo[7:0]`, `uio[7:0]`), 496-byte SPI shift chain |
| **Routed Post-PnR Netlist** | [`gds` CI Action Run `#7`](../../actions/workflows/gds.yaml) | `54.73%` util · `91.67 MHz` typ · `23.58 mW` · `0` DRC / `0` LVS / `0` Ant · `13/13` local + `13/13` CI GLS PASS |

---

## 60-Second Judge Quickstart

### Track A — Zero-Dependency Compiler, Safety Verifier & Golden Model (`< 2 s`, Python 3 stdlib only)
```bash
# 1. Compile all 14 .dsl programs to 496-byte bitstreams, prove 6/6 static safety hazards
#    are rejected pre-silicon, and run golden 10BASE-T, USB LS, CAN 2.0A, and 128-frame fuzz tests:
python3 tools/selftest.py

# 2. Inspect exact rule counts, state graphs, and 60 MHz timing reports for any protocol:
python3 tools/p4c.py programs/ethernet_10baset_tx.dsl --report
python3 tools/p4c.py programs/usb_ls_tx.dsl --report
python3 tools/p4c.py programs/can_tx.dsl --report

# 3. Dry-run the RP2350 MicroPython demo-board host loader & ASCII Pin-Trace renderer:
python3 host/tt_runner.py --dry-run
```

### Track B — Full Silicon Verification Stack (inside Tiny Tapeout / IIC-OSIC-TOOLS `eda` container)
```bash
# Executes selftest + Verilator -Wall (0 warnings) + 13/13 cocotb RTL tests
# + 8/8 SymbiYosys formal proofs & covers + 20/20 RTL mutation kill suite:
make verify_all

# Executes Post-PnR Gate-Level Simulation on the routed ihp-sg13cmos5l netlist:
make gls
```

---

## Verified Protocol Suite (14 `.dsl` Programs — 0 Hardcoded Protocol FSMs)

Every protocol compiles to a deterministic **496-byte bitstream** and passes both cycle-exact RTL simulation and Post-PnR `ihp-sg13cmos5l` Gate-Level Simulation:

| Protocol | Program File | Rate @ 60 MHz (Error) | Silicon Features Exercised | Test Suite |
|---|---|---|---|---|
| **UART TX / RX** | `uart_tx.dsl`, `uart_rx.dsl` | `115,200 baud` (`-0.03%`) | 2-FF edge sync, start-bit glitch filter, idle drain, Host FIFOs | `test_2`, `test_3` |
| **SPI Master Modes 0–3** | `spi_mode0..3.dsl` | `2.73 MHz` (`0.00%`) | All 4 CPOL/CPHA modes + 16-frame lockstep golden fuzz | `test_4`, `test_7` |
| **I2C Master + ACK** | `i2c_master.dsl` | `~100 kHz` (`0.00%`) | Unconditional hardware open-drain interlock (`uio_out ≡ 0`) | `test_5` |
| **Zero-CPU UART→SPI Bridge** | `uart_to_spi_bridge.dsl` | `115.2k → 2.73M` | Autonomous `ENG0 → TOK0 FIFO → ENG1` (0 host intervention) | `test_6` |
| **WS2812B RGB LED** | `ws2812b.dsl` | `800.0 kHz` (`0.00%`) | Asymmetric `48/24`-cycle pulse-width modulation | `test_8` |
| **IEEE 802.3 10BASE-T TX** | `ethernet_10baset_tx.dsl` | **`10.000 Mbps`** (`0.00%`) | `50.0 ns` diff Manchester + live HW **CRC-32 FCS** + `TP_IDL` + `pin_trace` | `test_9` + 128-fuzz |
| **USB 1.1 Low-Speed TX** | `usb_ls_tx.dsl` | **`1.5000 Mbps`** (`0.00%`) | Diff NRZI + **6×1 HW bit-stuffing** + live **CRC-16** + `80`-cyc SE0 EOP | `test_10` |
| **Dallas/Maxim 1-Wire** | `onewire_master.dsl` | Open-drain slots | `36`/`360`-cycle open-drain pulse-width write slots | `test_11` |
| **Quad Concurrent + Guard** | `quad_concurrent.dsl` | 4 channels live | All 4 engines concurrent + 1-cycle `shared_flags[0]` + `pin_oe_mask` `oe_fault` | `test_12` |
| **CAN 2.0A TX** | `can_tx.dsl` | **`1.000 Mbps`** (`0.00%`) | **5-identical HW bit-stuffing** + live **CRC-15** + recessive delimiter | `test_13` |

---

## Verification Pyramid & Silicon PPA Signoff

<p align="center">
  <img src="docs/assets/verification_ppa.svg" alt="5-Layer Verification & IHP 130nm CMOS5L Silicon PPA" width="100%">
</p>

### Multi-Corner Silicon Signoff Table (`ihp-sg13cmos5l`, `8×4` Tiles, `1.208 mm²`)

<!-- PPA_TABLE_START -->
| Milestone | Stdcell Util | Stdcell Count | Slow (`1.08V, 125°C`) Fmax / Setup | Typical (`1.20V, 25°C`) Fmax | Fast (`1.32V, -40°C`) Hold | Total Power | DRC / LVS / Ant | Post-PnR GLS (`GATES=yes`) |
|---|---|---|---|---|---|---|---|---|
| **v0.5 Baseline** (2 engines, Run `#4`, `v0.5-baseline-gls`) | **18.53%** | 10,921 | **77.40 MHz** (`+7.08 ns`) | **124.2 MHz** | **+0.103 ns** | 8.18 mW | **0 / 0 / 0** | **8/8 PASS** (local + CI) |
| **v1.0 Quad** (4 engines + `wire_codec` + `pin_trace`, Run `#7`, `v1.0-rtl-freeze`) | **54.73%** | 34,942 | **57.92 MHz** (`+2.73 ns` @ 20 ns) | **91.67 MHz** | **+0.098 ns** | 23.58 mW | **0 / 0 / 0** | **13/13 local + 13/13 CI PASS** |
<!-- PPA_TABLE_END -->

*Frozen at tag `v1.0-rtl-freeze` (Run `#7`, `CLOCK_PERIOD: 20 ns`): closes `+2.73 ns` positive setup slack in worst-case slow corner (`57.92 MHz` @ `1.08V, 125°C`), `91.67 MHz` at typical room temperature (`1.20V, 25°C`), and `138.90 MHz` fast (`1.32V, -40°C`). An experimental `16.5 ns` run (`#6`) reached `58.12 MHz` slow before reverting to the clean `20 ns` signoff baseline.*

---

## Claims vs. Reproducible Evidence

| Claim | Verification Artifact / Command | Measured Result |
|---|---|---|
| **Lint-clean synthesizable Verilog** | `make lint` (`verilator --lint-only -Wall`) | **0 warnings, 0 errors** across all 5 RTL modules |
| **Cycle-exact functional correctness** | `make test` + `python3 tools/selftest.py` | **`13/13` cocotb PASS** (`16.89 s`), **`14/14` `.dsl` compile**, **`6/6` safety hazards blocked**, **128-frame fuzz PASS** |
| **Mathematical hardware safety proofs** | `make formal` (`tools/run_formal.py`, SymbiYosys) | **`8/8` PASS** (`11.8 s`): unbounded **k-induction (`PROVE`)** on `ma_engine` & `wire_codec`, unbounded **IC3/PDR (`PROVE`)** on `pin_trace`, BMC d=14 on 8-byte `sync_fifo`, + `4/4` non-vacuous `cover` |
| **Non-vacuous testbench** | `make mutate` (`tools/mutate.py`) | **`20/20` planted RTL bugs killed (`100.0%`)** across all 5 modules (see [`docs/VERIFICATION.md`](docs/VERIFICATION.md)) |
| **Tapeout-ready physical silicon** | LibreLane `ihp-sg13cmos5l` (`8×4`) + `make gls` | **`54.73%` util**, **`0` DRC / `0` LVS / `0` Antenna**, **`13/13` local Post-PnR GLS PASS** (`1359.23 s`) |

---

## Honest Engineering Boundaries

Every real ASIC trades off area, latency, and analog scope. Micro-P4 Quad documents its exact physical limits up front:

* **8-Byte FIFO Burst Depth @ 10 Mbps:** At 10BASE-T TX (`1 byte / 800 ns`), an autonomous burst holds up to 8 payload bytes + 4-byte hardware CRC-32 FCS unless the RP2350 PIO streams `CMD_WRITE_TX` words faster than `1.25 MB/s` (`>20 MHz` Host SCLK). At USB LS (`187.5 KB/s`), CAN 2.0A (`125 KB/s`), and UART (`11.5 KB/s`), standard RP2350 SPI sustains arbitrary frame lengths.
* **No Hardware DPLL for Asynchronous 10BASE-T / USB RX:** RX edge capture uses 2-FF synchronizers (`33–50 ns` sampling latency)—ideal for UART, SPI, I2C ACK, and 1-Wire, while fractional sub-bit DPLL recovery for asynchronous 10BASE-T/USB RX is intentionally out of scope.
* **3.3 V Digital CMOS Pads:** Open-drain pull-ups (I2C/1-Wire), 1:1 pulse transformer (10BASE-T MagJack), USB D- pull-up, and CAN transceiver Pmods are documented per protocol in [`host/README_PMOD.md`](host/README_PMOD.md).

---

## Repository & Documentation Index

| Document / Directory | Purpose |
|---|---|
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | Complete microarchitecture spec, 56-bit rule ISA diagram, 496-byte bitstream layout, Host SPI map, and PIO/TIA comparison |
| [`docs/VERIFICATION.md`](docs/VERIFICATION.md) | 5-layer verification report, SymbiYosys formal invariants, 20/20 mutation kill matrix, and real bugs caught before tapeout |
| [`docs/DSL_GUIDE.md`](docs/DSL_GUIDE.md) | Programmer's guide for authoring and statically verifying new protocols on frozen silicon |
| [`docs/info.md`](docs/info.md) | Tiny Tapeout shuttle datasheet (pinout, bring-up procedure, external hardware) |
| [`host/README_PMOD.md`](host/README_PMOD.md) | RP2350 MicroPython bring-up kit (`host/tt_runner.py`) and physical-layer Pmod schematics |
| [`docs/AI_LOG.md`](docs/AI_LOG.md) | Transparent stage-by-stage disclosure of AI assistance and independent verification |
