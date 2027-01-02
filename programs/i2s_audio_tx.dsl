# Philips I2S Stereo Digital Audio TX (uo[0]=SD, uo[1]=BCLK 1.500 MHz, uo[2]=WS/LRCLK @ 60 MHz)
# Textbook Philips I2S framing: WS transitions 1 BCLK cycle ahead of each channel's MSB (0=Left, 1=Right).
engine 0:
  config dir = msb
  config init_out = 4
  config tmr_a = 19

  state IDLE:
    on tx_valid -> shift=load_tx, out2=0, out1=0, out0=0, tmr=A, flag=trig_trace, goto PAD_HI
  state PAD_HI:
    on tmr_zero -> out1=1, cnt=load8, tmr=A, goto BIT_LO
  state BIT_LO:
    on tmr_zero -> out1=0, out0=shift_bit, cnt=dec, goto BIT_WS
  state BIT_WS:
    on !cnt_zero -> tmr=A, goto BIT_HI
    on cnt_zero  -> out2=toggle, tmr=A, goto BIT_HI
  state BIT_HI:
    on tmr_zero & !cnt_zero            -> out1=1, shift=shift_out, tmr=A, goto BIT_LO
    on tmr_zero & cnt_zero & tx_valid  -> out1=1, shift=load_tx, cnt=load8, tmr=A, goto BIT_LO
    on tmr_zero & cnt_zero & !tx_valid -> out1=1, tmr=A, goto DONE
  state DONE:
    on tmr_zero -> out1=0, out0=0, out2=1, goto IDLE
