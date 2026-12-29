<!---
This file is used to generate your project datasheet. Please fill in the information below and delete any unused
sections.
-->

## How it works

This ASIC implements a dual-engine, PC-less **Parallel Match-Action Reactive Wire Engine** for general-purpose post-silicon serial protocol emulation on IHP 130nm CMOS5L (`8x4` tiles).

Each of the two engines holds 16 hardware 48-bit match-action rules evaluated in parallel every clock cycle against synchronized pin levels, rising/falling edges, programmable timers, bit counters, FIFO status, and the active shift-register bit. An internal synchronous **Token FIFO** connects Engine 0 and Engine 1 for autonomous wire-to-wire protocol bridging (e.g., UART RX to SPI TX) without waking the host microcontroller.

## How to test

1. Assert `rst_n = 0` for 10 cycles to reset all state and rule registers cleanly (`uio_oe = 0`).
2. Hold `HOST_CFG_EN` (`ui_in[0]`) HIGH and shift the 208-byte compiled `.dsl` rule image into `HOST_MOSI` (`ui_in[2]`) on rising edges of `HOST_SCLK` (`ui_in[1]`).
3. Release `HOST_CFG_EN` LOW to start the engines. Exchange TX/RX bytes using `HOST_DATA_EN` (`ui_in[3]`), `HOST_SCLK`, `HOST_MOSI`, and `HOST_MISO` (`uo_out[6]`).

## External hardware

Optional 4.7 kOhm pull-up resistors on `uio[0]` (`SDA`) and `uio[1]` (`SCL`) via a Pmod breakout when running open-drain protocols such as I2C or 1-Wire.
