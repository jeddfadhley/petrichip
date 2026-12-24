# records the RTL's pads: make -f vectors.mk
SIM = icarus
TOPLEVEL_LANG = verilog
ROOT := $(abspath $(dir $(lastword $(MAKEFILE_LIST)))..)
VERILOG_SOURCES = $(ROOT)/src/tt_um_petrichip.v $(ROOT)/src/petrichip_core.v $(ROOT)/gates/record.v
TOPLEVEL = record
COCOTB_TEST_MODULES = vectors
SIM_BUILD = $(ROOT)/gates/build/rec
export PYTHONPATH := $(ROOT)/gates:$(PYTHONPATH)
export COCOTB_RESULTS_FILE = $(ROOT)/gates/build/rec/results.xml
include $(shell cocotb-config --makefiles)/Makefile.sim
