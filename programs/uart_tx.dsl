# UART TX 8N1 (115200 baud @ 60 MHz: 521 cycles/bit)
engine 0:
  config dir = lsb
  config init_out = 1
  config tmr_b = 520

  state IDLE:
    on tx_valid -> shift=load_tx, out0=0, cnt=load8, tmr=B, goto START
  state START:
    on tmr_zero -> out0=shift_bit, shift=shift_out, cnt=dec, tmr=B, goto DATA
  state DATA:
    on tmr_zero & !cnt_zero -> out0=shift_bit, shift=shift_out, cnt=dec, tmr=B, goto DATA
    on tmr_zero & cnt_zero  -> out0=1, tmr=B, goto STOP
  state STOP:
    on tmr_zero -> out0=1, goto IDLE
