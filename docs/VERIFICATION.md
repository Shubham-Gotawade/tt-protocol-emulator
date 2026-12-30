# Micro-P4 v1.0 Quad — Verification, Formal & Mutation Signoff Report

Micro-P4 Quad is verified through a **5-layer defense-in-depth methodology** designed to eliminate vacuous assertions, catch subtle RTL/timing bugs pre-tapeout, and prove electrical safety mathematically before signoff.

<p align="center">
  <img src="assets/verification_ppa.svg" alt="5-Layer Verification & Silicon PPA" width="100%">
</p>

---

## 1. One-Command Reproducibility

```bash
# Layer 1 (Zero dependencies, Python 3 stdlib, < 2 s):
python3 tools/selftest.py

# Layers 1–4 (Inside Tiny Tapeout / IIC-OSIC-TOOLS `eda` container):
make verify_all

# Layer 5 (Post-PnR Gate-Level Simulation on routed ihp-sg13cmos5l netlist):
make gls
```

---

## 2. Layer-by-Layer Evidence

### Layer 1 — Static Compiler Safety Verifier & Golden Fuzz (`tools/selftest.py`)
* **14/14 `.dsl` programs** compile cleanly to exact **496-byte bitstreams**.
* **6/6 negative safety tests** confirm the compiler rejects unsafe programs before silicon:
  1. `[OD-HAZARD]` — driving `oe0`/`oe1` without `od_mode=1` or `pp_bidir=1`
  2. `[OE-MASK]` — asserting bidirectional OE on a pin disabled by `chip pin_oe_mask`
  3. `[UNREACHABLE]` — dead FSM states unreachable from state `0`
  4. `[SHADOWED]` — lower-priority rules completely subsumed by an earlier rule
  5. `[PAD-TIMING]` — timer reload `< 2` cycles (violating pad/synchronizer floor)
  6. `[CODEC-LANE]` — invoking `wire`/`stuff` on Engines 2 or 3 (which have no `wire_codec`)
* **Golden Model + Fuzz (`tools/sim.py`):** Verifies 10BASE-T Ethernet (`CRC-32`), USB 1.1 LS (`CRC-16` + 6×1 stuffing + SE0), CAN 2.0A (`CRC-15` + 5-same stuffing), and **128 randomized 10BASE-T frames** with exact IEEE 802.3 FCS checking.

### Layer 2 — Static Lint & Cycle-Exact RTL Simulation (`make lint`, `make test`)
* **Verilator `-Wall`:** `0` warnings, `0` errors across all 5 modules (`sync_fifo.v`, `wire_codec.v`, `pin_trace.v`, `ma_engine.v`, `project.v`).
* **Cocotb RTL Suite (`test/test.py`):** **`13/13` PASS** in `16.89 s`:
  * `test_1_reset_and_hot_reload`: Reset cleanliness, `Program A → rst_n → Program B` hot reload, safe `uio_oe == 0`.
  * `test_2_uart_tx`: 115,200-baud TX (`"HI"`) + 400-cycle post-frame idle check (eliminates FIFO drain vacuity).
  * `test_3_uart_rx_and_glitch_reject`: Short start-bit glitch rejection + valid `0xA5` frame decode.
  * `test_4_spi_modes_0_to_3`: Full-duplex SPI Master across all 4 CPOL/CPHA modes.
  * `test_5_i2c_master_open_drain`: I2C `START + 0xA6 + ACK(0) + STOP` + cycle-by-cycle `uio_out[1:0] == 0` check.
  * `test_6_zero_cpu_uart_to_spi_bridge`: Autonomous `ENG0 UART RX → TOK0 FIFO → ENG1 SPI TX` (`0x6D`).
  * `test_7_priority_and_lockstep_fuzz`: Deterministic lowest-index tiebreak + 16 seeded random SPI frames lockstep vs. golden model.
  * `test_8_ws2812b_pulse_width`: Exact `[48, 24]`-cycle 800 kHz LED pulse-width waveform (`0xB4`).
  * `test_9_ethernet_10baset_tx_and_pin_trace`: 10.000 Mbps Manchester TX + live HW CRC-32 FCS + triggered `pin_trace` pre/post sample readout.
  * `test_10_usb_ls_tx_nrzi_stuffing_crc16`: 1.5000 Mbps NRZI + 2 hardware 6×1 stuff bits + live CRC-16 + exact 80-cycle SE0 EOP.
  * `test_11_onewire_open_drain_master`: Open-drain 1-Wire write slots (`36`/`360`-cycle pulse ratios).
  * `test_12_quad_concurrent_and_pin_ownership_guard`: All 4 engines active simultaneously + 1-cycle `shared_flags[0]` sync + `pin_oe_mask` blocking unauthorized drive and latching `oe_fault=1`.
  * `test_13_can_tx_stuffing_crc15`: 1.000 Mbps CAN 2.0A TX + 5-identical bit-stuffing + live CRC-15 (`0x646b`) + recessive delimiter.

