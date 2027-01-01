# Rulewire — Protocol DSL Programmer's Guide

Write and verify a new serial protocol for frozen **Rulewire** silicon in minutes. The zero-dependency compiler (`tools/p4c.py`) lowers `.dsl` programs into exact **524-byte bitstreams** and rejects **6 electrical hazard classes** before anything reaches hardware, while `tools/rulewire_cert.py` emits a deterministic timing certificate and exports **126 B / 134 B** hitless partial-reconfiguration slices.

---

## 1. Compiling, Certifying & Exporting Partial Slices

```bash
# Compile a full 524-byte hex bitstream + inspect pad-aware report:
python3 tools/p4c.py programs/wire_firewall.dsl -o /tmp/fw.hex --report

# Emit a Static Deterministic Timing & Electrical Safety Certificate:
python3 tools/rulewire_cert.py programs/ethernet_10baset_loopback.dsl

# Export a 126-byte live hot-swap slice for ENG0 (SPI cmd 0x09 target=1):
python3 tools/rulewire_cert.py programs/wire_firewall.dsl --slice eng0 -o /tmp/fw_eng0.hex

# Export a 134-byte live hot-swap slice for ENG0 + Wire Codec 0 (SPI cmd 0x09 target=5):
python3 tools/rulewire_cert.py programs/can_rx_inbit_ack.dsl --slice eng0_wc0 -o /tmp/can_e0wc0.hex
```

---

## 2. Chip-Level Directives (`chip ...`)

| Directive | Values | Purpose |
|---|---|---|
| `chip pin_oe_mask = 0xFF` | 8-bit bitmask | Global hardware allow-list for `uio_oe[7:0]`; disallowed drives are blocked and latch `oe_fault` |
| `chip trace_src = profiler` | `pins` (0), `oe` (1), `profiler` (2), `telemetry` (3) | Selects what `64×16` `pin_trace` records |
| `chip auto_trig_oe = 1` | `0` / `1` | Hardware wire breakpoint on any `oe_violation` |
| `chip auto_trig_flag0 = 1` | `0` / `1` | Hardware wire breakpoint when ENG0 asserts `flag=set` (used by Wire Firewall) |

---

## 3. Engine Configuration (`engine 0..3:`)

- **Timing & Bit Order:** `config dir = lsb | msb`, `config tmr_a/b/c = <0..65535>` (period = `N + 1` cycles at 60.0 MHz), `config tmr_src = clk | codec` (drives timer from NCO/DPLL tick).
- **1-Cycle Masked Byte Matcher:** `config match_val = 0xD5`, `config match_mask = 0xFF` — asserts `byte_eq` in 1 cycle whenever `((shift_reg ^ match_val) & match_mask) == 0`.
- **FIFOs & Sync:** `config tx_src_fifo = tok0 | tok1` (omitted = `HOST_TX`), `config rx_dst_fifo = tok0 | tok1` (omitted = `HOST_RX`), `config flag_sel = 0..3`, `config codec_ev_sel = stuff_hit | crc_done | crc_zero`.
- **Pad Safety:** `config od_mode = 1` (locks `uio_out=0` in silicon for I2C / 1-Wire / PS/2), `config init_out = <0..7>`.

---

## 4. Bidirectional Codec Configuration (`codec 0..1:`)

- **CRC:** `crc_poly = 0xEDB88320`, `crc_width = 5 | 8 | 15 | 16 | 32`, `crc_lsb = 0 | 1`, `crc_init_ones = 0 | 1`, `crc_xor_out = 0 | 1`.
- **Bit-Stuffing & Line Coding:** `stuff_mode = off | usb | can | hdlc`, `line_mode = bypass | nrzi_diff | manchester_diff | nrzi_se`, `init_nrzi = 0 | 1`, `enable = 1`.
- **Fractional NCO & Hardware DPLL:** `rx_mode = nco (0) | nrz (1) | nrzi (2) | manchester (3)`, `rx_pin = 0..3`, `rate_cfg = <16-bit NCO step or 8-bit DPLL bit-period/sample>`.

---

## 5. Rule Syntax & Priority

Rules inside each `state <NAME>:` block are evaluated in parallel every 16.67 ns cycle; if multiple rules match simultaneously, the **lowest rule index wins deterministically** via the depth-4 `4×4` priority tree:

```text
state INSPECT:
  on byte_eq  -> out0=1, flag=set, goto STOP     # Drops forbidden byte + fires auto_trig_flag0 breakpoint
  on !byte_eq -> shift=push_rx, goto STOP        # Forwards clean byte to TOK0 -> ENG1
```

### 6 Compile-Time Static Safety Hazards Caught by `p4c.py`
1. Bidirectional OE drive without `od_mode = 1` or explicit push-pull acknowledgement (`pp_bidir = 1`).
2. `pin_oe_mask` conflict (rule drives a bidirectional pin forbidden by chip-level `pin_oe_mask`).
3. Unreachable state or undefined `goto` target.
4. Rule capacity overflow (`> 16` rules per engine) or timer/register range overflow.
5. Conflicting or shadowed identical predicates within the same state.
6. Multi-engine FIFO / pin ownership collisions.
