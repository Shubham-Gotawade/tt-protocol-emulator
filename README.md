![](../../workflows/gds/badge.svg) ![](../../workflows/docs/badge.svg) ![](../../workflows/test/badge.svg) ![](../../workflows/fpga/badge.svg)

# Micro-P4 Quad — Parallel Match-Action Protocol Emulator ASIC

A **general-purpose, PC-less reactive wire-engine ASIC** targeting **IHP 130nm CMOS5L** (`8x4` tiles, **60 MHz**) for the **Jane Street × Tiny Tapeout Protocol Emulator Competition**.

Instead of hardcoding fixed UART/SPI/I2C/CAN/USB peripherals—or burning cycles in a sequential CPU/PIO wait-loop—Micro-P4 Quad evaluates **64 parallel 56-bit match-action rules every clock cycle** across **4 independent engines**, paired with **two protocol-agnostic wire framing codecs** (programmable CRC-5/8/15/16/32 + bit-stuffer + NRZI/Manchester), **four 8-byte FIFOs**, a **4-bit 1-cycle shared event bus**, an **on-chip 64×16-bit triggered logic analyzer (`pin_trace`)**, and an **unconditional open-drain + pin-ownership hardware safety guard**.

---

## 60-Second Judge Quickstart

### Zero-Dependency Compiler + Golden Model (Python 3 stdlib only, < 2 s)
```bash
# Compile all 14 .dsl protocol bitstreams, test 6 static safety hazards,
# and run golden Ethernet 10BASE-T, USB 1.1 LS, CAN 2.0A, and 128-frame fuzz tests:
python3 tools/selftest.py

# Inspect exact timing & resource usage for any protocol program:
python3 tools/p4c.py programs/ethernet_10baset_tx.dsl --report
python3 tools/p4c.py programs/usb_ls_tx.dsl --report
python3 tools/p4c.py programs/can_tx.dsl --report

# Offline dry-run of the RP2350 demo-board loader & ASCII Pin-Trace viewer:
python3 host/tt_runner.py --dry-run
```

### Full Silicon Verification Stack (inside Tiny Tapeout / IIC-OSIC-TOOLS `eda` container)
```bash
# Runs selftest + Verilator -Wall (0 warnings) + 13/13 cocotb RTL tests
# + 8/8 SymbiYosys formal proofs (k-induction/IC3/BMC + cover) + 20/20 mutation suite:
make verify_all

# Run Post-PnR Gate-Level Simulation on the routed ihp-sg13cmos5l netlist:
make gls
```

---

## Architecture at a Glance

```
                   +-------------------------------------------------------------+
  HOST SPI         |  tt_um_shubham_gotawade_proto (IHP 130nm CMOS5L, 8x4, 60MHz)|
  ui[3:0] -------> |  [2-FF Sync] -> 3,968-bit Config Shift Chain (496 B)        |
  uo[7:6] <------- |              -> 2-Byte Host SPI Data/Trace Control          |
                   +------+-------------------+-------------------+--------------+
                          | 4x 8-Byte FIFOs: HOST_TX, HOST_RX, TOK0, TOK1
            +-------------+-------------+-------------+-------------+
            v                           v             v             v
   +-----------------+         +-----------------+  +--------+  +--------+
   |    Engine 0     |         |    Engine 1     |  | Eng 2  |  | Eng 3  |
   | 16x56b Rules/cy |         | 16x56b Rules/cy |  | 16x56b |  | 16x56b |
   +---+---------+---+         +---+---------+---+  +---+----+  +---+----+
       |         |                 |         |          |           |
       v         |                 v         |          |           |
  +----------+   |            +----------+   |          |           |
  |wire_codec|   |            |wire_codec|   |          |           |
  |CRC5..32  |   |            |CRC5..32  |   |          |           |
  |Stuff+Line|   |            |Stuff+Line|   |          |           |
  +----+-----+   |            +----+-----+   |          |           |
       |         |                 |         |          |           |
       v         |                 v         |          |           |
    uo[2:0]      |              uo[5:3]      |          |           |
                 +-------> [Open-Drain Interlock + pin_oe_mask[7:0] Guard] -----> uio[7:0]
                 +-------> [4-bit Shared Event Bus (1-cycle engine sync)]
                 +-------> [64x16-bit Triggered pin_trace + 16-bit Timestamp]
```

---

## Verified Protocols (14 `.dsl` Programs — 0 Hardcoded Protocol FSMs)

Every protocol below compiles to a **496-byte bitstream** and runs on identical RTL with zero protocol-specific state machines:

