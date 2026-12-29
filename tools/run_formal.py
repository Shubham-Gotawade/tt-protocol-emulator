#!/usr/bin/env python3
"""Run modular SymbiYosys (sby) formal proofs and cover reachability checks."""

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def detect_engine() -> str:
    if shutil.which("yices-smt2"):
        return "smtbmc yices"
    if shutil.which("z3"):
        return "smtbmc z3"
    if shutil.which("bitwuzla"):
        return "smtbmc bitwuzla"
    if shutil.which("btormc"):
        return "btor btormc"
    raise RuntimeError("No SMT/BTOR solver found (need yices-smt2, z3, bitwuzla, or btormc)")


def run_task(name: str, mode: str, depth: int, top: str, src_files: list[str], engine: str):
    file_names = " ".join(Path(f).name for f in src_files)
    file_paths = "\n".join(str(REPO / f) for f in src_files)
    sby_text = (
        f"[options]\nmode {mode}\ndepth {depth}\n\n"
        f"[engines]\n{engine}\n\n"
        f"[script]\nread -formal {file_names}\nprep -top {top}\n\n"
        f"[files]\n{file_paths}\n"
    )

    with tempfile.TemporaryDirectory(prefix=f"sby_{name}_{mode}_") as td:
        sby_path = Path(td) / f"{name}_{mode}.sby"
        sby_path.write_text(sby_text)
        res = subprocess.run(["sby", "-f", str(sby_path)], cwd=td, capture_output=True, text=True)
        if res.returncode != 0:
            print(f"FAIL: {name} ({mode}, depth={depth})")
            print(res.stdout[-1500:])
            print(res.stderr[-1500:])
            return False
        print(f"PASS: formal/{name} [{mode}, depth={depth}, engine='{engine}']")
        return True


def main():
    if not shutil.which("sby"):
        print("ERROR: SymbiYosys (sby) not found in PATH. Run inside `eda`.")
        sys.exit(1)
    engine = detect_engine()
    tasks = [
        ("sync_fifo", "bmc",   16, "fv_sync_fifo", ["src/sync_fifo.v", "formal/fv_sync_fifo.v"]),
        ("sync_fifo", "cover", 16, "fv_sync_fifo", ["src/sync_fifo.v", "formal/fv_sync_fifo.v"]),
        ("ma_engine", "bmc",   10, "fv_ma_engine", ["src/ma_engine.v", "formal/fv_ma_engine.v"]),
        ("ma_engine", "cover", 10, "fv_ma_engine", ["src/ma_engine.v", "formal/fv_ma_engine.v"]),
    ]
    ok = True
    for t in tasks:
        if not run_task(*t, engine=engine):
            ok = False
    if not ok:
        sys.exit(1)
    print(f"ALL {len(tasks)}/{len(tasks)} SYMBIYOSYS FORMAL & COVER CHECKS PASSED")


if __name__ == "__main__":
    main()