### Layer 3 — SymbiYosys Formal Proofs & Non-Vacuous Covers (`make formal`, `8/8` PASS in `11.8 s`)

| Harness | Module | Engine / Mode | Mathematical Invariants Proved | Runtime |
|---|---|---|---|---|
| `formal/fv_sync_fifo.v` | `sync_fifo.v` (depth 8) | `smtbmc yices` (`bmc d=14` + `cover d=14`) | Exact arbitrary-byte FIFO ordering (black-box shadow tracker), `count <= 8`, flag consistency (`valid`, `full`), no overflow/underflow | `6.4 s` / `0.4 s` |
| `formal/fv_ma_engine.v` | `ma_engine.v` | `smtbmc yices` (**unbounded `prove` k-induction** + `cover`) | Unconditional open-drain dominance (`od_mode=1 ⇒ bidir_out == 2'b00` even if `pp_bidir=1`), `cfg_hold` state reset, safe `oe` suppression | `0.6 s` / `0.7 s` |
| `formal/fv_wire_codec.v` | `wire_codec.v` | `smtbmc yices` (**unbounded `prove` k-induction** + `cover`) | Strict differential complementarity (`wire_out[1] == ~wire_out[0]`), unconditional SE0 / `TP_IDL` override (`raw_out[2]=1 ⇒ wire_out[1:0]=2'b00`), CRC reset & run-counter bounds | `0.4 s` / `0.5 s` |
| `formal/fv_pin_trace.v` | `pin_trace.v` | `abc pdr` (**unbounded `prove` IC3/PDR**) + `smtbmc yices` (`cover d=36`) | Capture freeze once `done == 1` (`wr_ptr` & `trig_ts` immutable until `rearm`/`cfg_hold`/`rst_n`), exact 32-cycle post-trigger completion | `1.1 s` / `1.7 s` |

### Layer 4 — RTL Mutation Testing (`make mutate`, **`20/20` = `100.0%` Killed**)

Twenty single-line bugs are programmatically injected into all 5 RTL modules and verified to fail the regression suite (`tools/mutate.py`):