| Protocol | Program File | Rate @ 60 MHz | Silicon Features Exercised | Verification Status |
|---|---|---|---|---|
| **UART TX / RX** | `uart_tx.dsl`, `uart_rx.dsl` | 115,200 baud | Edge detect, start-bit glitch rejection, Host FIFOs | `test_2`, `test_3` PASS |
| **SPI Master Modes 0–3** | `spi_mode0..3.dsl` | 2.73 MHz | Full-duplex CPOL/CPHA 0–3 + 16-frame lockstep fuzz | `test_4`, `test_7` PASS |
| **I2C Master + ACK** | `i2c_master.dsl` | ~100 kHz | Hardware open-drain interlock (`uio_out=0` enforced) | `test_5` PASS |
| **Zero-CPU UART→SPI Bridge** | `uart_to_spi_bridge.dsl` | 115.2k → 2.73M | Autonomous `ENG0 -> TOK0 FIFO -> ENG1` (0 host intervention) | `test_6` PASS |
| **WS2812B LED Protocol** | `ws2812b.dsl` | 800 kHz | Exact `48/24`-cycle asymmetric pulse-width coding | `test_8` PASS |
| **IEEE 802.3 10BASE-T TX** | `ethernet_10baset_tx.dsl` | **10.000 Mbps** | 50.0 ns diff Manchester + live HW **CRC-32 FCS** + `TP_IDL` + `pin_trace` | `test_9` + 128-frame fuzz PASS |
| **USB 1.1 Low-Speed TX** | `usb_ls_tx.dsl` | **1.5000 Mbps** | Diff NRZI + **6-ones HW bit-stuffing** + live **CRC-16** + 80-cyc SE0 EOP | `test_10` PASS |
| **Dallas/Maxim 1-Wire** | `onewire_master.dsl` | Pulse-width OD | Open-drain slot timing (`36`/`360`-cycle pulse ratios) | `test_11` PASS |
| **Quad Concurrent + Guard** | `quad_concurrent.dsl` | 4 channels live | All 4 engines active + 1-cycle `shared_flags[0]` sync + `pin_oe_mask` `oe_fault` | `test_12` PASS |
| **CAN 2.0A TX** | `can_tx.dsl` | **1.000 Mbps** | **5-identical HW bit-stuffing** + live **CRC-15** + delimiter (0 jitter) | `test_13` PASS |

---

## Claims vs. Evidence Matrix

| Claim | Verification Artifact | Measured Result |
|---|---|---|
| **Zero-warning clean RTL** | `make lint` (`verilator --lint-only -Wall`) | **0 warnings, 0 errors** across all 5 modules |
| **Cycle-exact functional correctness** | `make test` (`test/test.py` + `tools/selftest.py`) | **`13/13` cocotb PASS** (`16.89 s`), **`14/14` `.dsl` compile**, **`6/6` static safety hazards rejected**, **128-frame fuzz PASS** |
| **Mathematical safety guarantees** | `make formal` (`tools/run_formal.py`, SymbiYosys) | **`8/8` PASS** (`11.8 s`): unbounded **k-induction (`PROVE`)** on `ma_engine` & `wire_codec`, unbounded **IC3/PDR (`PROVE`)** on `pin_trace`, BMC d=14 on 8-byte `sync_fifo`, + `4/4` non-vacuous `cover` |
| **Non-vacuous testbench** | `make mutate` (`tools/mutate.py`) | **`20/20` planted RTL bugs killed (`100.0%`)** across all 5 modules |
| **Honest physical-layer scope** | `host/README_PMOD.md`, `host/tt_runner.py` | 3.3 V digital CMOS framing on silicon; documents required passive/transceiver Pmods (pull-ups, MagJack, CAN transceiver) |

---

## Silicon PPA & Signoff Summary (`ihp-sg13cmos5l`, `8x4` Tiles, 60 MHz)

<!-- PPA_TABLE_START -->
| Milestone | Stdcell Util | Stdcell Count | Slow Corner (`1.08V, 125C`) Setup Slack / Fmax | Fast Corner (`1.32V, -40C`) Hold Slack | DRC / LVS / Ant | Post-PnR GLS (`GATES=yes`) |
|---|---|---|---|---|---|---|
| **v0.5 Baseline** (2 engines, Run `#4`, tag `v0.5-baseline-gls`) | **18.53%** | 10,921 | **+7.08 ns** (`77.40 MHz`) | **+0.103 ns** | **0 / 0 / 0** | **8/8 PASS** (local + CI) |
| **v1.0 Quad** (4 engines + `wire_codec` + `pin_trace`, Run `#5`) | **54.73%** | 34,942 | **+2.73 ns** (`57.92 MHz`) | **+0.098 ns** | **0 / 0 / 0** | **13/13 local + 12/12 CI PASS** |
<!-- PPA_TABLE_END -->

---

## Documentation Map

* [Tiny Tapeout Datasheet (`docs/info.md`)](docs/info.md) — Pinout, bring-up steps, and external hardware summary
* [Architecture Specification (`docs/ARCHITECTURE.md`)](docs/ARCHITECTURE.md) — Frozen 56-bit rule word, 496-byte bitstream layout, Host SPI map, latency budget, and PIO/TIA trade-off analysis
* [RP2350 Bring-Up & Pmod Wiring Guide (`host/README_PMOD.md`)](host/README_PMOD.md) — MicroPython runner (`host/tt_runner.py`) and external physical-layer requirements
* [AI Assistance Disclosure (`docs/AI_LOG.md`)](docs/AI_LOG.md) — Transparent stage-by-stage disclosure of AI assistance and independent verification
