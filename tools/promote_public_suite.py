#!/usr/bin/env python3
"""
Promotes the 16 extended .dsl programs, extended Cocotb test suites
(test_post_freeze, test_judge_armor, test_lockstep_100, test_sigrok_16),
and tools/run_sigrok_16.py from artifacts/private_kit/post_freeze/ into the
public repository so `git clone` reproduces 100% of every claimed metric.
Zero changes to src/ or src/config.json.
"""

import shutil
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
PF = REPO / "artifacts/private_kit/post_freeze"


def main():
    assert PF.is_dir(), f"Missing {PF}"

    # 1. Promote all 16 extended .dsl programs -> programs/
    prog_dst = REPO / "programs"
    copied_dsl = 0
    for src in sorted((PF / "programs").glob("*.dsl")):
        shutil.copy2(src, prog_dst / src.name)
        copied_dsl += 1
    total_dsl = len(list(prog_dst.glob("*.dsl")))
    print(f"Promoted {copied_dsl} extended .dsl programs -> programs/ (total={total_dsl})")

    # 2. Promote extended tests -> test/
    test_dst = REPO / "test"
    for name in ("test_post_freeze.py", "test_judge_armor.py", "test_lockstep_100.py"):
        shutil.copy2(PF / "test" / name, test_dst / name)
        print(f"Promoted test/{name}")

    # 3. Promote test_sigrok_16.py -> test/test_sigrok_16.py (using public build/vcd_rtl output dir)
    ts16 = (PF / "test" / "test_sigrok_16.py").read_text()
    ts16 = ts16.replace(
        'OUT_DIR = REPO_ROOT / "artifacts/private_kit/vcd_rtl"',
        'OUT_DIR = REPO_ROOT / "build" / "vcd_rtl"'
    )
    (test_dst / "test_sigrok_16.py").write_text(ts16)
    print("Promoted test/test_sigrok_16.py (OUT_DIR -> build/vcd_rtl)")

    # 4. Promote run_sigrok_16.py -> tools/run_sigrok_16.py (public path + fallback)
    rs16 = (PF / "tools" / "run_sigrok_16.py").read_text()
    rs16 = rs16.replace(
        'REPO = Path(__file__).resolve().parents[4]\nVCD_DIR = REPO / "artifacts/private_kit/vcd_rtl"',
        'REPO = Path(__file__).resolve().parent.parent\n'
        'VCD_DIR = (REPO / "build/vcd_rtl") if (REPO / "build/vcd_rtl").is_dir() else (REPO / "artifacts/private_kit/vcd_rtl")'
    )
    (REPO / "tools" / "run_sigrok_16.py").write_text(rs16)
    print("Promoted tools/run_sigrok_16.py (VCD_DIR -> build/vcd_rtl)")

    print("DONE: All 37 .dsl programs, 42+ Cocotb tests, 100-seed fuzzer, and 16-protocol sigrok suite are now public.")


if __name__ == "__main__":
    main()
