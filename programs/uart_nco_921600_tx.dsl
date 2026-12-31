# Rulewire Signature Demo #6: Fractional NCO Exact-Baud 921,600 Baud UART TX + 16-Byte FIFO Burst
# Uses 16-bit fractional NCO (nco_inc=1007 => 921,936 baud, +0.036% error @ 60.0 MHz) via tmr_src=nco
# and streams a full 16-byte autonomous burst from the expanded 16-byte HOST_TX FIFO!
engine 0:
  config dir = lsb
  config init_out = 1
  config tmr_src = nco
  config nco_inc = 1007

  state IDLE:
    on tx_valid & tmr_zero -> shift=load_tx, out0=0, cnt=load8, flag=trig_trace, goto DATA
  state DATA:
    on tmr_zero & !cnt_zero -> out0=shift_bit, shift=shift_out, cnt=dec, goto DATA
    on tmr_zero & cnt_zero  -> out0=1, goto IDLE
