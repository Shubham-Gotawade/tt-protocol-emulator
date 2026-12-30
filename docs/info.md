<!---
This file is used to generate your project datasheet. Please fill in the information below and delete any unused
sections.
-->

## How it works

**Micro-P4 Quad** is a PC-less, **4-engine Parallel Match-Action Reactive Wire Engine ASIC** designed for general-purpose post-silicon serial protocol emulation on **IHP 130nm CMOS5L** (`8x4` tiles, **60 MHz**).

Instead of implementing fixed protocol peripherals or blocking on sequential software/PIO wait instructions, Micro-P4 Quad evaluates **64 parallel 56-bit match-action rules every clock cycle** (`4 engines × 16 rules`) with deterministic lowest-index priority:

* **Four Parallel Match-Action Engines (`ma_engine.v`):** Each engine matches simultaneously against its 4-bit state, synchronized pin levels and rising/falling edges (2-FF + edge-detect), a 16-bit timer (`tmr_a/b/c`), a 4-bit bit counter, FIFO availability, active shift bit, a **4-bit shared hardware event bus** (`shared_flags[3:0]`), and framing-codec status (`stuff_hit` / `crc_done` / `crc_zero`).
* **Four 8-Byte Synchronous FIFOs (`sync_fifo.v`):** Dedicated `HOST_TX` and `HOST_RX` FIFOs plus two inter-engine Token FIFOs (`TOK0`, `TOK1`) enable autonomous zero-CPU protocol bridging (e.g., UART RX → SPI TX) while Engines 2 and 3 execute independent tasks concurrently.
* **Dual Protocol-Agnostic Wire Framing Codecs (`wire_codec.v`):** Attached to Engines 0 and 1, providing software-configurable **CRC-5/8/15/16/32** (arbitrary 32-bit polynomial, LSB/MSB, init, XOR-out), **run-length bit-stuffing** (USB 6×1, CAN 5×-identical, HDLC 5×1), and **hardware line coding** (bypass, NRZI differential + SE0, IEEE 802.3 Manchester differential). Zero protocol state machines are hardcoded in RTL.
* **On-Chip Triggered Logic Analyzer (`pin_trace.v`):** A 64×16-bit circular buffer + 16-bit cycle timestamp captures 32 pre-trigger and 32 post-trigger cycles upon any engine rule trigger or host command, readable over Host SPI.
* **Electrical Safety Guards:** Hardware open-drain interlock (`od_mode=1` unconditionally forces `uio_out=0`, verified by unbounded SymbiYosys k-induction) plus a global `pin_oe_mask[7:0]` guard that blocks unauthorized bidirectional drives and latches a sticky `oe_fault` status flag.

## How to test

1. **Reset:** Assert `rst_n = 0` for at least 10 cycles at **60 MHz** (`uio_oe[7:0]` is guaranteed `0x00`).
2. **Load 496-Byte Bitstream:** Compile any `.dsl` program with `python3 tools/p4c.py programs/<name>.dsl -o prog.hex`. Hold `HOST_CFG_EN` (`ui[0]`) HIGH and shift all 496 bytes (3,968 bits, LSB-first) into `HOST_MOSI` (`ui[2]`) on rising edges of `HOST_SCLK` (`ui[1]`).
3. **Run & Exchange Data:** Release `HOST_CFG_EN` LOW. Drive 16-bit SPI Mode 0 transfers with `HOST_DATA_EN` (`ui[3]`) HIGH:
   * `cmd = 0x01`: push Byte 1 into `HOST_TX` FIFO (MISO Byte 0 returns live status byte).
   * `cmd = 0x02`: pop `HOST_RX` FIFO (returned on MISO Byte 1).
   * `cmd = 0x04` / `0x05` / `0x06` / `0x07`: read `pin_trace` buffer bytes, read 16-bit trigger timestamp, or re-arm trace & clear `oe_fault`.
4. **RP2350 Bring-Up:** Use `host/tt_runner.py` on the Tiny Tapeout RP2350 demo board to load bitstreams, stream bytes, and dump ASCII Pin-Trace waveforms.

## External hardware

The ASIC drives standard **3.3 V CMOS** digital pins. Depending on the loaded `.dsl` protocol:

* **UART, SPI Modes 0–3, WS2812B:** Direct 3.3 V digital wiring (optional 3.3 V→5 V shifter for 5 V LED strips).
* **I2C, 1-Wire, PS/2:** External 2.2 kΩ–4.7 kΩ pull-up resistors to 3.3 V on the active `uio` pins.
* **10BASE-T Ethernet TX:** External 1:1 Ethernet pulse transformer (MagJack) + 100 Ω termination on `uo[0]`/`uo[1]`.
* **USB 1.1 Low-Speed TX:** External 1.5 kΩ pull-up on D- (`uo[0]`) + 22 Ω series resistors.
* **CAN 2.0A TX:** External 3.3 V CAN transceiver Pmod (e.g., SN65HVD230) connected to `uo[0]`.
