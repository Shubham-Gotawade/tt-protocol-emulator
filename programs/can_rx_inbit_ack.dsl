# Rulewire Signature Demo #3: CAN 2.0A 1.000 Mbps RX + 5-Same Destuffer + Live CRC-15 + In-Bit HW ACK!
# ENG0 (u_wc0): NRZ HW DPLL (60 cyc/bit) + 5-same RX destuffer receives SOF(0) + 16b Data + 15b CRC +
#               CRC Delimiter(1), streaming destuffed bytes via TOK0 to ENG1 (12/16 rules).
# ENG1 (u_wc1): Hashes TOK0 bytes at 60 MHz into CAN CRC-15 (poly=0x4599), verifies residue==0 in
#               hardware BEFORE the ACK slot, and sets shared_flags[1]=1 so ENG0 pulls open-drain
#               CAN_BUS dominant (ACK=0) RIGHT INSIDE THE CAN ACK SLOT!
engine 0:
  config dir = msb
  config pin = BIDIR0
  config od_mode = 1
  config rx_dst_fifo = tok0
  config tmr_src = dpll
  config flag_sel = 1
  config codec_ev = stuff_hit
  config rx_mode = nrz
  config rx_pin = BIDIR0
  config dpll_period = 60
  config dpll_sample = 35
  config stuff_mode = can
  config line_mode = bypass

  state IDLE:
    on fall(BIDIR0) -> wire=crc_reset, flag=set, goto SOF
  state SOF:
    on tmr_zero -> stuff=1, cnt=load8, flag=clr, goto RX8
  state RX8:
    on tmr_zero & stuff_hit  -> stuff=1, goto RX8
    on tmr_zero & !stuff_hit -> shift=shift_in, wire=crc_step, cnt=dec, goto CHK8
  state CHK8:
    on !cnt_zero            -> goto RX8
    on cnt_zero & !flag_in  -> shift=push_rx, cnt=load8, goto RX8
    on cnt_zero & flag_in   -> shift=push_rx, cnt=load7, goto WAIT_CRC
  state WAIT_CRC:
    on !cnt_zero -> cnt=dec, goto WAIT_CRC
    on cnt_zero  -> goto WAIT_ACK
  state WAIT_ACK:
    on flag_in  -> oe0=pull, flag=trig_trace, goto ACK_HOLD
    on tmr_zero -> goto IDLE
  state ACK_HOLD:
    on tmr_zero -> oe0=release, goto IDLE

engine 1:
  config dir = msb
  config tx_src_fifo = tok0
  config rx_dst_fifo = host
  config flag_sel = 0
  config init_out = 0
  config codec_ev = crc_zero
  config crc_poly = 0x00004599
  config crc_width = 15
  config crc_lsb = 0
  config crc_init_ones = 0
  config crc_xor_out = 0
  config line_mode = bypass

  state IDLE:
    on flag_in -> wire=crc_reset, flag=clr, out0=0, out1=0, goto H_B0
  state H_B0:
    on tx_valid -> shift=load_tx, cnt=load8, goto F_B0
  state F_B0:
    on !cnt_zero -> wire=crc_step, shift=shift_out, cnt=dec, goto F_B0
    on cnt_zero  -> goto H_B1
  state H_B1:
    on tx_valid -> shift=load_tx, cnt=load8, goto F_B1
  state F_B1:
    on !cnt_zero -> wire=crc_step, shift=shift_out, cnt=dec, goto F_B1
    on cnt_zero  -> goto H_C0
  state H_C0:
    on tx_valid -> shift=load_tx, cnt=load8, goto F_C0
  state F_C0:
    on !cnt_zero -> wire=crc_step, shift=shift_out, cnt=dec, goto F_C0
    on cnt_zero  -> flag=set, goto H_C1
  state H_C1:
    on tx_valid -> shift=load_tx, cnt=load7, flag=clr, goto F_C1
  state F_C1:
    on !cnt_zero -> wire=crc_step, shift=shift_out, cnt=dec, goto F_C1
    on cnt_zero  -> goto CHECK
  state CHECK:
    on crc_zero  -> flag=set, out0=1, out1=0, goto IDLE
    on !crc_zero -> flag=clr, out0=0, out1=1, goto IDLE
