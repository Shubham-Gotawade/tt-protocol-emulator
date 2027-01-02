# Reactive PS/2 Host Receiver + Hardware Odd-Parity Checker (CLK=ui[4], DATA=ui[5] @ 60 MHz)
# Engine 0 captures Start + 8 Data bits + Odd Parity bit + Stop on external falling PS2_CLK edges,
# streaming (data, parity_bit) through TOK0 to Engine 1. Engine 1 repurposes wire_codec u_wc1
# (crc_poly=0x01) to check odd parity in hardware: uo[3]=PAR_OK, uo[4]=PAR_ERR, and pushes byte to HOST_RX.
engine 0:
  config dir = lsb
  config pin = IN0
  config rx_dst_fifo = tok0

  state IDLE:
    on fall(IN0) -> goto CHK_START
  state CHK_START:
    on !lvl(IN1) -> cnt=load8, flag=trig_trace, goto WAIT_BIT
    on lvl(IN1)  -> goto IDLE
  state WAIT_BIT:
    on fall(IN0) -> goto SMP_BIT
  state SMP_BIT:
    on always -> pin=IN1, shift=shift_in, cnt=dec, goto CHK_CNT
  state CHK_CNT:
    on !cnt_zero -> goto WAIT_BIT
    on cnt_zero  -> shift=push_rx, goto WAIT_PAR
  state WAIT_PAR:
    on fall(IN0) -> goto SMP_PAR
  state SMP_PAR:
    on always -> pin=IN1, shift=push_pin, goto WAIT_STOP
  state WAIT_STOP:
    on fall(IN0) -> goto IDLE

engine 1:
  config dir = lsb
  config tx_src_fifo = tok0
  config rx_dst_fifo = host
  config init_out = 0
  config codec_ev = crc_zero
  config crc_poly = 0x00000001
  config crc_width = 5
  config crc_lsb = 1
  config crc_init_ones = 0
  config crc_xor_out = 0
  config line_mode = bypass

  state IDLE:
    on tx_valid -> wire=crc_reset, shift=load_tx, out0=0, out1=0, goto PUSH_BYTE
  state PUSH_BYTE:
    on always -> shift=push_rx, cnt=load8, goto FEED_DATA
  state FEED_DATA:
    on !cnt_zero -> wire=crc_step, shift=shift_out, cnt=dec, goto FEED_DATA
    on cnt_zero  -> goto WAIT_PAR
  state WAIT_PAR:
    on tx_valid -> shift=load_tx_shift, wire=crc_step, goto CHECK_PAR
  state CHECK_PAR:
    on !crc_zero -> out0=1, out1=0, goto IDLE
    on crc_zero  -> out0=0, out1=1, goto IDLE
