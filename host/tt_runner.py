#!/usr/bin/env python3
"""
tt_runner.py — Tiny Tapeout RP2350 Demo-Board Bring-Up Loader, Hitless Partial
Reconfig Controller, and Pin-Trace / Live Rule Profiler VCD Exporter for
Rulewire (60.0 MHz, 524-byte partitioned bitstream, IHP 130nm CMOS5L).

Works directly on the Tiny Tapeout RP2350 MicroPython SDK (`ttboard.demoboard.DemoBoard`)
and also supports `--dry-run` on desktop Python 3 for offline bitstream, partial-slice,
and VCD export verification.
"""

UI_CFG_EN  = 1 << 0
UI_SCLK    = 1 << 1
UI_MOSI    = 1 << 2
UI_DATA_EN = 1 << 3

CMD_NOP        = 0x00
CMD_WRITE_TX   = 0x01
CMD_READ_RX    = 0x02
CMD_XFER_BOTH  = 0x03
CMD_TRACE_RD   = 0x04
CMD_TS_LO      = 0x05
CMD_TS_HI      = 0x06
CMD_REARM      = 0x07
CMD_SW_TRIG    = 0x08
CMD_CFG_TARGET = 0x09

BITSTREAM_BYTES = 524

# Byte ranges inside the 524-byte full image for SPI cmd 0x09 partial targets
SLICE_OFFSETS = {
    0: ((0, 524),),                   # Full chip (524 B)
    1: ((0, 126),),                   # ENG0 only (126 B)
    2: ((126, 252),),                 # ENG1 only (126 B)
    3: ((252, 378),),                 # ENG2 only (126 B)
    4: ((378, 504),),                 # ENG3 only (126 B)
    5: ((0, 126), (504, 512)),        # ENG0 + Wire Codec 0 (134 B)
    6: ((126, 252), (512, 520)),      # ENG1 + Wire Codec 1 (134 B)
}

TARGET_NAMES = {
    "full": 0, "eng0": 1, "eng1": 2, "eng2": 3, "eng3": 4,
    "eng0_wc0": 5, "eng1_wc1": 6,
}


def load_hex_bitstream(path: str, expected_bytes: int = BITSTREAM_BYTES) -> bytes:
    with open(path, "r") as f:
        vals = [int(line.strip(), 16) for line in f if line.strip()]
    if expected_bytes is not None and len(vals) != expected_bytes:
        raise ValueError(f"Expected {expected_bytes}-byte bitstream, got {len(vals)} bytes")
    return bytes(vals)


def extract_slice(full_blob: bytes, target) -> tuple:
    """Extract a 126 B / 134 B partial reconfiguration slice from a 524 B full image."""
    if isinstance(target, str):
        if target not in TARGET_NAMES:
            raise ValueError(f"Unknown target '{target}', choose from {sorted(TARGET_NAMES)}")
        target = TARGET_NAMES[target]
    if target not in SLICE_OFFSETS:
        raise ValueError(f"Target must be 0..6, got {target}")
    if len(full_blob) != BITSTREAM_BYTES:
        raise ValueError(f"Full bitstream must be {BITSTREAM_BYTES} bytes, got {len(full_blob)}")
    data = b"".join(full_blob[lo:hi] for lo, hi in SLICE_OFFSETS[target])
    return target, data


class RulewireHost:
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

    def _shift_cfg_bytes(self, blob: bytes):
        """Shift configuration bytes LSB-first while preserving live ui_in[7:4] protocol pins."""
        self._set_ui(self.base | UI_CFG_EN)
        for byte_val in blob:
            for bit_i in range(8):
                mosi = UI_MOSI if ((byte_val >> bit_i) & 1) else 0
                self._set_ui(self.base | UI_CFG_EN | mosi)
                self._set_ui(self.base | UI_CFG_EN | mosi | UI_SCLK)
        self._set_ui(self.base | UI_CFG_EN)
        self._set_ui(self.base)

    def set_reconfig_target(self, target) -> int:
        """Issue SPI cmd 0x09 <target> (0..6) and return the previous target index."""
        if isinstance(target, str):
            target = TARGET_NAMES[target]
        if target not in SLICE_OFFSETS:
            raise ValueError(f"Target must be 0..6, got {target}")
        _, prev = self.spi_xfer(CMD_CFG_TARGET, target)
        return prev & 0x07

    def load_bitstream(self, blob: bytes):
        """Full 524-byte chip load (selects target 0, resets all engines/FIFOs/trace)."""
        if len(blob) != BITSTREAM_BYTES:
            raise ValueError(f"Bitstream must be {BITSTREAM_BYTES} bytes, got {len(blob)}")
        self.set_reconfig_target(0)
        self._shift_cfg_bytes(blob)

    def load_partial_slice(self, target, slice_bytes: bytes) -> int:
        """
        Hitless per-engine partial reconfiguration (126 B for ENG0..3, 134 B for ENG0+WC0 / ENG1+WC1).
        Non-targeted engines, FIFOs, wire_codecs, shared_flags, and pin_trace stay running live at 60 MHz.
        """
        if isinstance(target, str):
            target = TARGET_NAMES[target]
        if target not in SLICE_OFFSETS or target == 0:
            raise ValueError(f"Partial target must be 1..6, got {target}")
        exp_len = sum(hi - lo for lo, hi in SLICE_OFFSETS[target])
        if len(slice_bytes) != exp_len:
            raise ValueError(f"Target {target} requires {exp_len} bytes, got {len(slice_bytes)}")
        prev = self.set_reconfig_target(target)
        self._shift_cfg_bytes(slice_bytes)
        return prev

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

    def sw_trigger_trace(self):
        self.spi_xfer(CMD_SW_TRIG, 0)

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