| ID | Mutant | Target Module | Killing Test | Status |
|---|---|---|---|---|
| `M01` | `fifo_stuck_rd_ptr` | `sync_fifo.v` | `test_2_uart_tx` | **KILLED** |
| `M02` | `fifo_no_push_cnt` | `sync_fifo.v` | `test_2_uart_tx` | **KILLED** |
| `M03` | `fifo_no_pop_cnt` | `sync_fifo.v` | `test_2_uart_tx` | **KILLED** |
| `M04` | `sync_edge_broken` | `ma_engine.v` | `test_3_uart_rx_and_glitch_reject` | **KILLED** |
| `M05` | `priority_reversed` | `ma_engine.v` | `test_7_priority_and_lockstep_fuzz` | **KILLED** |
| `M06` | `timer_no_decrement` | `ma_engine.v` | `test_2_uart_tx` | **KILLED** |
| `M07` | `shift_dir_broken` | `ma_engine.v` | `test_4_spi_modes_0_to_3` | **KILLED** |
| `M08` | `open_drain_hazard` | `ma_engine.v` | `test_5_i2c_master_open_drain` | **KILLED** |
| `M09` | `cfg_hold_init_out_broken` | `ma_engine.v` | `test_1_reset_and_hot_reload` | **KILLED** |
| `M10` | `load_tx_shift_broken` | `ma_engine.v` | `test_9_ethernet_10baset_tx_and_pin_trace` | **KILLED** |
| `M11` | `flag_set_disabled` | `ma_engine.v` | `test_12_quad_concurrent_and_pin_ownership_guard` | **KILLED** |
| `M12` | `crc_fb_broken` | `wire_codec.v` | `test_9_ethernet_10baset_tx_and_pin_trace` | **KILLED** |
| `M13` | `crc_xor_out_dropped` | `wire_codec.v` | `test_9_ethernet_10baset_tx_and_pin_trace` | **KILLED** |
| `M14` | `manchester_polarity_bad` | `wire_codec.v` | `test_9_ethernet_10baset_tx_and_pin_trace` | **KILLED** |
| `M15` | `usb_stuff_threshold_off` | `wire_codec.v` | `test_10_usb_ls_tx_nrzi_stuffing_crc16` | **KILLED** |
| `M16` | `nrzi_toggle_disabled` | `wire_codec.v` | `test_10_usb_ls_tx_nrzi_stuffing_crc16` | **KILLED** |
| `M17` | `trace_never_done` | `pin_trace.v` | `test_9_ethernet_10baset_tx_and_pin_trace` | **KILLED** |
| `M18` | `trace_rd_ptr_stuck` | `pin_trace.v` | `test_9_ethernet_10baset_tx_and_pin_trace` | **KILLED** |
| `M19` | `token_fifo_disconnected` | `project.v` | `test_6_zero_cpu_uart_to_spi_bridge` | **KILLED** |
| `M20` | `pin_oe_mask_bypassed` | `project.v` | `test_12_quad_concurrent_and_pin_ownership_guard` | **KILLED** |

### Layer 5 — Post-PnR Gate-Level Simulation (`make gls`)
* Executed directly on the routed `34,942`-cell `ihp-sg13cmos5l` netlist (`test/gate_level_netlist.v`, `5.80 MB`) generated by LibreLane Run `#5`.
* **Result:** **`13/13` PASS** (`8,797,281.44 ns` simulated across `1359.23 s` real time; `0` X-propagation or timing glitches).

---

## 3. Real Engineering Bugs Caught & Fixed During Verification

1. **`pin_trace.v` 1-Cycle Post-Trigger Off-by-One:** Standalone verification caught that triggering on cycle `T` sampled 33 post-trigger cycles instead of 32 (`post_cnt` terminal threshold `31 → 30`). Fixed before GDS Run `#5`.
2. **Test Vacuity Exposed by Mutation `M03_fifo_no_pop_cnt`:** When `sync_fifo.v`'s pop counter decrement was disabled, `test_2_uart_tx` initially passed because the receiver stopped at mid-stop-bit before the stuck FIFO emitted a spurious 3rd start bit. Adding a 400-cycle post-frame idle assertion immediately caught the mutant and closed the gap (`19/20 → 20/20`).
3. **Local GLS PDK Cell Mismatch (`ihp-sg13g2` vs. `ihp-sg13cmos5l`):** The IIC-OSIC-TOOLS container exported `PDK=ihp-sg13g2` by default, leaving `sg13cmos5l_*` cells unresolved during local `GATES=yes`. Pinning `PDK=ihp-sg13cmos5l` in `Makefile` made local and CI GLS 100% identical.
4. **Formal Harness Hierarchical-Reference Refactor:** Yosys `read -formal` rejected hierarchical internal-signal probes in `fv_sync_fifo` and `fv_pin_trace`. Refactoring both into strict black-box shadow trackers + `abc pdr` proved stronger interface invariants in `11.8 s` total.
