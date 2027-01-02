# Wiegand RFID Dual-Rail Active-Low Pulse Protocol TX (uo[0]=D0, uo[1]=D1, both idle HIGH @ 60 MHz)
# Distinct dual-rail one-hot pulse modulation: '0' pulses D0 low, '1' pulses D1 low (never both low).
# Scaled 60x for fast GLS (50 cyc pulse, 200 cyc gap; real 50 us / 1.0 ms uses tmr_a=2999, tmr_b=59999).
engine 0:
  config dir = msb
  config init_out = 3
  config tmr_a = 49
  config tmr_b = 199

  state IDLE:
    on tx_valid -> shift=load_tx, cnt=load8, flag=trig_trace, goto PULSE
  state PULSE:
    on !shift_bit -> out0=0, out1=1, tmr=A, goto GAP
    on shift_bit  -> out0=1, out1=0, tmr=A, goto GAP
  state GAP:
    on tmr_zero -> out0=1, out1=1, shift=shift_out, cnt=dec, tmr=B, goto NEXT
  state NEXT:
    on tmr_zero & !cnt_zero            -> goto PULSE
    on tmr_zero & cnt_zero & tx_valid  -> shift=load_tx, cnt=load8, goto PULSE
    on tmr_zero & cnt_zero & !tx_valid -> goto IDLE
