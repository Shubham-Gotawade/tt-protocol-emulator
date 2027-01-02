# Reactive NEC IR Pulse-Distance Receiver (TSOP38238 active-low on ui[4]=IN0 @ 60 MHz)
# Rejects short noise glitches; verifies long AGC mark, then samples active-low line at 1.5T
# after each mark's rising edge (0=short 1T space -> next mark LOW; 1=long 3T space -> HIGH).
engine 0:
  config dir = lsb
  config pin = IN0
  config tmr_a = 89
  config tmr_b = 299
  config tmr_c = 299

  state IDLE:
    on pin_fall -> tmr=C, flag=trig_trace, goto AGC_CHK
  state AGC_CHK:
    on pin_rise            -> goto IDLE
    on tmr_zero & !pin_lvl -> goto WAIT_AGC_SPC
  state WAIT_AGC_SPC:
    on pin_rise -> goto WAIT_BIT0
  state WAIT_BIT0:
    on pin_fall -> cnt=load8, goto WAIT_MARK_END
  state WAIT_MARK_END:
    on pin_rise -> tmr=A, goto SAMPLE_BIT
  state SAMPLE_BIT:
    on tmr_zero & !pin_lvl -> shift=shift_in, cnt=dec, goto BIT_DONE_IN_MARK
    on tmr_zero & pin_lvl  -> shift=shift_in, cnt=dec, tmr=B, goto BIT_DONE_IN_SPC
  state BIT_DONE_IN_MARK:
    on !cnt_zero -> goto WAIT_MARK_END
    on cnt_zero  -> shift=push_rx, cnt=load8, goto WAIT_MARK_END
  state BIT_DONE_IN_SPC:
    on !cnt_zero -> goto WAIT_NEXT_MARK
    on cnt_zero  -> shift=push_rx, cnt=load8, goto WAIT_NEXT_MARK
  state WAIT_NEXT_MARK:
    on pin_fall -> goto WAIT_MARK_END
    on tmr_zero -> goto IDLE
