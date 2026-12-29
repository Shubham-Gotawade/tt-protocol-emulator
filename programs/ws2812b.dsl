# WS2812B 800 kHz RGB LED Pulse-Width Protocol @ 60 MHz (0 RTL edits!)
# T0H = 24 cyc (400 ns), T1H = 48 cyc (800 ns), T0L = 51 cyc (850 ns), T1L = 24 cyc (400 ns)
engine 0:
  config dir = msb
  config init_out = 0
  config tmr_a = 23
  config tmr_b = 47
  config tmr_c = 50

  state IDLE:
    on tx_valid -> shift=load_tx, cnt=load8, goto BIT_START
  state BIT_START:
    on shift_bit  -> out0=1, tmr=B, goto T1_HIGH
    on !shift_bit -> out0=1, tmr=A, goto T0_HIGH
  state T1_HIGH:
    on tmr_zero -> out0=0, shift=shift_out, cnt=dec, tmr=A, goto LOW_WAIT
  state T0_HIGH:
    on tmr_zero -> out0=0, shift=shift_out, cnt=dec, tmr=C, goto LOW_WAIT
  state LOW_WAIT:
    on tmr_zero & !cnt_zero -> goto BIT_START
    on tmr_zero & cnt_zero  -> goto IDLE
