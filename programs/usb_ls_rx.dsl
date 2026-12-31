# Rulewire Signature Demo #2: USB 1.1 Low-Speed RX (1.5000 Mbps NRZI HW DPLL + 6x1 RX Destuffer)
# IN0=DM (idle J=1), IN1=DP (idle J=0). Locks NRZI DPLL onto SOP, detects SYNC=0x80 in 1 cycle
# (byte_eq), hardware-destuffs 6x1 bits (stuff_hit + stuff=1), and pushes packet bytes to HOST_RX.
engine 0:
  config dir = lsb
  config pin = IN0
  config tmr_src = dpll
  config match_val = 0x80
  config match_mask = 0xFF
  config codec_ev = stuff_hit
  config rx_mode = nrzi
  config rx_pin = IN0
  config dpll_period = 40
  config dpll_sample = 20
  config init_nrzi = 1
  config stuff_mode = usb
  config line_mode = bypass

  state IDLE:
    on fall(IN0) -> wire=crc_reset, flag=trig_trace, goto HUNT_SYNC
  state HUNT_SYNC:
    on tmr_zero -> shift=shift_in, goto CHK_SYNC
  state CHK_SYNC:
    on byte_eq  -> wire=crc_reset, cnt=load8, goto RX_DATA
    on !byte_eq -> goto HUNT_SYNC
  state RX_DATA:
    on tmr_zero & stuff_hit  -> stuff=1, goto RX_DATA
    on tmr_zero & !stuff_hit -> shift=shift_in, wire=crc_step, cnt=dec, goto CHK_BYTE
  state CHK_BYTE:
    on !cnt_zero -> goto RX_DATA
    on cnt_zero  -> shift=push_rx, cnt=load8, goto RX_DATA
