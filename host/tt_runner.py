#!/usr/bin/env python3
"""
tt_runner.py — Tiny Tapeout RP2350 Demo-Board Bring-Up Loader & Pin-Trace Viewer
for Micro-P4 v1.0 Quad Protocol Emulator ASIC (60 MHz, 496-byte bitstream).

Works directly on the Tiny Tapeout RP2350 MicroPython SDK (`ttboard.demoboard.DemoBoard`)
and also supports `--dry-run` on desktop Python 3 for offline bitstream & command checks.
"""

UI_CFG_EN  = 1 << 0
UI_SCLK    = 1 << 1
UI_MOSI    = 1 << 2
UI_DATA_EN = 1 << 3

CMD_NOP       = 0x00
CMD_WRITE_TX  = 0x01
CMD_READ_RX   = 0x02
CMD_XFER_BOTH = 0x03
CMD_TRACE_RD  = 0x04
CMD_TS_LO     = 0x05
CMD_TS_HI     = 0x06
CMD_REARM     = 0x07
CMD_SW_TRIG   = 0x08


def load_hex_bitstream(path: str) -> bytes:
    with open(path, "r") as f:
        vals = [int(line.strip(), 16) for line in f if line.strip()]
    if len(vals) != 496:
        raise ValueError(f"Expected 496-byte v1.0 bitstream, got {len(vals)} bytes")
    return bytes(vals)


class MicroP4Host:
    def __init__(self, tt_board=None, clock_hz: int = 60_000_000, proto_ui_idle: int = 0):
        self.tt = tt_board
        self.clock_hz = clock_hz
        self.base = proto_ui_idle & 0xF0
        self._last_ui = self.base
        if self.tt is not None:
            self.tt.clock_project_PWM(self.clock_hz)
            self.reset()

    def _set_ui(self, val: int):
        self._last_ui = val & 0xFF
        if self.tt is not None:
            self.tt.input_byte = self._last_ui

    def _get_uo(self) -> int:
        if self.tt is None:
            return 0
        return int(self.tt.output_byte) & 0xFF

    def reset(self):
        if self.tt is not None:
            self.tt.reset_project(True)
            self._set_ui(self.base)
            self.tt.reset_project(False)

    def load_bitstream(self, blob: bytes):
        if len(blob) != 496:
            raise ValueError(f"Bitstream must be 496 bytes, got {len(blob)}")
        self._set_ui(self.base | UI_CFG_EN)
        for byte_val in blob:
            for bit_i in range(8):
                mosi = UI_MOSI if ((byte_val >> bit_i) & 1) else 0
                self._set_ui(self.base | UI_CFG_EN | mosi)
                self._set_ui(self.base | UI_CFG_EN | mosi | UI_SCLK)
        self._set_ui(self.base | UI_CFG_EN)
        self._set_ui(self.base)

    def spi_xfer(self, cmd: int, tx_byte: int = 0):
        self._set_ui(self.base | UI_DATA_EN)
        tx_word = ((cmd & 0xFF) << 8) | (tx_byte & 0xFF)
        rx_word = 0
        for i in range(15, -1, -1):
            mosi = UI_MOSI if ((tx_word >> i) & 1) else 0
            self._set_ui(self.base | UI_DATA_EN | mosi)
            miso = (self._get_uo() >> 6) & 1
            rx_word = (rx_word << 1) | miso
            self._set_ui(self.base | UI_DATA_EN | mosi | UI_SCLK)
        self._set_ui(self.base | UI_DATA_EN)
        self._set_ui(self.base)
        return (rx_word >> 8) & 0xFF, rx_word & 0xFF

    def decode_status(self, st: int) -> dict:
        return {
            "oe_fault":      bool((st >> 7) & 1),
            "trace_done":    bool((st >> 6) & 1),
            "host_rx_valid": bool((st >> 5) & 1),
            "host_tx_ready": bool((st >> 4) & 1),
            "tok0_valid":    bool((st >> 3) & 1),
            "tok1_valid":    bool((st >> 2) & 1),
            "eng13_active":  bool((st >> 1) & 1),
            "eng02_active":  bool((st >> 0) & 1),
        }

    def status(self) -> dict:
        st, _ = self.spi_xfer(CMD_NOP, 0)
        return self.decode_status(st)

    def send_bytes(self, data: bytes):
        for b in data:
            self.spi_xfer(CMD_WRITE_TX, b)

    def recv_byte(self):
        st, val = self.spi_xfer(CMD_READ_RX, 0)
        return val if ((st >> 5) & 1) else None

    def rearm_trace(self):
        self.spi_xfer(CMD_REARM, 0)

    def read_pin_trace(self):
        _, lo = self.spi_xfer(CMD_TS_LO, 0)
        _, hi = self.spi_xfer(CMD_TS_HI, 0)
        trig_ts = (hi << 8) | lo
        words = []
        for _ in range(64):
            _, wlo = self.spi_xfer(CMD_TRACE_RD, 0)
            _, whi = self.spi_xfer(CMD_TRACE_RD, 0)
            words.append((whi << 8) | wlo)
        return trig_ts, words


def render_trace_ascii(trig_ts: int, words: list) -> str:
    lines = [f"Micro-P4 Pin-Trace Capture (64 samples @ 60 MHz, trig_ts={trig_ts}, trigger @ sample 32)"]
    sig_names = [
        ("ENG0_OUT0", 2), ("ENG0_OUT1", 3), ("ENG0_OUT2", 4),
        ("ENG1_OUT0", 5), ("ENG1_OUT1", 6), ("ENG1_OUT2", 7),
        ("UIO0/SDA ", 8), ("UIO1/SCL ", 9),
    ]
    lines.append("           " + " " * 32 + "v TRIG")
    for name, bit in sig_names:
        wave = "".join("‾" if ((w >> bit) & 1) else "_" for w in words)
        lines.append(f"{name}: {wave}")
    return "\n".join(lines)


if __name__ == "__main__":
    import sys
    if "--dry-run" in sys.argv:
        host = MicroP4Host(tt_board=None)
        host.load_bitstream(bytes(496))
        st = host.status()
        ts, words = host.read_pin_trace()
        print("DRY-RUN OK:", len(words), "samples, status keys:", sorted(st.keys()))
        print(render_trace_ascii(ts, words))
    else:
        print("Import MicroP4Host on RP2350 MicroPython, or run with --dry-run on desktop.")
