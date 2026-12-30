# Micro-P4 Quad — Protocol DSL Programmer's Guide

Write a brand-new serial protocol for frozen Micro-P4 Quad silicon in minutes. The zero-dependency compiler (`tools/p4c.py`) lowers human-readable `.dsl` programs into **496-byte bitstreams** and runs **6 static safety checks** before anything touches hardware.

---

## 1. Quick Compile & Inspect

```bash
# Compile to a 496-byte hex image and print rule/state/timing summary:
python3 tools/p4c.py programs/ethernet_10baset_tx.dsl -o build/eth.hex --report

# Run full offline compiler + golden simulator self-test:
python3 tools/selftest.py
```

---

## 2. Language Structure

A `.dsl` program consists of optional chip-level guards followed by 1 to 4 `engine` blocks:

```text
chip pin_oe_mask = 0xFF          # Global hardware OE allow-mask for uio[7:0]
chip trace_src   = 0             # 0 = sample uio_in[7:0], 1 = sample safe_uio_oe[7:0]

engine 0:
  config dir = lsb               # lsb | msb
  config init_out = 1            # 3-bit reset/cfg_hold idle output for out[2:0]
  config tmr_a = 520             # 16-bit timer reload A (cycles - 1 @ 60 MHz)
  config tmr_b = 259             # 16-bit timer reload B
  config tmr_c = 100             # 16-bit timer reload C
  config pin = IN0               # Default monitored pin: IN0 | IN1 | BIDIR0 | BIDIR1
  config tx_src_fifo = host      # host | tok0 | tok1
  config rx_dst_fifo = host      # host | tok0 | tok1
  config od_mode = 0             # 1 = unconditional open-drain (uio_out hard-tied 0)
  config pp_bidir = 0            # 1 = push-pull bidirectional drive on engine's uio pair
  config flag_sel = 0            # Select shared_flags[0..3] feeding `flag_in`

  # Optional Wire Codec (Engine 0 and Engine 1 only):
  config codec_ev = stuff_hit    # stuff_hit | crc_done | crc_zero
  config crc_poly = 0xEDB88320   # Arbitrary 32-bit CRC polynomial
  config crc_width = 32          # 5 | 8 | 15 | 16 | 32
  config crc_lsb = 1             # 1 = reflected LSB-first, 0 = MSB-first
  config crc_init_ones = 1       # 1 = init all 1s, 0 = init 0
  config crc_xor_out = 1         # 1 = invert output CRC bits
  config stuff_mode = off        # off | usb (6x1) | can (5-same) | hdlc (5x1)
  config line_mode = bypass      # bypass | nrzi_diff | manchester | nrzi_se
  config init_nrzi = 0           # Initial NRZI state on crc_reset

  state IDLE:
    on tx_valid -> shift=load_tx, out0=0, cnt=load8, tmr=A, flag=trig_trace, goto DATA
  state DATA:
    on tmr_zero & !cnt_zero -> out0=shift_bit, shift=shift_out, cnt=dec, tmr=A, goto DATA
    on tmr_zero & cnt_zero  -> out0=1, tmr=A, goto STOP
  state STOP:
    on tmr_zero -> goto IDLE
```

---

## 3. Match Conditions & Actions Reference

### 3.1 Match Predicates (`on <cond1> & <cond2> -> ...`)
Every predicate can be negated with `!` (or write `on always -> ...`):

| Predicate | Hardware Source | Meaning |
|---|---|---|
| `tmr_zero` | `tmr == 0` | 16-bit countdown timer expired |
| `cnt_zero` | `cnt == 0` | 4-bit bit counter reached zero |
| `tx_valid` | Selected TX FIFO | At least 1 byte available in `tx_src_fifo` |
| `shift_bit` | Active shift reg bit | `shift_reg[7]` (`dir=msb`) or `shift_reg[0]` (`dir=lsb`) |
| `pin_lvl`, `pin_rise`, `pin_fall` | Synchronized default pin | Current level, rising edge, or falling edge |
| `lvl(P)`, `rise(P)`, `fall(P)` | Explicit pin `P` | Overrides `pin_sel` for this rule (`IN0`, `IN1`, `BIDIR0`, `BIDIR1`) |
| `flag_in` | `shared_flags[flag_sel]` | 1-cycle cross-engine hardware signal |
| `stuff_hit` / `crc_done` / `crc_zero` | Attached `wire_codec` | Must match `config codec_ev` on Engines 0–1 |

### 3.2 Parallel Single-Cycle Actions (`-> act1, act2, goto NEXT`)

| Action | Options | Hardware Effect |
|---|---|---|
| `out0=` | `0`, `1`, `shift_bit` | Drives `out[0]` (also feeds `wire_codec` data input) |
| `out1=` / `out2=` | `0`, `1`, `toggle` | Drives `out[1]` (Manchester clock / SPI SCLK) and `out[2]` (`TP_IDL` / SE0 / CS) |
| `oe0=` / `oe1=` | `release`, `pull`, `od_shift` (`oe0`), `toggle` (`oe1`) | Drives bidirectional output enable (gated by `od_mode` & `pin_oe_mask`) |
| `tmr=` | `A`, `B`, `C` | Loads `tmr_a/b/c` (exact interval = `reload + 1` cycles); omitted = decrement |
| `cnt=` | `load8`, `load7`, `dec` | Loads `8`, loads `7`, or decrements 4-bit counter |
| `shift=` | `load_tx`, `load_tx_shift`, `shift_out`, `shift_in`, `shift_io`, `push_rx`, `push_pin` | `load_tx_shift` pops TX FIFO, emits bit 0 immediately, and pre-shifts for zero-gap streaming |
| `wire=` | `crc_step`, `crc_out`, `crc_reset` | Steps CRC, emits/shifts next CRC bit onto `out0`, or resets codec |
| `stuff=` | `1` | Emits `codec_stuff_val` onto `out0` & updates bit-stuffer/NRZI without stepping CRC |
| `flag=` | `set`, `clr`, `trig_trace` | Sets/clears `shared_flags[eng_id]` or fires the 64×16-bit `pin_trace` trigger |
| `goto` | `<STATE_NAME>` | Transitions 4-bit FSM state on next rising clock edge |

---

## 4. Built-In 6-Rule Static Safety Verifier

Before emitting a 496-byte bitstream, `p4c.py` refuses to compile any program that triggers these hazards:

| Tag | What It Catches | How To Fix |
|---|---|---|
| `[OD-HAZARD]` | Rule uses `oe0`/`oe1` without enabling `od_mode = 1` or `pp_bidir = 1` | Set `config od_mode = 1` (open-drain) or `config pp_bidir = 1` |
| `[OE-MASK]` | Rule drives a `uio` pin masked to `0` by `chip pin_oe_mask` | Update `pin_oe_mask` (or set `allow_oe_fault = 1` only for fault-injection tests) |
| `[UNREACHABLE]` | State cannot be reached from the first declared state (`state 0`) | Remove dead state or add transition |
| `[SHADOWED]` | Rule `#j` can never fire because earlier rule `#i` strictly subsumes its mask/match | Place more specific condition earlier in the state block |
| `[PAD-TIMING]` | `tmr_a/b/c < 2` cycles on a loaded timer | Use `>= 2` cycles (e.g., `tmr_a = 2` = `3` cycles = `50 ns` @ 60 MHz) |
| `[CODEC-LANE]` | `wire=`/`stuff=` or codec config placed on Engine 2 or Engine 3 | Move framing lane to Engine 0 or Engine 1 |
