# Rulewire Signature Demo #7: Autonomous In-Line Wire Firewall / "Breakpoint on a Wire"
# ENG0 inspects live UART RX frames in 1 cycle (byte_eq matching forbidden opcode 0xDE):
#   - Clean bytes -> autonomously forwarded through TOK0 to ENG1 (UART TX) with zero host CPU!
#   - Forbidden 0xDE -> DROPPED in hardware, raises shared_flags[0] (hardware auto_trig_flag0
#     breakpoint freezes pin_trace in Live Rule Profiler mode!) and asserts uo[0]=ALERT!
chip trace_src = profiler
chip auto_trig_flag0 = 1

engine 0:
  config dir = lsb
  config pin = IN0
  config rx_dst_fifo = tok0
  config init_out = 0
  config match_val = 0xDE
  config match_mask = 0xFF
  config tmr_a = 259
  config tmr_b = 520

  state IDLE:
    on pin_fall -> tmr=A, goto START
  state START:
    on tmr_zero & !pin_lvl -> tmr=B, cnt=load8, goto DATA
    on tmr_zero & pin_lvl  -> goto IDLE
  state DATA:
    on tmr_zero & !cnt_zero -> shift=shift_in, cnt=dec, tmr=B, goto DATA
    on cnt_zero             -> goto INSPECT
  state INSPECT:
    on byte_eq  -> out0=1, flag=set, goto STOP
    on !byte_eq -> shift=push_rx, goto STOP
  state STOP:
    on tmr_zero -> flag=clr, goto IDLE

engine 1:
  config dir = lsb
  config tx_src_fifo = tok0
  config init_out = 1
  config tmr_a = 520

  state IDLE:
    on tx_valid -> shift=load_tx, out0=0, cnt=load8, tmr=A, goto DATA
  state DATA:
    on tmr_zero & !cnt_zero -> out0=shift_bit, shift=shift_out, cnt=dec, tmr=A, goto DATA
    on tmr_zero & cnt_zero  -> out0=1, tmr=A, goto STOP
  state STOP:
    on tmr_zero -> goto IDLE
