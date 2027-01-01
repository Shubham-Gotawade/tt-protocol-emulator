<!---
This file is used to generate your project datasheet. Please fill in the information below and delete any unused
sections.
-->

## How it works

**Rulewire** (`tt_um_shubham_gotawade_proto`) is a **60.0 MHz PC-less Parallel Match-Action Protocol ASIC** built on **IHP 130nm CMOS5L** (`8x4` tiles, `1.208 mm^2`, 100% pure synchronous standard cells — zero latches, zero SRAM macros).

Instead of hardcoding fixed protocol peripherals or stalling on sequential software/SRAM instruction fetch, Rulewire evaluates **64 parallel 58-bit match-action rules every 16.67 ns clock edge** (`4 engines x 16 rules`) through a balanced depth-4 `4x4` hierarchical one-hot priority tree, and supports **FPGA-style Hitless Per-Engine Partial Reconfiguration** for unbounded multi-stage protocol execution:

- **Quad Parallel Match-Action Fabric (`ma_engine.v`):** Four independent engines match 4-bit state, 2-FF synchronized pin levels and edges, pre-registered 16-bit timers (`tmr_zero_r`), 4-bit bit counters (`cnt_zero_r`), FIFO flags, 1-cycle masked byte matchers (`byte_eq` with `match_val`/`match_mask`), a 1-cycle 4-bit `shared_flags` bus, and bidirectional wire-codec status.
- **Hitless Per-Engine Partial Reconfiguration (`reconfig_guard` in `project.v`):** The 524-byte (4,192-bit) synchronous `cfg_chain` is partitioned into 126-byte engine slices and 8-byte codec slices. SPI `cmd 0x09 <target>` (`1..6`) lets the host hot-swap a single engine (`126 B`) or engine+codec pair (`134 B`) while the other 3 engines, all 4 FIFOs, DPLLs, `shared_flags`, and `pin_trace` keep running live at 60.0 MHz with formally proved pad isolation (`uio_oe=00`) and glitch-free `uo_out` hold. Target `0` (reset default) performs a full 524-byte load.
- **Dual Bidirectional Wire Framing Codecs (`wire_codec.v`):** Attached to ENG0 and ENG1, providing software-programmable **CRC-5/8/15/16/32** (arbitrary 32-bit polynomial, LSB/MSB, init, XOR-out), **TX/RX bit-stuffing and destuffing** (USB 6x1, CAN 5-same, HDLC 5x1), **NRZI/Manchester line coding**, a **16-bit fractional NCO** (`rx_mode=0`), and an **8-bit edge-resync hardware DPLL** (`rx_mode=1` NRZ, `2` NRZI, `3` 75%-blanked IEEE 802.3 Manchester).
- **Four Synchronous FIFOs (`sync_fifo.v`):** 16-byte `HOST_TX` and `HOST_RX` FIFOs plus 8-byte inter-engine `TOK0` and `TOK1` queues for autonomous multi-engine pipelines (e.g., Wire Firewall, CAN RX-to-CRC-to-in-bit-ACK, UART-to-SPI bridge).
- **4-Mode On-Chip Triggered Logic Analyzer & Live Rule Profiler (`pin_trace.v`):** A `64x16`-bit circular capture buffer records raw pins, output-enables, telemetry, or live rule firings `{e1_st, e1_r, e0_st, e0_r}`, armed by rule triggers or hardware wire breakpoints (`auto_trig_oe`, `auto_trig_flag0`).
- **Hardware & Static Pad Safety:** Unconditional open-drain interlock (`od_mode=1` hard-locks `uio_out=0`), global `pin_oe_mask[7:0]` with sticky `oe_fault`, and a pad-aware static verifier in `tools/p4c.py` + `tools/rulewire_cert.py`.

## How to test

1. **Reset:** Assert `rst_n = 0` for at least 10 cycles at **60.0 MHz** (`uio_oe[7:0]` is unconditionally `0x00`, `cfg_target = 0`).
2. **Full 524-Byte Load:** Compile any `.dsl` protocol with `python3 tools/p4c.py programs/<name>.dsl -o prog.hex`. Hold `HOST_CFG_EN` (`ui[0]`) HIGH and shift 524 bytes (4,192 bits, LSB-first) into `HOST_MOSI` (`ui[2]`) on rising edges of `HOST_SCLK` (`ui[1]`).
3. **Run & Exchange Data:** Release `HOST_CFG_EN` LOW and execute 16-bit SPI Mode 0 transfers with `HOST_DATA_EN` (`ui[3]`) HIGH:
   - `cmd 0x00`: poll live `status_byte` on MISO Byte 0.
   - `cmd 0x01` / `0x02` / `0x03`: push `HOST_TX`, pop `HOST_RX`, or simultaneous push+pop.
   - `cmd 0x04`–`0x08`: read `pin_trace` / Live Rule Profiler bytes, read 16-bit trigger timestamp, re-arm trace & clear `oe_fault`, or software-trigger capture.
   - `cmd 0x09 <target>`: select hitless partial reconfig target (`0`=524 B full, `1..4`=126 B ENG0..3, `5..6`=134 B ENG0+WC0 / ENG1+WC1), then pulse `HOST_CFG_EN` HIGH to shift the slice live without halting other engines.
4. **RP2350 Bring-Up:** Run `host/tt_runner.py` on the Tiny Tapeout RP2350 demo board to load full or partial bitstreams, render ASCII waveforms/profiler output, and export `.vcd` captures for `sigrok-cli` or PulseView.

## External hardware

Standard **3.3 V CMOS** digital I/O. Depending on the loaded protocol:

- **UART, SPI Modes 0–3, JTAG, I2S, DMX512, MIDI, WS2812B:** Direct 3.3 V wiring (optional 3.3 V-to-5 V level shifter for 5 V LED strips).
- **I2C, 1-Wire, PS/2:** External 2.2 kOhm–4.7 kOhm pull-up resistors to 3.3 V on active `uio` pins.
- **10BASE-T Ethernet (10 Mbps):** 1:1 pulse transformer (MagJack) + 100 Ohm termination across `uo[0]`/`uo[1]`, or direct loopback (`uo[0]->ui[6]`, `uo[2]->ui[7]`) for full-duplex on-chip testing.
- **USB 1.1 Low-Speed (1.5 Mbps):** 1.5 kOhm pull-up on `D-` (`uo[0]`) and 22 Ohm series resistors on `uo[0]`/`uo[1]`.
- **CAN 2.0A (1 Mbps):** 3.3 V CAN transceiver Pmod (e.g., SN65HVD230) connected to `uo[0]` / `ui[4]` / `uio[0]`.
