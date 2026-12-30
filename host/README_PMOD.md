# RP2350 Demo Board Bring-Up & External Pmod Wiring Guide

`host/tt_runner.py` is a zero-dependency Python / MicroPython host controller for the **Tiny Tapeout RP2350 Demo Board** that configures the 60 MHz clock, streams any compiled **496-byte `.dsl` bitstream**, exchanges TX/RX FIFO bytes, and renders on-chip **`pin_trace`** captures directly in the terminal.

---

## 1. Quick Usage

### Offline Dry-Run on Host PC (Verifies Loader & ASCII Pin-Trace Renderer)
```bash
python3 host/tt_runner.py --dry-run
```

### Live Silicon Bring-Up on Tiny Tapeout RP2350 Demo Board (MicroPython)
```python
from host.tt_runner import MicroP4Host

host = MicroP4Host(clock_hz=60_000_000)
host.select_and_reset()
host.load_hex("ethernet_10baset_tx.hex")        # Streams 496-byte bitstream (HOST_CFG_EN=1)
host.push_tx(b"JS")                             # Pushes payload into HOST_TX FIFO
samples, trig_ts = host.read_pin_trace()        # Reads 64x16-bit triggered logic analyzer
host.print_ascii_trace(samples, trig_ts)        # Renders 60 MHz waveform in terminal
```

---

## 2. RP2350 ↔ ASIC Control Pin Mapping

| ASIC Pin | Signal Name | Direction (from RP2350) | Function |
|---|---|---|---|
| `ui[0]` | `HOST_CFG_EN` | Output | Hold `HIGH` to shift 3,968-bit (496-byte) LSB-first bitstream |
| `ui[1]` | `HOST_SCLK` | Output | SPI Mode 0 clock (data sampled on rising edge) |
| `ui[2]` | `HOST_MOSI` | Output | Serial bitstream input (`CFG_EN=1`) / Host command+TX (`DATA_EN=1`) |
| `ui[3]` | `HOST_DATA_EN` | Output | Hold `HIGH` during 16-bit SPI Mode 0 data/trace commands (`0x00`–`0x08`) |
| `uo[6]` | `HOST_MISO` | Input | Status byte (Byte 0) + RX FIFO / `pin_trace` byte (Byte 1) |
| `uo[7]` | `HOST_IRQ` | Input | Active-HIGH interrupt (`host_rx_valid \| trace_done \| oe_fault`) |

---

## 3. Protocol-Specific External Pmod Wiring (3.3 V CMOS)

All Tiny Tapeout user pins are **3.3 V digital CMOS**. Use the table below to connect external buses safely:

| Loaded Protocol | Active ASIC Pins | Required External Hardware |
|---|---|---|
| **UART TX / RX** | `uo[0]` (TX), `ui[4]` (RX) | Direct 3.3 V USB-UART Pmod (e.g., FT232 / CP210x) |
| **SPI Master (0–3)** | `uo[0]` (MOSI), `uo[1]` (SCLK), `uo[2]` (CS_n), `ui[4]` (MISO) | Direct 3.3 V SPI peripheral or loopback jumper |
| **I2C Master** | `uio[0]` (SDA), `uio[1]` (SCL) | Two `2.2 kΩ – 4.7 kΩ` pull-up resistors to `3.3 V` (`od_mode=1` locks `uio_out=0`) |
| **Dallas/Maxim 1-Wire** | `uio[0]` (DQ) | Single `4.7 kΩ` pull-up resistor to `3.3 V` |
| **WS2812B LED** | `uo[0]` (DIN) | Direct 3.3 V (short lead) or 74AHCT1G125 `3.3 V → 5 V` shifter for 5 V strips |
| **10BASE-T Ethernet TX** | `uo[0]` (TD+), `uo[1]` (TD-), `uo[2]` (`TP_IDL` indicator) | 1:1 Ethernet pulse transformer (MagJack, e.g., HanRun HR911105A) + `100 Ω` termination |
| **USB 1.1 Low-Speed TX** | `uo[0]` (D-), `uo[1]` (D+), `uo[2]` (SE0 indicator) | `1.5 kΩ` pull-up on D- (`uo[0]`) to `3.3 V` + `22 Ω` series resistors |
| **CAN 2.0A TX** | `uo[0]` (CAN_TX) | 3.3 V CAN transceiver Pmod (e.g., TI SN65HVD230) with `120 Ω` bus termination |
