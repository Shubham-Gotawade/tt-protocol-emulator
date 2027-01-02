# DMX512-A Stage Lighting TX (250.000 kbaud: 92 us BREAK + 12 us MAB + 8N2 Slots + 4 us MTBF @ 60 MHz)
# Exact 240 cycles/bit (0.00% baud error), tmr_b=5519 (92.0 us BREAK), tmr_c=719 (12.0 us MAB).
engine 0:
  config dir = lsb
  config init_out = 1
  config tmr_a = 239
  config tmr_b = 5519
  config tmr_c = 719

  state IDLE:
    on tx_valid -> out0=0, tmr=B, flag=trig_trace, goto BREAK_HOLD
  state BREAK_HOLD:
    on tmr_zero -> out0=1, tmr=C, goto MAB_HOLD
  state MAB_HOLD:
    on tmr_zero -> shift=load_tx, out0=0, cnt=load8, tmr=A, goto DATA
  state DATA:
    on tmr_zero & !cnt_zero -> out0=shift_bit, shift=shift_out, cnt=dec, tmr=A, goto DATA
    on tmr_zero & cnt_zero  -> out0=1, tmr=A, goto STOP1
  state STOP1:
    on tmr_zero -> out0=1, tmr=A, goto STOP2
  state STOP2:
    on tmr_zero -> out0=1, tmr=A, goto MTBF
  state MTBF:
    on tmr_zero & tx_valid  -> shift=load_tx, out0=0, cnt=load8, tmr=A, goto DATA
    on tmr_zero & !tx_valid -> goto IDLE
