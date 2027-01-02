#!/usr/bin/env python3
"""Run modular SymbiYosys (sby) unbounded formal proofs (k-induction, IC3/PDR) and cover checks."""

import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def detect_smt_engine() -> str:
    for bin_name, eng in (
        ("yices-smt2", "smtbmc yices"),
        ("z3", "smtbmc z3"),
        ("bitwuzla", "smtbmc bitwuzla"),
        ("btormc", "btor btormc"),
    ):
        if shutil.which(bin_name):
            return eng
    raise RuntimeError("No SMT/BTOR solver found")


def run_task(name: str, mode: str, depth: int, top: str, src_files: list[str], engine: str, timeout_s: int = 120, chparam: str = ""):
    file_names = " ".join(Path(f).name for f in src_files)
    file_paths = "\n".join(str(REPO / f) for f in src_files)
    depth_line = "" if engine == "abc pdr" else f"depth {depth}\n"
    sby_text = (
        f"[options]\nmode {mode}\n{depth_line}\n"
        f"[engines]\n{engine}\n\n"
        f"[script]\nread -formal {file_names}\n{chparam + chr(10) if chparam else ''}prep -top {top}\n\n"
        f"[files]\n{file_paths}\n"
    )
    tag = f"PROVE ({engine})" if mode == "prove" else f"{mode.upper()} (d={depth})"
    print(f"RUN : formal/{name:16s} [{tag:22s}] ...", end=" ", flush=True)
    t0 = time.monotonic()

    with tempfile.TemporaryDirectory(prefix=f"sby_{name}_{mode}_") as td:
        sby_path = Path(td) / f"{name}_{mode}.sby"
        sby_path.write_text(sby_text)
        try:
            res = subprocess.run(
                ["sby", "-f", str(sby_path)],
                cwd=td, capture_output=True, text=True, timeout=timeout_s
            )
        except subprocess.TimeoutExpired:
            print(f"TIMEOUT ({timeout_s}s)", flush=True)
            return False

        dt = time.monotonic() - t0
        if res.returncode != 0:
            print(f"FAIL ({dt:.1f}s)", flush=True)
            print(res.stdout[-1500:], flush=True)
            print(res.stderr[-1500:], flush=True)
            return False
        print(f"PASS ({dt:.1f}s)", flush=True)
        return True


def main():
    if not shutil.which("sby"):
        print("ERROR: SymbiYosys (sby) not found in PATH. Run inside `eda`.")
        sys.exit(1)
    smt = detect_smt_engine()
    tasks = [
        ("sync_fifo",        "prove", 14, "fv_sync_fifo",        ["src/sync_fifo.v",  "formal/fv_sync_fifo.v"],        "abc pdr"),
        ("sync_fifo",        "cover", 14, "fv_sync_fifo",        ["src/sync_fifo.v",  "formal/fv_sync_fifo.v"],        smt),
        ("ma_engine",        "prove", 10, "fv_ma_engine",        ["src/ma_engine.v",  "formal/fv_ma_engine.v"],        smt),
        ("ma_engine",        "cover", 10, "fv_ma_engine",        ["src/ma_engine.v",  "formal/fv_ma_engine.v"],        smt),
        ("wire_codec",       "prove", 10, "fv_wire_codec",       ["src/wire_codec.v", "formal/fv_wire_codec.v"],       smt),
        ("wire_codec",       "cover", 14, "fv_wire_codec",       ["src/wire_codec.v", "formal/fv_wire_codec.v"],       smt),
        ("pin_trace",        "prove",  8, "fv_pin_trace",        ["src/pin_trace.v",  "formal/fv_pin_trace.v"],        "abc pdr"),
        ("pin_trace",        "cover", 22, "fv_pin_trace",        ["src/pin_trace.v",  "formal/fv_pin_trace.v"],        smt, 120, "chparam -set POST_CNT_INIT 14 fv_pin_trace"),
        ("sram_vault",       "prove",  8, "fv_sram_vault",       ["src/sram_vault.v", "formal/fv_sram_vault.v"],       "abc pdr"),
        ("sram_vault",       "cover", 72, "fv_sram_vault",       ["src/sram_vault.v", "formal/fv_sram_vault.v"],       smt),
        ("partial_reconfig", "prove", 10, "fv_partial_reconfig", ["src/sram_bb.v", "src/project.v", "formal/fv_partial_reconfig.v"], smt),
        ("partial_reconfig", "cover", 12, "fv_partial_reconfig", ["src/sram_bb.v", "src/project.v", "formal/fv_partial_reconfig.v"], smt),
    ]
    ok = True
    for t in tasks:
        if not run_task(*t):
            ok = False
    if not ok:
        sys.exit(1)
    print(f"ALL {len(tasks)}/{len(tasks)} UNBOUNDED SYMBIYOSYS FORMAL & COVER CHECKS PASSED", flush=True)


if __name__ == "__main__":
    main()
