# RS-485 Modbus RTU TX (500.000 kbaud 8N1 + Auto Hardware CRC-16/MODBUS + 3.5-Char Silence @ 60 MHz)
# Host pushes raw PDU bytes; wire_codec automatically appends 2 framed 8N1 CRC-16/MODBUS bytes (0xA001, init=0xFFFF).
engine 0:
  config dir = lsb
  config init_out = 1
  config tmr_a = 119
  config tmr_b = 4619
  config crc_poly = 0x0000A001
  config crc_width = 16
  config crc_lsb = 1
  config crc_init_ones = 1
  config crc_xor_out = 0
  config line_mode = bypass

  state IDLE:
    on tx_valid -> wire=crc_reset, out0=0, tmr=A, flag=trig_trace, goto LOAD_DATA
  state LOAD_DATA:
    on tmr_zero -> shift=load_tx_shift, out0=shift_bit, wire=crc_step, cnt=load7, tmr=A, goto DATA
  state DATA:
    on tmr_zero & !cnt_zero -> out0=shift_bit, wire=crc_step, shift=shift_out, cnt=dec, tmr=A, goto DATA
    on tmr_zero & cnt_zero  -> out0=1, tmr=A, goto STOP_DATA
  state STOP_DATA:
    on tmr_zero & tx_valid  -> out0=0, tmr=A, goto LOAD_DATA
    on tmr_zero & !tx_valid -> out0=0, cnt=load8, tmr=A, goto CRC_LO
  state CRC_LO:
    on tmr_zero & !cnt_zero -> wire=crc_out, cnt=dec, tmr=A, goto CRC_LO
    on tmr_zero & cnt_zero  -> out0=1, tmr=A, goto STOP_CRC_LO
  state STOP_CRC_LO:
    on tmr_zero -> out0=0, cnt=load8, tmr=A, goto CRC_HI
  state CRC_HI:
    on tmr_zero & !cnt_zero -> wire=crc_out, cnt=dec, tmr=A, goto CRC_HI
    on tmr_zero & cnt_zero  -> out0=1, tmr=A, goto STOP_CRC_HI
  state STOP_CRC_HI:
    on tmr_zero -> tmr=B, goto SILENT
  state SILENT:
    on tmr_zero -> goto IDLE
