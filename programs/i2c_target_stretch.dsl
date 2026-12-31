# Rulewire Signature Demo #4: I2C Target with 1-Cycle 7-Bit Address Match (byte_eq) + SCL Clock Stretching!
# Open-drain BIDIR0=SDA, BIDIR1=SCL. Matches 7-bit address 0x52 (0xA4 & 0xFE) in 1 cycle (byte_eq),
# pulls SDA low (ACK) AND holds SCL low (clock-stretch for tmr_a=300 cyc = 5 us), then releases!
engine 0:
  config dir = msb
  config pin = BIDIR0
  config od_mode = 1
  config match_val = 0xA4
  config match_mask = 0xFE
  config tmr_a = 300

  state IDLE:
    on fall(BIDIR0) -> goto CHK_START
  state CHK_START:
    on lvl(BIDIR1)  -> cnt=load8, flag=trig_trace, goto WAIT_SCL_HI
    on !lvl(BIDIR1) -> goto IDLE
  state WAIT_SCL_HI:
    on rise(BIDIR1) -> goto SAMPLE_BIT
  state SAMPLE_BIT:
    on always -> pin=BIDIR0, shift=shift_in, cnt=dec, goto CHK_ADDR
  state CHK_ADDR:
    on !cnt_zero -> goto WAIT_SCL_HI
    on cnt_zero  -> goto WAIT_ACK_FALL
  state WAIT_ACK_FALL:
    on fall(BIDIR1) & byte_eq  -> oe0=pull, oe1=pull, shift=push_rx, tmr=A, goto STRETCH
    on fall(BIDIR1) & !byte_eq -> goto IDLE
  state STRETCH:
    on tmr_zero -> oe1=release, goto WAIT_ACK_END
  state WAIT_ACK_END:
    on fall(BIDIR1) -> oe0=release, goto IDLE
