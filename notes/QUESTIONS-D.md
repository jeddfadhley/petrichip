# Hardcaml RTL: decisions where SPEC.md is silent (made by an AI agent)

The RTL follows the Python model (sw/petri/model.py, notes/QUESTIONS-A.md) bit
for bit. A lockstep co-simulation checks this clock by clock on random
programs (`python3 hw/test/cosim.py N SEED`, small build). The row layout and
register map are the same as sw/petri/config.py. `generate.exe -layout`
prints them as JSON from hw/src/layout.ml.

## Where the RTL adds to the model (no conflict with it)
1. Extra read-only registers at the top of the address space: 0x7F ID =
   0x5043, 0x7E words per row, 0x7D FIFO depth, 0x7C P, 0x7B R, 0x7A T,
   0x79 {C, K}. The model reads these as 0. The map must end below 0x79
   (checked at build time).
2. Read side effects happen when the 16-bit word has been fully clocked out,
   not when it is latched, so an aborted read loses nothing. An RX pop only
   happens if the FIFO was non-empty when the word was latched. A FIRED read
   clears only the bits it returned. At the model's level (read, then clock)
   this is the same behaviour.
3. ROW_DATA readback is a build option (`row_readback`, off in the default
   build: a 48 x 9 word mux is several thousand cells). Readback returns 0
   for unused bits above the row fields. The model returns whatever the host
   wrote there.
4. ROW_SEL is 8 bits in the RTL (R <= 255).
5. rst_n passes two flops, so reset acts 2 clocks late. Row config flops
   have no reset; the host loads every row.
6. If the host lowers DELAY below a running age, the age clears and the row
   waits DELAY+1 clocks again. The model does the same.

## Open
- Default sizes are SPEC 1.1 (hw/src/config.ml `Default`) until
  notes/AREA.md sets them. The change is one edit there plus `make verilog`.
- Area hotspots: pin actions (16 pins x 2R priority slots) and the
  step matrix (R x P, with the two-producer OVERFLOW check) are most of the
  logic. Dropping the two-producer check, or treating PINCLASH as "undefined
  result" instead of "lowest wins", would make both cheaper. Both are
  semantic changes, for the owner and the model's AI agent to decide.
