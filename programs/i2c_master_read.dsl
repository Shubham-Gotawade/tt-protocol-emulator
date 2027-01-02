# I2C Master Read Transaction (START + 8b Addr + ACK + 8b Data RX + NACK + STOP @ 60 MHz)
# Open-drain interlocked (od_mode=1 => uio_out[1:0] hard-tied 0); fits in 16/16 rules on Engine 0!
engine 0:
  config dir = msb
  config pin = BIDIR0
  config od_mode = 1
  config tmr_a = 150
  config tmr_b = 300

  state IDLE:
    on tx_valid -> shift=load_tx, cnt=load7, oe0=pull, tmr=A, flag=trig_trace, goto S_HOLD
  state S_HOLD:
    on tmr_zero -> oe1=pull, tmr=A, goto TX_SET
  state TX_SET:
    on tmr_zero -> oe0=od_shift, tmr=A, goto TX_HI
  state TX_HI:
    on tmr_zero -> oe1=release, tmr=B, goto TX_LO
  state TX_LO:
    on tmr_zero & !cnt_zero -> oe1=pull, shift=shift_out, cnt=dec, tmr=A, goto TX_SET
    on tmr_zero & cnt_zero  -> oe1=pull, oe0=release, tmr=A, goto ACK_HI
  state ACK_HI:
    on tmr_zero -> oe1=release, tmr=B, goto ACK_LO
  state ACK_LO:
    on tmr_zero -> oe1=pull, cnt=load7, tmr=A, goto RX_HI
  state RX_HI:
    on tmr_zero -> oe1=release, tmr=A, goto RX_SMP
  state RX_SMP:
    on tmr_zero -> shift=shift_in, tmr=A, goto RX_LO
  state RX_LO:
    on tmr_zero & !cnt_zero -> oe1=pull, cnt=dec, tmr=A, goto RX_HI
    on tmr_zero & cnt_zero  -> oe1=pull, shift=push_rx, tmr=A, goto NACK_HI
  state NACK_HI:
    on tmr_zero -> oe1=release, tmr=B, goto NACK_LO
  state NACK_LO:
    on tmr_zero -> oe1=pull, oe0=pull, tmr=A, goto STP_SCL
  state STP_SCL:
    on tmr_zero -> oe1=release, tmr=A, goto STP_SDA
  state STP_SDA:
    on tmr_zero -> oe0=release, goto IDLE
