# AI Assistance Log

Transparent disclosure for the Jane Street x Tiny Tapeout Protocol Emulator ASIC competition.

| Date | Stage | AI Role | Independent Verification & Ownership |
|---|---|---|---|
| 2026-12-29 | Stage 1 | Diagnosed CI Pages 404 and missing pinout failures; drafted Dual-Engine 48-bit rule spec, pinout, and docs scaffold | Audited baseline repo/CI logs, enabled GitHub Pages, verified architecture constraints and pin mapping |
| 2026-12-29 | Stage 2 | Drafted `tools/p4c.py` DSL compiler, static safety checker, `tools/sim.py` golden simulator, and initial `.dsl` protocol suite | Executed `tools/selftest.py` locally, verified all 4 protocol + safety suites |
| 2026-12-29 | Stage 3 | Authored modular synthesizable RTL (`src/sync_fifo.v`, `src/ma_engine.v`, `src/project.v`), `test/test.py` cocotb suite, and unified `Makefile` | Executed Verilator `-Wall` lint, `cocotb` RTL verification, GitHub Actions `8x4` CMOS5L hardening, and `GATES=yes` GLS |
