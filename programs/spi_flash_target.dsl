# Rulewire Signature Demo #5: SPI Flash Target (0x9F JEDEC ID Opcode Match via 1-Cycle byte_eq)
# CS_n=BIDIR0, SCLK=IN0, MOSI=IN1, MISO=uo[0]. Shifts in 8-bit opcode; matches 0x9F in 1 cycle
# (byte_eq) and streams JEDEC ID bytes from HOST_TX on MISO. Non-0x9F opcodes remain silent.
engine 0:
  config dir = msb
  config init_out = 0
  config pin = IN0
  config match_val = 0x9F
  config match_mask = 0xFF

  state IDLE:
    on fall(BIDIR0) -> cnt=load8, out0=0, flag=trig_trace, goto OP_RISE
  state OP_RISE:
    on lvl(BIDIR0) -> out0=0, goto IDLE
    on rise(IN0)   -> goto OP_SMP
  state OP_SMP:
    on always -> pin=IN1, shift=shift_in, cnt=dec, goto OP_CHK
  state OP_CHK:
    on !cnt_zero -> goto OP_RISE
    on cnt_zero  -> goto OP_MATCH
  state OP_MATCH:
    on byte_eq & tx_valid  -> shift=load_tx, cnt=load8, goto TX_FALL
    on !byte_eq            -> goto WAIT_CS
  state TX_FALL:
    on lvl(BIDIR0)            -> out0=0, goto IDLE
    on fall(IN0) & !cnt_zero  -> out0=shift_bit, shift=shift_out, cnt=dec, goto TX_FALL
    on fall(IN0) & cnt_zero & tx_valid  -> shift=load_tx_shift, out0=shift_bit, cnt=load7, goto TX_FALL
    on fall(IN0) & cnt_zero & !tx_valid -> out0=0, goto WAIT_CS
  state WAIT_CS:
    on lvl(BIDIR0) -> out0=0, goto IDLE
