#!/usr/bin/env python3
"""Extract multi-corner PPA metrics from Tiny Tapeout metrics.csv and update README.md & docs/ARCHITECTURE.md."""

import argparse
import csv
import re
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def load_metrics(csv_path: Path) -> dict:
    data = {}
    with csv_path.open() as f:
        for row in csv.reader(f):
            if len(row) == 2:
                data[row[0].strip()] = row[1].strip()
    return data


def build_table(m: dict, gls_str: str, run_label: str, slow_note: str = "") -> str:
    util = float(m.get("design__instance__utilization__stdcell", m.get("design__instance__utilization", "0"))) * 100.0
    cells = int(float(m.get("design__instance__count__stdcell", "0")))
    slow_ws = float(m.get("timing__setup__ws__corner:nom_slow_1p08V_125C", m.get("timing__setup__ws", "0")))
    slow_fmax = float(m.get("timing__clock__fmax__corner:nom_slow_1p08V_125C__clock:clk",
                            m.get("timing__clock__fmax__corner:nom_slow_1p08V_125C",
                                  m.get("timing__clock__fmax", "0"))))
    typ_fmax = float(m.get("timing__clock__fmax__corner:nom_typ_1p20V_25C__clock:clk",
                           m.get("timing__clock__fmax__corner:nom_typ_1p20V_25C", "0")))
    fast_hold = float(m.get("timing__hold__ws__corner:nom_fast_1p32V_m40C", m.get("timing__hold__ws", "0")))
    pwr_mw = float(m.get("power__total", "0")) * 1000.0
    drc = int(float(m.get("magic__drc_error__count", "0"))) + int(float(m.get("route__drc_errors", "0")))
    lvs = int(float(m.get("design__lvs_error__count", "0")))
    ant = int(float(m.get("antenna__violating__nets", "0")))

    sign = "+" if slow_ws >= 0 else ""
    hsign = "+" if fast_hold >= 0 else ""
    note_sfx = f" {slow_note}" if slow_note else ""
    return (
        "<!-- PPA_TABLE_START -->\n"
        "| Milestone | Stdcell Util | Stdcell Count | Slow (`1.08V, 125°C`) Fmax / Setup | Typical (`1.20V, 25°C`) Fmax | Fast (`1.32V, -40°C`) Hold | Total Power | DRC / LVS / Ant | Post-PnR GLS (`GATES=yes`) |\n"
        "|---|---|---|---|---|---|---|---|---|\n"
        "| **v0.5 Baseline** (2 engines, Run `#4`, `v0.5-baseline-gls`) | **18.53%** | 10,921 | **77.40 MHz** (`+7.08 ns`) | **124.2 MHz** | **+0.103 ns** | 8.18 mW | **0 / 0 / 0** | **8/8 PASS** (local + CI) |\n"
        f"| **v1.0 Quad** (4 engines + `wire_codec` + `pin_trace`, {run_label}) | **{util:.2f}%** | {cells:,} | **{slow_fmax:.2f} MHz** (`{sign}{slow_ws:.2f} ns`{note_sfx}) | **{typ_fmax:.2f} MHz** | **{hsign}{fast_hold:.3f} ns** | {pwr_mw:.2f} mW | **{drc} / {lvs} / {ant}** | **{gls_str}** |\n"
        "<!-- PPA_TABLE_END -->"
    )


def patch_file(path: Path, table_md: str):
    txt = path.read_text()
    pat = re.compile(r"<!-- PPA_TABLE_START -->.*?<!-- PPA_TABLE_END -->", re.DOTALL)
    if not pat.search(txt):
        raise RuntimeError(f"PPA markers not found in {path}")
    path.write_text(pat.sub(table_md, txt, count=1))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("metrics_csv", type=Path, help="Path to stats/metrics.csv from tt_submission")
    ap.add_argument("--gls", default="13/13 PASS (local + CI)", help="GLS verdict string")
    ap.add_argument("--run", default="Run `#6`", help="Run label")
    ap.add_argument("--slow-note", default="", help="Optional note appended inside slow-corner parentheses")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    m = load_metrics(args.metrics_csv)
    table = build_table(m, args.gls, args.run, args.slow_note)
    print(table)
    if not args.dry_run:
        for rel in ("README.md", "docs/ARCHITECTURE.md"):
            patch_file(REPO / rel, table)
            print(f"UPDATED {rel}")


if __name__ == "__main__":
    main()
