# CAN 2.0A 1.000 Mbps TX (5-Identical Hardware Bit-Stuffing + Live CRC-15 + Delimiter/EOF @ 60 MHz)
# Exact 60 cycles/bit (tmr_a=59), uo[0]=CAN_TX (idle recessive=1), CRC-15 poly=0x4599 (MSB-first)
# CRC_DEC runs for 1 cycle while tmr decrements 59->58 (total = 60 cyc exact, 0 jitter) to set cnt=6 -> 1+7+1+6 = 15 CRC bits.
engine 0:
  config dir = msb
  config init_out = 1
  config tmr_a = 59
  config tmr_c = 599
  config codec_ev = stuff_hit
  config crc_poly = 0x00004599
  config crc_width = 15
  config crc_lsb = 0
  config crc_init_ones = 0
  config crc_xor_out = 0
  config stuff_mode = can
  config line_mode = bypass

  state IDLE:
    on tx_valid -> wire=crc_reset, flag=trig_trace, goto START
  state START:
    on always -> shift=load_tx_shift, out0=shift_bit, wire=crc_step, cnt=load7, tmr=A, goto DATA
  state DATA:
    on tmr_zero & stuff_hit                        -> stuff=1, tmr=A, goto DATA
    on tmr_zero & !stuff_hit & !cnt_zero           -> out0=shift_bit, wire=crc_step, shift=shift_out, cnt=dec, tmr=A, goto DATA
    on tmr_zero & !stuff_hit & cnt_zero & tx_valid -> shift=load_tx_shift, out0=shift_bit, wire=crc_step, cnt=load7, tmr=A, goto DATA
    on tmr_zero & !stuff_hit & cnt_zero & !tx_valid -> wire=crc_out, cnt=load7, tmr=A, goto CRC_HI
  state CRC_HI:
    on tmr_zero & stuff_hit              -> stuff=1, tmr=A, goto CRC_HI
    on tmr_zero & !stuff_hit & !cnt_zero -> wire=crc_out, cnt=dec, tmr=A, goto CRC_HI
    on tmr_zero & !stuff_hit & cnt_zero  -> wire=crc_out, cnt=load7, tmr=A, goto CRC_DEC
  state CRC_DEC:
    on always -> cnt=dec, goto CRC_LO
  state CRC_LO:
    on tmr_zero & stuff_hit              -> stuff=1, tmr=A, goto CRC_LO
    on tmr_zero & !stuff_hit & !cnt_zero -> wire=crc_out, cnt=dec, tmr=A, goto CRC_LO
    on tmr_zero & !stuff_hit & cnt_zero  -> out0=1, tmr=C, goto EOF_IFS
  state EOF_IFS:
    on tmr_zero -> goto IDLE
