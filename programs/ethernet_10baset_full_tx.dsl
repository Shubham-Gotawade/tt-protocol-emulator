# IEEE 802.3 10BASE-T Full Preamble+SFD+CRC-32 TX (10.000 Mbps @ 60 MHz, 2-Engine Chained)
# Emits exact 7-byte Preamble (0x55 x 7) + 1-byte SFD (0xD5) strictly EXCLUDED from CRC-32,
# then zero-gap payload + live hardware IEEE 802.3 CRC-32 FCS + TP_IDL.
# Also proves >16-rule multi-engine composability via shared_flags[0]/[1].
engine 0:
  config dir = lsb
  config init_out = 4
  config flag_sel = 1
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
    on tx_valid -> out2=0, out0=1, out1=0, tmr=A, flag=set, goto P1_H1
  state P1_H1:
    on tmr_zero -> out1=1, tmr=A, goto P1_END
  state P1_END:
    on tmr_zero & !flag_in -> out0=0, out1=0, tmr=A, goto P0_H1
    on tmr_zero & flag_in  -> out0=1, out1=0, wire=crc_reset, tmr=A, flag=clr, goto SFD2_H1
  state P0_H1:
    on tmr_zero -> out1=1, tmr=A, goto P0_END
  state P0_END:
    on tmr_zero -> out0=1, out1=0, tmr=A, goto P1_H1
  state SFD2_H1:
    on tmr_zero -> out1=1, tmr=A, goto SFD2_END
  state SFD2_END:
    on tmr_zero -> shift=load_tx_shift, cnt=load7, out0=shift_bit, out1=0, wire=crc_step, tmr=A, flag=trig_trace, goto DATA_H1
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

# Engine 1: Exact 31-pair (62-bit) Preamble timer (midpoint between bit 60 and bit 62)
engine 1:
  config flag_sel = 0
  config tmr_a = 369

  state WAIT:
    on flag_in -> tmr=A, goto COUNT
  state COUNT:
    on tmr_zero -> flag=set, goto HOLD
  state HOLD:
    on !flag_in -> flag=clr, goto WAIT
