# HDLC / AX.25 Packet TX (1.000 Mbps: 0x7E Flag + 5x1 HW Bit-Stuffing + Live CRC-16-CCITT + 0x7E Flag @ 60 MHz)
# Exercises stuff_mode=hdlc (5x1 stuffing) + CRC-16-CCITT (poly=0x8408, LSB-first, init=0xFFFF, xor_out=1).
engine 0:
  config dir = lsb
  config init_out = 1
  config tmr_a = 59
  config tmr_b = 359
  config codec_ev = stuff_hit
  config crc_poly = 0x00008408
  config crc_width = 16
  config crc_lsb = 1
  config crc_init_ones = 1
  config crc_xor_out = 1
  config stuff_mode = hdlc
  config line_mode = bypass

  state IDLE:
    on tx_valid -> wire=crc_reset, out0=0, tmr=A, flag=trig_trace, goto OPEN_1S
  state OPEN_1S:
    on tmr_zero -> out0=1, tmr=B, goto OPEN_0
  state OPEN_0:
    on tmr_zero -> out0=0, tmr=A, goto DATA
  state DATA:
    on tmr_zero & stuff_hit                         -> stuff=1, tmr=A, goto DATA
    on tmr_zero & !stuff_hit & !cnt_zero            -> out0=shift_bit, wire=crc_step, shift=shift_out, cnt=dec, tmr=A, goto DATA
    on tmr_zero & !stuff_hit & cnt_zero & tx_valid  -> shift=load_tx_shift, out0=shift_bit, wire=crc_step, cnt=load7, tmr=A, goto DATA
    on tmr_zero & !stuff_hit & cnt_zero & !tx_valid -> wire=crc_out, cnt=load7, tmr=A, goto FCS_LO
  state FCS_LO:
    on tmr_zero & stuff_hit              -> stuff=1, tmr=A, goto FCS_LO
    on tmr_zero & !stuff_hit & !cnt_zero -> wire=crc_out, cnt=dec, tmr=A, goto FCS_LO
    on tmr_zero & !stuff_hit & cnt_zero  -> wire=crc_out, cnt=load7, tmr=A, goto FCS_HI
  state FCS_HI:
    on tmr_zero & stuff_hit              -> stuff=1, tmr=A, goto FCS_HI
    on tmr_zero & !stuff_hit & !cnt_zero -> wire=crc_out, cnt=dec, tmr=A, goto FCS_HI
    on tmr_zero & !stuff_hit & cnt_zero  -> out0=0, tmr=A, goto CLOSE_1S
  state CLOSE_1S:
    on tmr_zero -> out0=1, tmr=B, goto CLOSE_0
  state CLOSE_0:
    on tmr_zero -> out0=0, tmr=A, goto DONE
  state DONE:
    on tmr_zero -> out0=1, goto IDLE
