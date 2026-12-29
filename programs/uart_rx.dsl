# UART RX 8N1 (115200 baud @ 60 MHz) with 1-cycle start-bit glitch rejection
engine 0:
  config dir = lsb
  config pin = IN0
  config tmr_a = 259
  config tmr_b = 520

  state IDLE:
    on pin_fall -> tmr=A, goto START
  state START:
    on tmr_zero & !pin_lvl -> tmr=B, cnt=load8, goto DATA
    on tmr_zero & pin_lvl  -> goto IDLE
  state DATA:
    on tmr_zero & !cnt_zero -> shift=shift_in, cnt=dec, tmr=B, goto DATA
    on cnt_zero             -> shift=push_rx, goto STOP
  state STOP:
    on tmr_zero -> goto IDLE
