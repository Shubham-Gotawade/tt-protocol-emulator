# RP2350 Bring-Up & External Pmod Physical-Layer Guide

The Micro-P4 v1.0 Quad ASIC operates natively at **3.3 V CMOS digital logic** on the Tiny Tapeout RP2350 demo board at **60.0 MHz** (verified RP2350 clock divider: 120 MHz PLL ÷ 2).

## Pin Map Summary

| Tiny Tapeout Pins | Signal Role | Electrical Notes |
|---|---|---|
| `ui[3:0]`, `uo[6:7]` | Host SPI (`CFG_EN`, `SCLK`, `MOSI`, `DATA_EN`, `MISO`, `RX_VALID`) | Driven directly by RP2350 via `host/tt_runner.py` |
| `uo[2:0]`, `ui[5:4]` | Engine 0 dedicated TX/RX/differential pair (`TX+/TX-/TP_IDL` or `D-/D+/SE0`) | Direct 3.3 V CMOS or external PHY Pmod |
| `uo[5:3]`, `ui[7:6]` | Engine 1 dedicated TX/RX/differential pair | Direct 3.3 V CMOS or external PHY Pmod |
| `uio[1:0]` .. `uio[7:6]` | Engines 0–3 bidirectional pins | Hardware open-drain interlocked (`od_mode=1` locks `uio_out=0`) + global `pin_oe_mask[7:0]` guard |

## External Passive / Transceiver Requirements (Honest Physical-Layer Scope)

Like all digital-only CMOS ASICs on Tiny Tapeout, protocols with non-CMOS line levels or open-drain buses require standard passive or transceiver Pmods:

| Protocol | Digital Framing on Silicon | External Pmod Requirement |
|---|---|---|
| **UART / SPI 0–3 / WS2812B** | 100% on-chip | Direct 3.3 V wire (optional 3.3 V→5 V level shifter for 5 V WS2812B LEDs) |
| **I2C / 1-Wire / PS/2** | 100% on-chip (hardware open-drain interlock) | 2.2 kΩ–4.7 kΩ pull-up resistors to 3.3 V on `uio` pins |
| **10BASE-T Ethernet TX** | 10.000 Mbps differential Manchester + live CRC-32 FCS + TP_IDL | 1:1 Ethernet pulse transformer (e.g., HanRun HR911105A MagJack) + 100 Ω series/termination resistors on `uo[0]`/`uo[1]` |
| **USB 1.1 Low-Speed TX** | 1.5000 Mbps NRZI + 6-ones stuffing + CRC-16 + 80-cycle SE0 EOP | 1.5 kΩ pull-up on D- (`uo[0]`) + 22 Ω series resistors for 3.3 V USB signaling |
| **CAN 2.0A TX** | 1.000 Mbps 5-identical bit-stuffing + live CRC-15 | 3.3 V CAN transceiver Pmod (e.g., SN65HVD230 / TJA1051T/3) wired to `uo[0]` |
