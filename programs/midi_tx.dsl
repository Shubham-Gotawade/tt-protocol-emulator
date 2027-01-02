# MIDI 1.0 TX (Exact 31,250.00 baud = 1,920.000 cycles/bit @ 60.000 MHz, 0.0000% baud error!)
# Standard 8N1 serial framing (e.g., Note-On 0x90 0x3C 0x7F).
engine 0:
  config dir = lsb
  config init_out = 1
  config tmr_a = 1919

  state IDLE:
    on tx_valid -> shift=load_tx, out0=0, cnt=load8, tmr=A, flag=trig_trace, goto DATA
  state DATA:
    on tmr_zero & !cnt_zero -> out0=shift_bit, shift=shift_out, cnt=dec, tmr=A, goto DATA
    on tmr_zero & cnt_zero  -> out0=1, tmr=A, goto STOP
  state STOP:
    on tmr_zero -> goto IDLE
