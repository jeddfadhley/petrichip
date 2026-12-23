# PetriChip top-level targets.
#   make verilog   Hardcaml (hw/) -> src/petrichip_core.v (needs the opam switch "petrichip")
#   make hwtest    dune tests in hw/test
#   make smoke     iverilog + yosys check of src/ (scripts/smoke.sh)
#   make test      cocotb smoke tests (test/)
#
# Until `make verilog` has produced src/petrichip_core.v, src/petrichip_core_stub.v
# stands in for the core (test/Makefile and scripts/smoke.sh pick whichever exists;
# info.yaml must be switched by hand).

OPAM_SWITCH ?= petrichip
# Runs a command inside the opam switch, or fails with a clear message if OCaml/opam
# is not installed yet (see hc-install.sh).
OPAM_EXEC = if command -v opam >/dev/null 2>&1 && opam env --switch=$(OPAM_SWITCH) >/dev/null 2>&1; then \
	  eval "$$(opam env --switch=$(OPAM_SWITCH))" && cd hw && $(1); \
	else \
	  echo "make: opam switch '$(OPAM_SWITCH)' not available yet (Hardcaml not installed; see hc-install.sh)."; \
	  echo "      src/petrichip_core_stub.v stays in use."; exit 1; \
	fi

.PHONY: verilog hwtest smoke test clean
verilog:
	@$(call OPAM_EXEC,dune build ./bin/generate.exe 2>&1 && ./_build/default/bin/generate.exe > ../src/petrichip_core.v.tmp && mv ../src/petrichip_core.v.tmp ../src/petrichip_core.v && echo "wrote src/petrichip_core.v")

hwtest:
	@$(call OPAM_EXEC,dune test)

smoke:
	scripts/smoke.sh

test:
	$(MAKE) -C test
	@! grep -q failure test/results.xml

clean:
	rm -rf hw/_build test/sim_build test/results.xml build
