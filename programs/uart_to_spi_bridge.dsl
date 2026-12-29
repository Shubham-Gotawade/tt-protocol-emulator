# Zero-CPU Autonomous Bridge: Engine 0 (UART RX) -> Token FIFO -> Engine 1 (SPI Mode 0)
engine 0:
  config dir = lsb
  config pin = IN0
  config rx_dst_fifo = 1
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

engine 1:
  config dir = msb
  config pin = IN0
  config tx_src_fifo = 1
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
