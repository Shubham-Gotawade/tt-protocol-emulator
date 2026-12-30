# Quad-Engine Concurrent Showcase:
#   ENG0: UART RX (115200) -> TOK0 FIFO + sets shared_flag[0] + triggers pin_trace
#   ENG1: SPI Mode 0 Master TX <- TOK0 FIFO
#   ENG2: Independent open-drain pulse generator on uio[4]
#   ENG3: 1-cycle hardware flag-synchronized responder on uio[6] (reacts to shared_flag[0])
engine 0:
  config dir = lsb
  config pin = IN0
  config rx_dst_fifo = tok0
  config tmr_a = 259
  config tmr_b = 520

  state IDLE:
    on pin_fall -> tmr=A, flag=trig_trace, goto START
  state START:
    on tmr_zero & !pin_lvl -> tmr=B, cnt=load8, goto DATA
    on tmr_zero & pin_lvl  -> goto IDLE
  state DATA:
    on tmr_zero & !cnt_zero -> shift=shift_in, cnt=dec, tmr=B, goto DATA
    on cnt_zero             -> shift=push_rx, flag=set, goto STOP
  state STOP:
    on tmr_zero -> flag=clr, goto IDLE

engine 1:
  config dir = msb
  config pin = IN0
  config tx_src_fifo = tok0
  config init_out = 4
  config tmr_a = 10

  state IDLE:
    on tx_valid -> shift=load_tx, out2=0, out1=0, cnt=load8, goto LEAD
  state LEAD:
    on always -> out0=shift_bit, tmr=A, goto CLK_LOW
  state CLK_LOW:
    on tmr_zero -> out1=1, shift=shift_io, cnt=dec, tmr=A, goto CLK_HIGH
  state CLK_HIGH:
    on tmr_zero & !cnt_zero -> out1=0, out0=shift_bit, tmr=A, goto CLK_LOW
    on tmr_zero & cnt_zero  -> out1=0, out2=1, shift=push_rx, goto IDLE

engine 2:
  config od_mode = 1
  config tmr_a = 19

  state HIGH:
    on tmr_zero -> oe0=pull, tmr=A, goto LOW
  state LOW:
    on tmr_zero -> oe0=release, tmr=A, goto HIGH

engine 3:
  config od_mode = 1
  config flag_sel = 0
  config tmr_a = 39

  state WAIT_FLAG:
    on flag_in -> oe0=pull, tmr=A, goto ASSERTED
  state ASSERTED:
    on tmr_zero -> oe0=release, goto WAIT_FLAG
