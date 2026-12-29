# SPI Master Mode 3 (CPOL=1, CPHA=1) Full-Duplex
engine 0:
  config dir = msb
  config pin = IN0
  config init_out = 6
  config tmr_a = 10

  state IDLE:
    on tx_valid -> shift=load_tx, out2=0, out1=1, cnt=load8, tmr=A, goto CLK_HIGH
  state CLK_HIGH:
    on tmr_zero -> out1=0, out0=shift_bit, tmr=A, goto CLK_LOW
  state CLK_LOW:
    on tmr_zero -> out1=1, shift=shift_io, cnt=dec, tmr=A, goto CHK
  state CHK:
    on !cnt_zero           -> goto CLK_HIGH
    on tmr_zero & cnt_zero -> out2=1, shift=push_rx, goto IDLE
