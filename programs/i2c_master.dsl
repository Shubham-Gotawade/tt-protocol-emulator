# I2C Master 1-Byte Write + ACK/NACK Sample (Open-Drain uio_oe[0]=SDA, uio_oe[1]=SCL)
engine 0:
  config dir = msb
  config pin = BIDIR0
  config od_mode = 1
  config tmr_a = 150
  config tmr_b = 300

  state IDLE:
    on tx_valid -> shift=load_tx, cnt=load8, oe0=pull, tmr=A, goto START_HOLD
  state START_HOLD:
    on tmr_zero -> oe1=pull, tmr=A, goto BIT_SETUP
  state BIT_SETUP:
    on tmr_zero -> oe0=od_shift, tmr=A, goto BIT_HIGH
  state BIT_HIGH:
    on tmr_zero -> oe1=release, tmr=B, goto BIT_LOW
  state BIT_LOW:
    on tmr_zero -> oe1=pull, shift=shift_out, cnt=dec, tmr=A, goto BIT_CHK
  state BIT_CHK:
    on !cnt_zero -> goto BIT_SETUP
    on cnt_zero  -> oe0=release, tmr=A, goto ACK_HIGH
  state ACK_HIGH:
    on tmr_zero -> oe1=release, tmr=A, goto ACK_SAMPLE
  state ACK_SAMPLE:
    on tmr_zero -> shift=push_pin, tmr=A, goto ACK_LOW
  state ACK_LOW:
    on tmr_zero -> oe1=pull, oe0=pull, tmr=A, goto STOP_SCL
  state STOP_SCL:
    on tmr_zero -> oe1=release, tmr=A, goto STOP_SDA
  state STOP_SDA:
    on tmr_zero -> oe0=release, tmr=A, goto IDLE
