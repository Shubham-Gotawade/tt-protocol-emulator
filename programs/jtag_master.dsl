# IEEE 1149.1 JTAG TAP Controller Master (uo[0]=TDI, uo[1]=TCK, uo[2]=TMS, ui[4]=TDO) @ 60 MHz
# Leading TMS=0 TCK pulse cleanly exits power-on TEST-LOGIC-RESET -> RUN-TEST/IDLE (no-op if already in RTI),
# then traverses Select-DR -> Capture-DR -> Shift-DR (8b full-duplex LSB) -> Exit1-DR -> Update-DR -> RTI (16/16 rules).
engine 0:
  config dir = lsb
  config init_out = 0
  config pin = IN0
  config tmr_a = 14

  state IDLE:
    on tx_valid -> shift=load_tx, out1=1, out2=0, tmr=A, flag=trig_trace, goto SEL_LO
  state SEL_LO:
    on tmr_zero -> out1=0, out2=1, tmr=A, goto SEL_HI
  state SEL_HI:
    on tmr_zero -> out1=1, tmr=A, goto CAP_LO
  state CAP_LO:
    on tmr_zero -> out1=0, out2=0, tmr=A, goto CAP_HI
  state CAP_HI:
    on tmr_zero -> out1=1, tmr=A, goto SHF_EN_LO
  state SHF_EN_LO:
    on tmr_zero -> out1=0, out2=0, tmr=A, goto SHF_EN_HI
  state SHF_EN_HI:
    on tmr_zero -> out1=1, cnt=load7, tmr=A, goto BIT_LO
  state BIT_LO:
    on tmr_zero & !cnt_zero -> out1=0, out0=shift_bit, out2=0, tmr=A, goto BIT_HI
    on tmr_zero & cnt_zero  -> out1=0, out0=shift_bit, out2=1, tmr=A, goto BIT_HI
  state BIT_HI:
    on tmr_zero & !cnt_zero -> out1=1, shift=shift_io, cnt=dec, tmr=A, goto BIT_LO
    on tmr_zero & cnt_zero  -> out1=1, shift=shift_io, tmr=A, goto UPD_LO
  state UPD_LO:
    on tmr_zero -> out1=0, out2=1, shift=push_rx, tmr=A, goto UPD_HI
  state UPD_HI:
    on tmr_zero -> out1=1, tmr=A, goto RTI_LO
  state RTI_LO:
    on tmr_zero -> out1=0, out2=0, tmr=A, goto RTI_HI
  state RTI_HI:
    on tmr_zero -> out1=1, tmr=A, goto DONE
  state DONE:
    on tmr_zero -> out1=0, goto IDLE
