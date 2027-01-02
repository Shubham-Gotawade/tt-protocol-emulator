# SPI Target / Slave Mode 0 (CS_n=BIDIR0, SCLK=IN0, MOSI=IN1, MISO=uo[0]) @ 60 MHz
# Reactive target-mode operation responding directly to external master CS_n & SCLK edges.
engine 0:
  config dir = msb
  config init_out = 0
  config pin = IN0

  state IDLE:
    on fall(BIDIR0) & tx_valid -> shift=load_tx, out0=shift_bit, cnt=load8, flag=trig_trace, goto WAIT_RISE
  state WAIT_RISE:
    on lvl(BIDIR0) -> goto IDLE
    on rise(IN0)   -> goto SAMPLE_MOSI
  state SAMPLE_MOSI:
    on always -> pin=IN1, shift=shift_io, cnt=dec, goto WAIT_FALL
  state WAIT_FALL:
    on lvl(BIDIR0)           -> goto IDLE
    on cnt_zero              -> shift=push_rx, goto DONE_WAIT
    on fall(IN0) & !cnt_zero -> out0=shift_bit, goto WAIT_RISE
  state DONE_WAIT:
    on lvl(BIDIR0) -> goto IDLE
