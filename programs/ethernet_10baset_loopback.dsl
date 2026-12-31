# Rulewire Signature Demo #1: 10.000 Mbps Full-Duplex 10BASE-T TX -> RX On-Chip Loopback
# ENG0+ENG2 transmit IEEE 802.3 Preamble (55x7) + SFD (D5) + payload + CRC-32 + TP_IDL @ 10.000 Mbps.
# ENG1 locks its 75%-blanked Manchester Hardware DPLL onto TX+, matches SFD=0xD5 in 1 cycle (byte_eq),
# pushes payload+FCS to HOST_RX, and verifies IEEE 802.3 CRC-32 magic residue (0xDEBB20E3) in hardware.
# pin_trace runs in Live Rule Profiler mode (trace_src=profiler).
chip trace_src = profiler

engine 0:
  config dir = lsb
  config init_out = 4
  config flag_sel = 2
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

engine 2:
  config flag_sel = 0
  config tmr_a = 369

  state WAIT:
    on flag_in -> tmr=A, goto COUNT
  state COUNT:
    on tmr_zero -> flag=set, goto HOLD
  state HOLD:
    on !flag_in -> flag=clr, goto WAIT

engine 1:
  config dir = lsb
  config init_out = 0
  config pin = IN1
  config tmr_src = dpll
  config match_val = 0xD5
  config match_mask = 0xFF
  config rx_mode = manchester
  config rx_pin = IN0
  config dpll_period = 6
  config dpll_sample = 4
  config codec_ev = crc_zero
  config crc_poly = 0xEDB88320
  config crc_width = 32
  config crc_lsb = 1
  config crc_init_ones = 1
  config crc_xor_out = 1
  config line_mode = bypass

  state HUNT:
    on tmr_zero -> shift=shift_in, goto CHK_SFD
  state CHK_SFD:
    on byte_eq  -> wire=crc_reset, cnt=load8, out0=0, out1=0, goto RX_DATA
    on !byte_eq -> goto HUNT
  state RX_DATA:
    on rise(IN1) -> goto DONE
    on tmr_zero & !cnt_zero -> shift=shift_in, wire=crc_step, cnt=dec, goto RX_DATA
    on cnt_zero             -> shift=push_rx, cnt=load8, goto RX_DATA
  state DONE:
    on always -> out0=1, goto HUNT
