# Rulewire — Tiny Tapeout RP2350 Demo-Board Bring-Up & Pmod Guide

`host/tt_runner.py` drives fabricated **Rulewire** silicon (`tt_um_shubham_gotawade_proto`, `ttihp27a`, **60.0 MHz**) directly from the Tiny Tapeout RP2350 demo board (`ttboard.demoboard.DemoBoard`), with offline desktop dry-run support.

## 1. Quick Bring-Up Sequence (RP2350 MicroPython)

```python
from ttboard.demoboard import DemoBoard
from tt_runner import RulewireHost, load_hex_bitstream, extract_slice, render_trace_ascii, export_trace_vcd

tt = DemoBoard()
tt.shuttle.tt_um_shubham_gotawade_proto.enable()

host = RulewireHost(tt, clock_hz=60_000_000)

# 1) Full 524-byte bitstream load (resets all 4 engines, FIFOs, and pin_trace)
blob = load_hex_bitstream("wire_firewall.hex")
host.load_bitstream(blob)

# 2) Live Hitless Partial Reconfiguration (126 B ENG0 slice via SPI cmd 0x09 target=1)
#    ENG1, TOK0/TOK1, HOST_TX/RX, shared_flags[3:1], and pin_trace keep running at 60 MHz!
patched_blob = load_hex_bitstream("wire_firewall_patch.hex")
_, eng0_slice = extract_slice(patched_blob, "eng0")
host.load_partial_slice("eng0", eng0_slice)

# 3) Read 64x16 on-chip pin_trace / Live Rule Profiler and export VCD for sigrok-cli / PulseView
trig_ts, words = host.read_pin_trace()
print(render_trace_ascii(trig_ts, words, trace_src=2))
export_trace_vcd(words, "silicon_capture.vcd", clock_hz=60_000_000, trace_src=0)
```

## 2. Host SPI Command Table (`HOST_DATA_EN = ui[3] = 1`, `HOST_CFG_EN = ui[0] = 0`)

Every command is a 16-bit SPI Mode 0 transfer (`Byte 0 = cmd`, `Byte 1 = payload`). MISO Byte 0 always returns the live 8-bit `status_byte`:

| `cmd` | Action | MISO Byte 1 |
|---|---|---|
| `0x00` | Poll `status_byte` (`oe_fault`, `trace_done`, `host_rx_valid`, `!host_tx_full`, `tok0_valid`, `tok1_valid`, `eng13_act`, `eng02_act`) | `HOST_RX` peek |
| `0x01` | Push MOSI Byte 1 into 16-byte `HOST_TX` FIFO | `HOST_RX` peek |
| `0x02` | Pop 16-byte `HOST_RX` FIFO | Popped RX byte |
| `0x03` | Simultaneous `HOST_TX` push + `HOST_RX` pop | Popped RX byte |
| `0x04` | Read next `pin_trace` byte (auto-increment `0..127`, little-endian 64×16-bit words) | Trace byte |
| `0x05` / `0x06` | Read 16-bit trigger timestamp `trig_ts[7:0]` / `trig_ts[15:8]` | Timestamp byte |
| `0x07` | Re-arm `pin_trace` and clear sticky `oe_fault` | `status_byte` |
| `0x08` | Software-trigger `pin_trace` capture | `status_byte` |
| `0x09` | Select hitless partial reconfig target (`Byte 1[2:0]`: `0`=Full 524 B, `1..4`=ENG0..3 126 B, `5`=ENG0+WC0 134 B, `6`=ENG1+WC1 134 B; `7` clamps to `0`) | Previous target |

## 3. External Pmod / Physical Wiring Notes (3.3 V CMOS)

- **UART / SPI Modes 0–3 / JTAG / I2S / MIDI / DMX512:** Direct 3.3 V digital connection (`uo[0..5]`, `ui[4..7]`).
- **I2C / 1-Wire / PS/2:** External 2.2 kΩ–4.7 kΩ pull-ups to 3.3 V on active `uio` pins (`od_mode=1` hard-locks `uio_out=0` in silicon).
- **10BASE-T Ethernet:** 1:1 pulse transformer (MagJack) + 100 Ω termination across `uo[0]` (`TX+`) and `uo[1]` (`TX-`); loopback `uo[0] -> ui[6]` and `uo[2] -> ui[7]` for on-chip full-duplex verification.
- **USB 1.1 Low-Speed:** 1.5 kΩ pull-up on `D-` (`uo[0]`) + 22 Ω series resistors on `D-`/`D+`.
- **CAN 2.0A (1 Mbps):** 3.3 V CAN transceiver Pmod (e.g., SN65HVD230) on `uo[0]` (TXD) and `ui[4]` (RXD), or open-drain ACK drive on `uio[0]`.
- **WS2812B LEDs:** Optional 3.3 V → 5 V level shifter on `uo[0]`.

## 4. Offline Desktop Verification

```bash
python3 host/tt_runner.py --dry-run
```
