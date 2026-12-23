# Lane B (pncheck) open questions

Each has the choice pncheck makes today. Owner of the answer in brackets.

1. **Step semantics, not interleaving.** pncheck fires any non-empty set of enabled rows with pairwise disjoint IN sets (that is exactly the set of possible f(R) under SPEC 1.3 rule 3 with readiness free). Interleaving alone would miss PINCLASH and test-arc effects. OK? [spec]
2. **Two rows producing the same place in one step.** `M'` is an OR, so one token is lost. pncheck reports it as OVERFLOW. Does the RTL flag it, or only "arrives at a place that keeps one"? [A/RTL] **Model (lane A) flags it too: consistent.**
3. **Two firing rows acting on one counter** (e.g. DEC + RELOAD) is undefined in v0.1. pncheck reports "counter-action exclusion" FAIL and explores each winner. Should the chip use lower-index-wins like pins? [spec] **Model: lowest firing row wins, no fault. pncheck keeps the lint (behaviour is priority-dependent) and explores every winner, a superset.**
4. **DEC at 0**: wrap to 255 (default) or saturate? `--dec-at-zero` switches. [A/RTL] **Model wraps: matches the default.**
5. **Counter reset value**: assumed 0; reload values come from the net. A counter with no known reload is treated as free (guards always satisfiable). [A]
6. **Data guard channel**: config.py has DG_MODE but no DG channel field. Is it the row's DA_CHAN? [A] **Answered by netfmt.md: one channel field per row; `from_image` uses DA_CHAN.**
7. **Dead markings that are intended** (one-shot nets, error sinks): pncheck accepts a `terminal` list of markings. Should the .pn format have `terminal {...}` and `home {...}` (default home = initial marking)? [A]
8. **Host token writes** (TOKEN_SET/CLR, MARK while running) are outside the model; results hold only for runs from the loaded marking. Fine to state that in the write-up? [owner]
9. **Contradictory guards in one step** (same pin high and low, bit==1 and bit==0, LOAD with TX empty on one channel) are treated as unable to fire together. This removes false PINCLASH alarms and stays sound because all rows see one pin sample per clock. Agree? [spec]
10. **Python speed**: measured 2x10^4 states/s on four concurrent UART TX nets (14,641 states, 16 steps per state, 0.7 s). So ~10^6 states is about a minute; the 10^7 bound is ~10 min and several GB. Step enumeration grows as 2^(concurrent enabled rows). Speed up (bitset successor cache, or OCaml) only if the four-protocol image needs it. [lead]
11. **Soundness cross-check** (`sw/tests/test_pncheck_model.py`): random 5-place/6-row nets run on lane A's Model with random pins and FIFO pushes; every (marking, counters) must be in pncheck's reachable set and every model fault a pncheck FAIL. 3,000 seeds clean after fixing one bug it found (bit==1 and TX-empty guards wrongly treated as exclusive, which hid a PINCLASH). Rerun it whenever model.py changes. [B]
12. **`check_text`** uses `Assembly.words`, `.symbols` and `.mutexes` (bitmask groups). Works on .pn text now (`sw/tests/test_pncheck_text.py`). If asm adds `home`/`terminal` statements (Q7), pncheck will read them. [A]
