# PS/2 Device-to-Host Open-Drain TX (uio[0]=DATA, uio[1]=CLK) with Hardware Odd Parity @ 60 MHz
# Post-freeze generality showcase: repurposes programmable wire_codec (crc_poly=0x01, crc_lsb=1)
# as an exact 1-bit hardware parity accumulator! crc_zero=1 => even 1-count => odd parity bit=1.
engine 0:
  config dir = lsb
  config pin = BIDIR0
  config od_mode = 1
  config tmr_a = 119
  config tmr_b = 239
  config codec_ev = crc_zero
  config crc_poly = 0x00000001
  config crc_width = 5
  config crc_lsb = 1
  config crc_init_ones = 0
  config crc_xor_out = 0
  config line_mode = bypass

  state IDLE:
    on tx_valid -> wire=crc_reset, shift=load_tx, cnt=load8, oe0=pull, tmr=A, flag=trig_trace, goto START_CLK
  state START_CLK:
    on tmr_zero -> oe1=pull, tmr=B, goto START_REL
  state START_REL:
    on tmr_zero -> oe1=release, tmr=A, goto BIT_SETUP
  state BIT_SETUP:
    on tmr_zero & !cnt_zero -> oe0=od_shift, wire=crc_step, shift=shift_out, cnt=dec, tmr=A, goto BIT_LOW
    on tmr_zero & cnt_zero & crc_zero  -> oe0=release, tmr=A, goto PAR_LOW
    on tmr_zero & cnt_zero & !crc_zero -> oe0=pull,    tmr=A, goto PAR_LOW
  state BIT_LOW:
    on tmr_zero -> oe1=pull, tmr=B, goto BIT_HIGH
  state BIT_HIGH:
    on tmr_zero -> oe1=release, tmr=A, goto BIT_SETUP
  state PAR_LOW:
    on tmr_zero -> oe1=pull, tmr=B, goto PAR_HIGH
  state PAR_HIGH:
    on tmr_zero -> oe1=release, tmr=A, goto STOP_SETUP
  state STOP_SETUP:
    on tmr_zero -> oe0=release, tmr=A, goto STOP_LOW
  state STOP_LOW:
    on tmr_zero -> oe1=pull, tmr=B, goto STOP_HIGH
  state STOP_HIGH:
    on tmr_zero -> oe1=release, tmr=B, goto IDLE
