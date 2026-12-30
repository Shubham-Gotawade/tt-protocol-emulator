<!---
This file is used to generate your project datasheet. Please fill in the information below and delete any unused
sections.
-->

## How it works

**Micro-P4 Quad** is a PC-less, **4-engine Parallel Match-Action Reactive Wire Engine ASIC** designed for general-purpose post-silicon serial protocol emulation on **IHP 130nm CMOS5L** (`8x4` tiles, `1.208 mm^2`, **60 MHz**).

Rather than hardcoding fixed protocol peripherals or blocking on sequential software/PIO wait loops, Micro-P4 Quad evaluates **64 parallel 56-bit match-action rules every clock cycle** (`4 engines x 16 rules`) with deterministic lowest-index priority and zero SRAM macros:

* **Four Parallel Match-Action Engines (`ma_engine.v`):** Each engine simultaneously matches its 4-bit state, 2-FF synchronized pin levels and rising/falling edges, 16-bit timer (`tmr_a/b/c`), 4-bit bit counter, FIFO status, active shift bit, a **1-cycle 4-bit shared event bus** (`shared_flags[3:0]`), and framing-codec status (`stuff_hit` / `crc_done` / `crc_zero`).
* **Four 8-Byte Synchronous FIFOs (`sync_fifo.v`):** Dedicated `HOST_TX` and `HOST_RX` FIFOs plus two inter-engine Token FIFOs (`TOK0`, `TOK1`) enable autonomous zero-CPU protocol bridging (e.g., UART RX to SPI TX) while Engines 2 and 3 run independent channels concurrently.
* **Dual Protocol-Agnostic Wire Framing Codecs (`wire_codec.v`):** Attached to Engines 0 and 1, providing software-configurable **CRC-5/8/15/16/32** (arbitrary 32-bit polynomial, LSB/MSB, init, XOR-out), **run-length bit-stuffing** (USB 6x1, CAN 5-identical, HDLC 5x1), and **hardware line coding** (bypass, NRZI differential + SE0, IEEE 802.3 Manchester differential). Zero protocol state machines are hardcoded in RTL.
* **On-Chip Triggered Logic Analyzer (`pin_trace.v`):** A 64x16-bit circular buffer and 16-bit trigger timestamp capture 32 pre-trigger and 32 post-trigger cycles upon any rule trigger or host command, readable over Host SPI.
* **Formally Verified Electrical Safety Guards:** Hardware open-drain interlock (`od_mode=1` unconditionally forces `uio_out=0`, proved via unbounded SymbiYosys k-induction) plus a global `pin_oe_mask[7:0]` guard that blocks unauthorized bidirectional drives and latches sticky `oe_fault`.

## How to test

1. **Reset:** Assert `rst_n = 0` for at least 10 cycles at **60 MHz** (`uio_oe[7:0]` is guaranteed `0x00`).
2. **Load 496-Byte Bitstream:** Compile any `.dsl` program with `python3 tools/p4c.py programs/<name>.dsl -o prog.hex`. Hold `HOST_CFG_EN` (`ui[0]`) HIGH and shift all 496 bytes (3,968 bits, LSB-first) into `HOST_MOSI` (`ui[2]`) on rising edges of `HOST_SCLK` (`ui[1]`).
3. **Run & Exchange Data:** Release `HOST_CFG_EN` LOW. Drive 16-bit SPI Mode 0 transfers with `HOST_DATA_EN` (`ui[3]`) HIGH:
   * `cmd = 0x00`: poll live status byte on MISO Byte 0.
   * `cmd = 0x01`: push MOSI Byte 1 into `HOST_TX` FIFO.
   * `cmd = 0x02`: pop `HOST_RX` FIFO onto MISO Byte 1.
   * `cmd = 0x04` / `0x05` / `0x06` / `0x07` / `0x08`: read `pin_trace` buffer bytes, read 16-bit trigger timestamp, re-arm trace and clear `oe_fault`, or software-trigger capture.
4. **RP2350 Bring-Up:** Run `host/tt_runner.py` on the Tiny Tapeout RP2350 demo board to load compiled bitstreams, stream bytes, and render ASCII Pin-Trace waveforms.

## External hardware

The ASIC drives standard **3.3 V CMOS** digital pins. Depending on the loaded `.dsl` protocol:

* **UART, SPI Modes 0–3, WS2812B:** Direct 3.3 V digital wiring (optional 3.3 V to 5 V level shifter for 5 V LED strips).
* **I2C, 1-Wire:** External 2.2 kOhm–4.7 kOhm pull-up resistors to 3.3 V on the active `uio` pins.
* **10BASE-T Ethernet TX:** External 1:1 Ethernet pulse transformer (MagJack) and 100 Ohm termination across `uo[0]`/`uo[1]`.
* **USB 1.1 Low-Speed TX:** External 1.5 kOhm pull-up on D- (`uo[0]`) and 22 Ohm series resistors on `uo[0]`/`uo[1]`.
* **CAN 2.0A TX:** External 3.3 V CAN transceiver Pmod (e.g., SN65HVD230) connected to `uo[0]`.
