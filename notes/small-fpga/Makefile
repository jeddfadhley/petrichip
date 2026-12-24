# make PART=hx1k|up5k|ecp5 [CRC=1] [SEED=2]     Yosys, nextpnr, pack. The bitstream is build/top.bin.
PART ?= up5k
CRC ?= 0
SEED ?= 1
MHZ = 50
READ = read_verilog top.v fixed.v; chparam -set CRC $(CRC) top;
B = build

all: $(B)/top.bin
synth: $(B)/top.json
pnr: $(B)/top.cfg

ifeq ($(PART),ecp5)
$(B)/top.json: top.v fixed.v
	mkdir -p $(B)
	yosys -q -l $(B)/yosys.log -p "$(READ) synth_ecp5 -top top -json $@"
$(B)/top.cfg: $(B)/top.json
	nextpnr-ecp5 -q -l $(B)/nextpnr.log --25k --package CABGA256 --lpf-allow-unconstrained --freq $(MHZ) --seed $(SEED) --json $< --textcfg $@
$(B)/top.bin: $(B)/top.cfg
	ecppack --compress $< $@
else
DEVICE_hx1k = hx
DEVICE_up5k = u
PACKAGE_hx1k = tq144
PACKAGE_up5k = sg48
$(B)/top.json: top.v fixed.v
	mkdir -p $(B)
	yosys -q -l $(B)/yosys.log -p "$(READ) synth_ice40 -device $(DEVICE_$(PART)) -top top -json $@"
$(B)/top.cfg: $(B)/top.json
	nextpnr-ice40 -q -l $(B)/nextpnr.log --$(PART) --package $(PACKAGE_$(PART)) --freq $(MHZ) --seed $(SEED) --json $< --asc $@
$(B)/top.bin: $(B)/top.cfg
	icepack $< $@
endif
clean:
	rm -rf $(B)
.DELETE_ON_ERROR:
.PHONY: all synth pnr clean
