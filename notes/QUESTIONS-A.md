# Model and assembler: choices where SPEC.md was open

SPEC.md v0.1 ambiguities. Each picks the simplest reading; the model
(`sw/petri/model.py`) implements exactly this. An AI agent made these choices. The agents for the
checker, the RTL and the formal properties follow them or raise them with the owner.

1. **Data guard channel.** DG is 2 bits with no channel index; it uses the
   row's DA channel field. DATA/OD_DATA pin actions also use that field. One
   channel per row.
2. **Synchroniser and edges.** Two flops s1, s2 plus an edge flop s3. Level
   guards read s2; rise = s2 & ~s3, fall = ~s2 & s3. SHIFT fills from s2.
   A pin change applied on clock call n is first seen by guards at edge n+2;
   the output register updates at that edge, so pin-in to pin-out is 3 clocks.
3. **`after N`** sets the raw DELAY = N (fires on the (N+1)th enabled clock;
   self-loop period N+1). No hidden -1 in the assembler.
4. **Ready clears age even when blocked** by a lower row (SPEC 1.3.2 read
   literally). A blocked row then waits DELAY+1 clocks again.
5. **A row with IN = 0 never fires** (all-zero rows are inert; no source
   transitions). Costs one OR per row.
6. **Counters** wrap on DEC at 0 (mod 2^counter_bits). Values reset to 0;
   load does not copy reloads into values.
7. **Resource clashes other than pins.** Two firing rows acting on one
   counter or one channel: the lowest row's action happens, the others' are
   dropped, no fault. Two LOAD rows on one FIFO with one byte can both fire;
   only the lowest pops. Two firing rows producing into one place set
   OVERFLOW (1-safety), as does a token arriving at a kept place.
   PINCLASH also counts PA0 and PA1 of one row on the same pin.
8. **Host write timing.** A host write lands at the next clock edge; the
   engine at that edge uses pre-write values (RUN written at edge n first
   steps at n+1; STEP likewise). Merge rules: marking = (engine | SET) & ~CLR;
   FIFO pop before push; FIRED keeps bits fired at the clearing edge; MARK
   writes ignored while RUN (or a STEP) is active at that edge; PIN_OUT/OE
   host writes lose to a firing row's action on the same pin. Read side
   effects (RX pop, FIRED clear, ROW_DATA advance) land at the next edge.
9. **Stream ports.** ROW_DATA and D_FIFO do not auto-increment the SPI
   address (otherwise "streams nine words" cannot work); all others do.
10. **Pins.** Reset: out = 0, oe = 0. RELEASE: oe = 0, out kept.
    OD_DATA: out = 0, oe = ~bit. HIGH/LOW/TOGGLE/DATA set oe = 1. Pins 8-14
    map to uo_out (OE has no effect there); pin 15 has no output pad.
11. **Halt on fault.** If HALT_ON_FAULT and any sticky fault is set after an
    edge, RUN clears at that edge (the faulting step still happened).
12. **Bit order.** D_CFG bit 4 selects MSB-first (end bit sr[W-1], shift
    left, fill sr[0]) or LSB-first (end bit sr[0], shift right, fill
    sr[W-1]). Needed for UART (LSB) vs SPI/I2C (MSB).
13. **STATUS** packs per-channel flags 4 bits per group, so K <= 4. More
    channels need a STATUS2 register.
14. **Row placement.** Timed rows (`after N`, N > 0) take slots 0..T-1 in
    source order; delay-0 rows take T..R-1, then spare timed slots (needed
    for the all-timed 4x2). So timed rows always outrank immediate rows;
    use `@i` to override.
15. **Counter guard** compares with 0 only (==0 / !=0), per SPEC's 2-bit
    mode; value 3 of CG_MODE never holds.
