# Unified Verification Makefile — Rulewire 60.0 MHz Match-Action Protocol ASIC
# Frozen Silicon Tag: v2.0-rulewire-silicon (commit 978421e, IHP 130nm CMOS5L)
.PHONY: judge-replay selftest cert lint test test-drift test-all formal mutate fuzz sigrok gls gls-all verify_all

# Track A (< 3s, zero Docker/EDA needed — Python 3 stdlib only):
judge-replay: selftest cert
	python3 host/tt_runner.py --dry-run

selftest:
	python3 tools/selftest.py

cert:
	python3 tools/rulewire_cert.py --all

# Track B (Full Silicon Verification inside Tiny Tapeout / IIC-OSIC-TOOLS `eda` container):
lint:
	verilator --lint-only -Wall --top-module tt_um_shubham_gotawade_proto \
		src/sync_fifo.v src/wire_codec.v src/pin_trace.v src/ma_engine.v src/project.v

test: selftest lint
	$(MAKE) -C test -B

test-drift:
	$(MAKE) -C test -B COCOTB_TEST_MODULES=test_dpll_drift

test-all: selftest lint
	$(MAKE) -C test -B COCOTB_TEST_MODULES=test,test_rulewire,test_partial_reconfig,test_post_freeze,test_judge_armor,test_dpll_drift

formal:
	python3 tools/run_formal.py

mutate:
	python3 tools/mutate.py

fuzz:
	$(MAKE) -C test -B COCOTB_TEST_MODULES=test_lockstep_100

sigrok:
	$(MAKE) -C test -B COCOTB_TEST_MODULES=test_sigrok_16
	python3 tools/run_sigrok_16.py

gls:
	PDK_ROOT=$${PDK_ROOT:-/foss/pdks} $(MAKE) -C test -B GATES=yes PDK=ihp-sg13cmos5l

gls-all:
	PDK_ROOT=$${PDK_ROOT:-/foss/pdks} $(MAKE) -C test -B GATES=yes PDK=ihp-sg13cmos5l \
		COCOTB_TEST_MODULES=test,test_rulewire,test_partial_reconfig,test_post_freeze,test_judge_armor,test_dpll_drift

verify_all: test-all formal mutate fuzz sigrok
