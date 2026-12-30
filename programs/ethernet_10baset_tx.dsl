# IEEE 802.3 10BASE-T Ethernet TX (10.000 Mbps Differential Manchester + Live CRC-32 FCS @ 60 MHz)
# Exact 50.00 ns half-bits (3 cycles @ 60 MHz -> tmr_a = 2), uo[0]=TX+, uo[1]=TX-, uo[2]=TP_IDL
engine 0:
  config dir = lsb
  config init_out = 4
  config tmr_a = 2
  config tmr_b = 18
  config codec_ev = crc_done
  config crc_poly = 0xEDB88320
  config crc_width = 32
  config crc_lsb = 1
  config crc_init_ones = 1
  config crc_xor_out = 1
  config line_mode = manchester

  state IDLE:
    on tx_valid -> wire=crc_reset, flag=trig_trace, goto START
  state START:
    on always -> shift=load_tx_shift, cnt=load7, out2=0, out0=shift_bit, out1=0, wire=crc_step, tmr=A, goto DATA_H1
  state DATA_H1:
    on tmr_zero -> out1=1, tmr=A, goto DATA_NEXT
  state DATA_NEXT:
    on tmr_zero & !cnt_zero            -> out0=shift_bit, out1=0, wire=crc_step, shift=shift_out, cnt=dec, tmr=A, goto DATA_H1
    on tmr_zero & cnt_zero & tx_valid  -> shift=load_tx_shift, cnt=load7, out0=shift_bit, out1=0, wire=crc_step, tmr=A, goto DATA_H1
    on tmr_zero & cnt_zero & !tx_valid -> wire=crc_out, out1=0, tmr=A, goto FCS_H1
  state FCS_H1:
    on tmr_zero -> out1=1, tmr=A, goto FCS_NEXT
  state FCS_NEXT:
    on tmr_zero & !crc_done -> wire=crc_out, out1=0, tmr=A, goto FCS_H1
    on tmr_zero & crc_done  -> out2=1, out1=0, out0=0, tmr=B, goto TP_IDL
  state TP_IDL:
    on tmr_zero -> goto IDLE
