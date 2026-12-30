# Dallas/Maxim 1-Wire Master Byte Write (Open-Drain uio_oe[0]) @ 60 MHz
# Write-1 slot: 6 us low (360 cyc) + 54 us release; Write-0 slot: 60 us low (3600 cyc) + 6 us recovery
# Scaled 10x faster for simulation verification while preserving exact 1:10 pulse ratio:
# tmr_a = 35 (36 cyc = short low), tmr_b = 323 (324 cyc = remaining slot), tmr_c = 359 (360 cyc = long low)
engine 0:
  config dir = lsb
  config pin = BIDIR0
  config od_mode = 1
  config tmr_a = 35
  config tmr_b = 323
  config tmr_c = 359

  state IDLE:
    on tx_valid -> shift=load_tx, cnt=load8, goto SLOT_START
  state SLOT_START:
    on shift_bit  -> oe0=pull, tmr=A, goto W1_LOW
    on !shift_bit -> oe0=pull, tmr=C, goto W0_LOW
  state W1_LOW:
    on tmr_zero -> oe0=release, shift=shift_out, cnt=dec, tmr=B, goto SLOT_REC
  state W0_LOW:
    on tmr_zero -> oe0=release, shift=shift_out, cnt=dec, tmr=A, goto SLOT_REC
  state SLOT_REC:
    on tmr_zero & !cnt_zero -> goto SLOT_START
    on tmr_zero & cnt_zero  -> goto IDLE
