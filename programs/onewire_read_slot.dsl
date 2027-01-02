# Dallas/Maxim 1-Wire Open-Drain Master Read Byte (uio_oe[0] / uio_in[0] @ 60 MHz)
# Pulls DQ low (18 cyc), releases, samples external sensor DQ at spec window (+60 cyc),
# completes recovery slot (+282 cyc), and pushes decoded LSB-first byte to HOST_RX (6/16 rules!).
engine 0:
  config dir = lsb
  config pin = BIDIR0
  config od_mode = 1
  config tmr_a = 17
  config tmr_b = 59
  config tmr_c = 281

  state IDLE:
    on tx_valid -> shift=load_tx, cnt=load7, flag=trig_trace, goto PULL
  state PULL:
    on always -> oe0=pull, tmr=A, goto REL
  state REL:
    on tmr_zero -> oe0=release, tmr=B, goto SAMPLE
  state SAMPLE:
    on tmr_zero -> shift=shift_in, tmr=C, goto REC
  state REC:
    on tmr_zero & !cnt_zero -> cnt=dec, goto PULL
    on tmr_zero & cnt_zero  -> shift=push_rx, goto IDLE
