# Dual-Engine Autonomous RX + Live Hardware CRC-16 Validator (u_wc1 + crc_zero + pp_bidir @ 60 MHz)
# Exercises 2nd wire_codec (u_wc1), codec_ev=crc_zero, and ENG2 push-pull bidir (pp_bidir=1 on uio[4]).
# Valid CRC-16 frame => uo[3]=1 (CRC_OK), uio[4]=1; Corrupt frame => uo[4]=1 (CRC_ERR), uio[4]=0.
engine 0:
  config dir = lsb
  config pin = IN0
  config rx_dst_fifo = tok0
  config tmr_a = 259
  config tmr_b = 520

  state IDLE:
    on pin_fall -> tmr=A, flag=trig_trace, goto START
  state START:
    on tmr_zero & !pin_lvl -> tmr=B, cnt=load8, goto DATA
    on tmr_zero & pin_lvl  -> goto IDLE
  state DATA:
    on tmr_zero & !cnt_zero -> shift=shift_in, cnt=dec, tmr=B, goto DATA
    on cnt_zero             -> shift=push_rx, goto STOP
  state STOP:
    on tmr_zero -> goto IDLE

engine 1:
  config dir = lsb
  config tx_src_fifo = tok0
  config init_out = 0
  config tmr_a = 2
  config tmr_b = 6500
  config codec_ev = crc_zero
  config crc_poly = 0x0000A001
  config crc_width = 16
  config crc_lsb = 1
  config crc_init_ones = 0
  config crc_xor_out = 0
  config line_mode = bypass

  state IDLE:
    on tx_valid -> wire=crc_reset, out0=0, out1=0, flag=clr, goto LOAD
  state LOAD:
    on tx_valid            -> shift=load_tx_shift, wire=crc_step, cnt=load7, tmr=A, goto FEED
    on !tx_valid & tmr_zero -> goto CHECK
  state FEED:
    on !cnt_zero -> wire=crc_step, shift=shift_out, cnt=dec, goto FEED
    on cnt_zero  -> tmr=B, goto LOAD
  state CHECK:
    on crc_zero  -> out0=1, out1=0, flag=set, goto IDLE
    on !crc_zero -> out0=0, out1=1, flag=clr, goto IDLE

engine 2:
  config od_mode = 0
  config pp_bidir = 1
  config flag_sel = 1
  config init_out = 0

  state LOW:
    on flag_in  -> out0=1, oe0=pull, goto HIGH
    on !flag_in -> out0=0, oe0=pull, goto LOW
  state HIGH:
    on !flag_in -> out0=0, oe0=pull, goto LOW
