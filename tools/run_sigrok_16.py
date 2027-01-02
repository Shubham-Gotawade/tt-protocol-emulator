#!/usr/bin/env python3
"""
Independent Third-Party Protocol Verification using sigrok-cli (libsigrokdecode)
on 16 REAL 60.0 MHz Rulewire Verilog RTL VCD waveforms (zero shared testbench code).
Writes machine-readable sigrok_manifest.json for the Rulewire website & IEEE paper.
"""

import json
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
VCD_DIR = (REPO / "build/vcd_rtl") if (REPO / "build/vcd_rtl").is_dir() else (REPO / "artifacts/private_kit/vcd_rtl")

CHECKS = [
    ("UART TX 115.2k",          "rtl_uart_tx.vcd",            "uart:rx=tx:baudrate=115200",                                    ["48", "49"]),
    ("UART NCO 921.6k (16B)",   "rtl_uart_nco_921600.vcd",    "uart:rx=tx:baudrate=921600",                                    ["52", "55", "4C", "45", "57", "49", "21"]),
    ("SPI Master Mode 0",       "rtl_spi_mode0.vcd",          "spi:clk=sclk:mosi=mosi:cs=cs",                                  ["A5"]),
    ("SPI Flash Target (0x9F)", "rtl_spi_flash_target.vcd",   "spi:cs=cs:clk=clk:mosi=mosi:miso=miso,spiflash",                ["9F", "EF", "40", "18"]),
    ("I2C Master Write",        "rtl_i2c_master.vcd",         "i2c:scl=scl:sda=sda",                                           ["Start", "53", "Stop"]),
    ("I2C Master Read",         "rtl_i2c_master_read.vcd",    "i2c:scl=scl:sda=sda",                                           ["Start", "53", "6D", "NACK", "Stop"]),
    ("I2C Target Clock-Stretch","rtl_i2c_target_stretch.vcd", "i2c:scl=scl:sda=sda",                                           ["Start", "52", "ACK", "Stop"]),
    ("IEEE 1149.1 JTAG TAP",    "rtl_jtag_master.vcd",        "jtag:tck=tck:tms=tms:tdi=tdi:tdo=tdi",                          ["RUN-TEST/IDLE", "SELECT-DR-SCAN", "CAPTURE-DR", "SHIFT-DR", "UPDATE-DR"]),
    ("Philips I2S Stereo PCM",  "rtl_i2s_audio.vcd",          "i2s:sck=sck:ws=ws:sd=sd",                                       ["000000a5", "0000003c", "000000f1", "00000028"]),
    ("USB 1.1 LS Signalling",   "rtl_usb_ls.vcd",             "usb_signalling:dp=dp:dm=dm:signalling=low-speed",               ["SOP", "EOP"]),
    ("DMX512-A Stage Lighting", "rtl_dmx512.vcd",             "dmx512:dmx=dmx",                                                ["Break", "MAB", "Start code", "255 / 0xff", "127 / 0x7f"]),
    ("MIDI 1.0 (31,250 Exact)", "rtl_midi_tx.vcd",            "uart:rx=midi:baudrate=31250,midi",                              ["note on", "60", "127"]),
    ("Modbus RTU + HW CRC-16",  "rtl_modbus_rtu.vcd",         "uart:rx=tx:baudrate=500000,modbus",                             ["Slave ID: 1", "Read Holding Registers", "Byte count: 2"]),
    ("PS/2 Open-Drain + Parity","rtl_ps2_tx.vcd",             "ps2:clk=clk:data=data",                                         ["Data: 1c", "Parity OK"]),
    ("WS2812B 800kHz RGB LED",  "rtl_ws2812b.vcd",            "rgb_led_ws281x:din=din",                                        ["55aaf0"]),
    ("Wiegand Dual-Rail RFID",  "rtl_wiegand26.vcd",          "wiegand:d0=d0:d1=d1",                                           ["wiegand-1: 0", "wiegand-1: 1"]),
]


def main():
    if shutil.which("sigrok-cli") is None:
        print("ERROR: sigrok-cli not installed.")
        sys.exit(1)

    print("=== RULEWIRE INDEPENDENT THIRD-PARTY SIGROK-CLI VERIFICATION (16 REAL VERILOG RTL VCDS) ===")
    results = []
    failed = []

    for label, vcd_name, dec_spec, expected in CHECKS:
        vcd_path = VCD_DIR / vcd_name
        if not vcd_path.exists():
            failed.append((label, f"Missing {vcd_path}"))
            continue
        cmd = ["sigrok-cli", "-i", str(vcd_path), "-I", "vcd", "-P", dec_spec]
        res = subprocess.run(cmd, capture_output=True, text=True)
        out = res.stdout
        lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
        ok = (res.returncode == 0) and all(exp.lower() in out.lower() for exp in expected)
        results.append({
            "label": label,
            "vcd": vcd_name,
            "decoder": dec_spec,
            "expected": expected,
            "passed": ok,
            "annotation_count": len(lines),
            "sample_annotations": lines[:8],
        })
        if ok:
            print(f"  [PASS] {label:26s} | {vcd_name:26s} | {len(lines):3d} ann | matched {expected}")
        else:
            print(f"  [FAIL] {label:26s} | {vcd_name:26s} | rc={res.returncode}")
            print("         STDERR:", res.stderr.strip()[:300])
            print("         STDOUT:", " | ".join(lines[:12])[:400])
            failed.append((label, expected))

    manifest_path = VCD_DIR / "sigrok_manifest.json"
    manifest_path.write_text(json.dumps({
        "passed": len(CHECKS) - len(failed),
        "total": len(CHECKS),
        "results": results,
    }, indent=2))
    print(f"\nSUMMARY: {len(CHECKS) - len(failed)}/{len(CHECKS)} PASSED -> {manifest_path}")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
