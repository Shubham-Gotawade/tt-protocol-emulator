# Unified Verification Makefile — Micro-P4 v1.0 Quad Match-Action ASIC
.PHONY: selftest lint test formal mutate gls verify_all

selftest:
	python3 tools/selftest.py

lint:
	verilator --lint-only -Wall --top-module tt_um_shubham_gotawade_proto \
		src/sync_fifo.v src/wire_codec.v src/pin_trace.v src/ma_engine.v src/project.v

test: selftest lint
	$(MAKE) -C test -B

formal:
	python3 tools/run_formal.py

mutate:
	python3 tools/mutate.py

gls:
	PDK_ROOT=$${PDK_ROOT:-/foss/pdks} $(MAKE) -C test -B GATES=yes PDK=ihp-sg13cmos5l

verify_all: test formal mutate