# Backwards-compatible alias
MicroP4Host = RulewireHost


def decode_rule_profiler(words: list) -> list:
    """Decode trace_src=2 (Live Rule Profiler) words into (e0_state, e0_rule, e1_state, e1_rule)."""
    out = []
    for w in words:
        out.append({
            "e0_rule":  (w >> 0) & 0xF,
            "e0_state": (w >> 4) & 0xF,
            "e1_rule":  (w >> 8) & 0xF,
            "e1_state": (w >> 12) & 0xF,
        })
    return out


def render_trace_ascii(trig_ts: int, words: list, trace_src: int = 0) -> str:
    if trace_src == 2:
        rows = decode_rule_profiler(words)
        lines = [f"Rulewire Live Rule Profiler (64 cycles @ 60 MHz, trig_ts={trig_ts}, trigger @ sample 32)"]
        for idx in range(0, len(rows), 4):
            chunk = "  |  ".join(
                f"s{i:02d}: E0(S{rows[i]['e0_state']:X},R{rows[i]['e0_rule']:X}) E1(S{rows[i]['e1_state']:X},R{rows[i]['e1_rule']:X})"
                for i in range(idx, min(idx + 4, len(rows)))
            )
            lines.append("  " + chunk)
        return "\n".join(lines)

    lines = [f"Rulewire Pin-Trace Capture (64 cycles @ 60 MHz, trig_ts={trig_ts}, trigger @ sample 32)"]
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


def export_trace_vcd(words: list, out_path: str, clock_hz: int = 60_000_000, trace_src: int = 0) -> str:
    """
    Export a 64-sample silicon pin_trace readout to IEEE 1364 VCD format so real
    hardware captures open directly in PulseView or decode via `sigrok-cli`.
    """
    period_ps = int(round(1e12 / clock_hz))
    if trace_src == 0:
        bit_sigs = [
            ("eng0_in0", 0), ("eng0_in1", 1),
            ("eng0_out0", 2), ("eng0_out1", 3), ("eng0_out2", 4),
            ("eng1_out0", 5), ("eng1_out1", 6), ("eng1_out2", 7),
            ("uio0", 8), ("uio1", 9), ("uio2", 10), ("uio3", 11),
            ("uio4", 12), ("uio5", 13), ("uio6", 14), ("uio7", 15),
        ]
    elif trace_src == 1:
        bit_sigs = [
            ("eng1_in0", 0), ("eng1_in1", 1),
            ("eng0_out0", 2), ("eng0_out1", 3), ("eng0_out2", 4),
            ("eng1_out0", 5), ("eng1_out1", 6), ("eng1_out2", 7),
            ("oe0", 8), ("oe1", 9), ("oe2", 10), ("oe3", 11),
            ("oe4", 12), ("oe5", 13), ("oe6", 14), ("oe7", 15),
        ]
    else:
        bit_sigs = [(f"b{i}", i) for i in range(16)]

    syms = [chr(33 + i) for i in range(len(bit_sigs))]
    lines = [
        "$date 2027-01-01 $end",
        "$version Rulewire tt_runner.py silicon pin_trace exporter $end",
        "$timescale 1ps $end",
        "$scope module rulewire_silicon $end",
    ]
    for (name, _), sym in zip(bit_sigs, syms):
        lines.append(f"$var wire 1 {sym} {name} $end")
    lines += ["$upscope $end", "$enddefinitions $end"]

    prev = None
    for idx, w in enumerate(words):
        t = idx * period_ps
        lines.append(f"#{t}")
        if prev is None:
            lines.append("$dumpvars")
            for (_, bit), sym in zip(bit_sigs, syms):
                lines.append(f"{(w >> bit) & 1}{sym}")
            lines.append("$end")
        else:
            for (_, bit), sym in zip(bit_sigs, syms):
                v = (w >> bit) & 1
                if v != ((prev >> bit) & 1):
                    lines.append(f"{v}{sym}")
        prev = w
    lines.append(f"#{len(words) * period_ps}")

    vcd_text = "\n".join(lines) + "\n"
    with open(out_path, "w") as f:
        f.write(vcd_text)
    return out_path


if __name__ == "__main__":
    import sys
    if "--dry-run" in sys.argv:
        host = RulewireHost(tt_board=None)
        dummy_full = bytes(i & 0xFF for i in range(BITSTREAM_BYTES))
        host.load_bitstream(dummy_full)
        tgt, sl = extract_slice(dummy_full, "eng0")
        host.load_partial_slice(tgt, sl)
        tgt_wc, sl_wc = extract_slice(dummy_full, "eng0_wc0")
        host.load_partial_slice(tgt_wc, sl_wc)
        st = host.status()
        ts, words = host.read_pin_trace()
        print(
            f"DRY-RUN OK: full={len(dummy_full)}B, eng0_slice={len(sl)}B, "
            f"eng0_wc0_slice={len(sl_wc)}B, trace={len(words)} samples, "
            f"status keys={sorted(st.keys())}"
        )
        print(render_trace_ascii(ts, words))
    else:
        print("Import RulewireHost on RP2350 MicroPython, or run with --dry-run on desktop.")
