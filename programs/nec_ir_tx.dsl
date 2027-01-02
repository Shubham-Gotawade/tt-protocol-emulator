# NEC Infrared Remote Pulse-Distance Modulation TX (exact 1:1 / 1:3 mark-space ratio @ 60 MHz)
# Demonstrates pulse-distance coding (fixed mark, variable space) distinct from WS2812B pulse-width coding.
engine 0:
  config dir = lsb
  config init_out = 0
  config tmr_a = 59
  config tmr_b = 179
  config tmr_c = 479

  state IDLE:
    on tx_valid -> out0=1, tmr=C, flag=trig_trace, goto AGC_SPC
  state AGC_SPC:
    on tmr_zero -> out0=0, tmr=B, goto LOAD_BYTE
  state LOAD_BYTE:
    on tmr_zero & tx_valid  -> shift=load_tx, cnt=load8, out0=1, tmr=A, goto BIT_SPC
    on tmr_zero & !tx_valid -> out0=1, tmr=A, goto STOP_END
  state BIT_SPC:
    on tmr_zero & !shift_bit -> out0=0, shift=shift_out, cnt=dec, tmr=A, goto NEXT_BIT
    on tmr_zero & shift_bit  -> out0=0, shift=shift_out, cnt=dec, tmr=B, goto NEXT_BIT
  state NEXT_BIT:
    on tmr_zero & !cnt_zero -> out0=1, tmr=A, goto BIT_SPC
    on tmr_zero & cnt_zero & tx_valid  -> shift=load_tx, cnt=load8, out0=1, tmr=A, goto BIT_SPC
    on tmr_zero & cnt_zero & !tx_valid -> out0=1, tmr=A, goto STOP_END
  state STOP_END:
    on tmr_zero -> out0=0, goto IDLE
