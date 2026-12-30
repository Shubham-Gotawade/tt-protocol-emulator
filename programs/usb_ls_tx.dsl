# USB 1.1 Low-Speed TX (1.5000 Mbps NRZI + 6-Ones Bit-Stuffing + Live CRC-16 + SE0 EOP @ 60 MHz)
# Exact 40 cycles/bit (tmr_a=39), 80-cycle SE0 EOP (tmr_b=79), uo[0]=D-, uo[1]=D+, uo[2]=SE0
engine 0:
  config dir = lsb
  config init_out = 0
  config tmr_a = 39
  config tmr_b = 79
  config codec_ev = stuff_hit
  config crc_poly = 0x0000A001
  config crc_width = 16
  config crc_lsb = 1
  config crc_init_ones = 1
  config crc_xor_out = 1
  config stuff_mode = usb
  config line_mode = nrzi_diff
  config init_nrzi = 1

  state IDLE:
    on tx_valid -> wire=crc_reset, flag=trig_trace, goto START
  state START:
    on always -> shift=load_tx_shift, wire=crc_step, cnt=load7, tmr=A, goto DATA
  state DATA:
    on tmr_zero & stuff_hit                       -> stuff=1, tmr=A, goto DATA
    on tmr_zero & !stuff_hit & !cnt_zero          -> wire=crc_step, shift=shift_out, cnt=dec, tmr=A, goto DATA
    on tmr_zero & !stuff_hit & cnt_zero & tx_valid -> shift=load_tx_shift, wire=crc_step, cnt=load7, tmr=A, goto DATA
    on tmr_zero & !stuff_hit & cnt_zero & !tx_valid -> wire=crc_out, cnt=load7, tmr=A, goto CRC_LO
  state CRC_LO:
    on tmr_zero & stuff_hit              -> stuff=1, tmr=A, goto CRC_LO
    on tmr_zero & !stuff_hit & !cnt_zero -> wire=crc_out, cnt=dec, tmr=A, goto CRC_LO
    on tmr_zero & !stuff_hit & cnt_zero  -> wire=crc_out, cnt=load7, tmr=A, goto CRC_HI
  state CRC_HI:
    on tmr_zero & stuff_hit              -> stuff=1, tmr=A, goto CRC_HI
    on tmr_zero & !stuff_hit & !cnt_zero -> wire=crc_out, cnt=dec, tmr=A, goto CRC_HI
    on tmr_zero & !stuff_hit & cnt_zero  -> out2=1, tmr=B, goto EOP_SE0
  state EOP_SE0:
    on tmr_zero -> out2=0, wire=crc_reset, tmr=A, goto EOP_J
  state EOP_J:
    on tmr_zero -> goto IDLE
