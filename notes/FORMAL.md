# Formal checks on the real core (lane P, 23 Dec)

The properties in `formal/petri_props.sv` now run on the Hardcaml core, not only on the self-test core. `formal/run.sh` builds the core, the probe wrapper and the properties, then runs yosys-smtbmc with bitwuzla.

## What is proved, and on which core

| Core | Sizes (P R T C K D) | Check | Result |
|---|---|---|---|
| Hardcaml `generate.exe -small` (Config.Small) | 16 8 4 2 1 4 | BMC depth 12 from a free state | PASS (local, 23 Dec) |
| same | same | k-induction depth 4 | PROVED: every property holds at every reachable clock (unbounded) |
| `src/petrichip_core.v` (spec/default) | 32 48 32 4 2 8 | BMC depth 8 (`FULL_DEPTH`) | CI only (`check/full`) |
| `ci/configs/mid`, `ci/configs/big` | 48 64 32 8 4 8 / 64 64 48 8 4 8 | BMC depth 8 | CI only (`check/mid`, `check/big`), new; may need a lower depth to fit the 60 min limit |
| self-test core (tiny) | 8 8 4 2 2 4 | BMC 12 + k-induction 4; 19 mutants | PASS, PROVED, 19/19 killed by the named property (re-run after the property changes below) |

"Free state" means BMC starts from any register values: any configuration, marking, ages, counters, FIFO counts and SPI state. So a bounded pass covers every reachable configuration for that many clocks after any reachable state. The unbounded result is for Config.Small only. Spec, mid and big are bounded.

The same RTL generator builds every size. The properties are written for any size. So the small proof is evidence for the logic, but it is not a proof of the 48-row chip.

## Mutants on the real core

Each control in `formal/mutants.tsv` injects one fault (`yosys mutate`) at the wire behind a probe. It must be caught by the property it names.

- Local, Config.Small, MUT_DEPTH 6: `enable_flip` was killed by `p_enabled`, `fire_lost` by `p_fire`, and `tx_count` by `p_ch_fifo`. All 3 of 3 were caught by the named property.
- CI: every control runs as a mutant job against `full` (the real `src/petrichip_core.v`) and against `tiny`. Results are in the `mutant-full-*` artifacts.

## A missing probe now fails

Before 23 Dec, a real-core job whose probes were missing printed "SKIPPED: probes not mapped" and still passed. That was a false green: 28 of the 30 probes were missing.

Now `run.sh small|full|mid|big|mutant|mutants|sample` exits with code 4 and prints "FAIL: probes not mapped" if any probe wire is missing. `SKIP_UNMAPPED` has been removed.

## How the probes reach the real core

`formal/probes.map` maps each probe to names that already exist in the generated Verilog after yosys `flatten`:

- Hardcaml `--` names, such as `run`, `marking`, `count0` and `chan0.tx_count`.
- Hierarchy port names, such as `row3.enabled`, `petrichip_step.fire` and `petrichip_spi.wr`.

There are no extra ports. One new Hardcaml name was needed: `chan%d.tx_head`, the FIFO head in `hw/src/channel.ml`. That change only renames signals. The flattened yosys cell counts are identical before and after for spec, mid, big, the three -lean presets and default. `make hwtest` passes, and `cosim.py 300 1` gave 0 mismatches.

`cfg_row` is put together in the wrapper from three parts:

- `petrichip_regs.cfg%d`
- zero padding
- `petrichip_regs.delay%d`, or zeros for immediate rows

The self-test core keeps its identity names in `formal/probes_ref.map`.

## Property changes to match the chip (review these)

1. **Reads act on the word returned.** On the chip, a read word is latched first (`rd_word`, `rd_rx_valid`). Its side effects happen once the word has been clocked out.
   - A FIRED read now clears exactly the bits that the read returned. Before, it cleared the whole word.
   - An RX pop now needs the head to have been valid when it was read, and the FIFO to hold data before that edge.

   Two probes were added: `rd_word` and `rd_valid`. On the self-test core these are constants, `FFFF` and 1. Its RX pop now uses the count before the edge.
2. **ROW_SEL is 8 bits and wraps.** This matches `hw/src/regs.ml`. It answers QUESTIONS-E Q6. `sw/petri/model.py` still keeps 16 bits, a model/hardware difference that only shows when ROW_SEL reaches 256 or more.
3. **Pad bits are not stored.** `p_row_land` compares only the bits that belong to a field (`FMASK` from gen_cfg). The chip stores only those bits.
4. **The reset is the synchronised one.** The properties see `rst_s2`, so the two-flop reset synchroniser itself is not checked.
5. `RPB` is now clog2(RW), the width of the hardware word pointer.

## Not covered (honest list)

- **FIFO data order.** Only the counts, overrun, and the TX head on LOAD are checked. Which byte comes out of RX, or which byte comes after the head in TX, is not checked. That needs a FIFO scoreboard.
- **MISO read data and STATUS.** `rd_word` is used but not checked against the register it came from. So the read multiplexer, STATUS, the CHAN status bits, the ID and SIZE registers, and ROW_DATA readback are unchecked.
- **SPI framing.** The bit-level SPI decoder (`petrichip_spi`: CS, SCK edges, bit counter, auto-increment) is free. The properties start from its decoded strobes. A deep BMC from reset (about 200 clocks) would be needed.
- **The -lean variant** (SPEC 1.3b). Its pin OR-combine and its missing two-producer OVERFLOW differ from these properties, so lean cores are not checked.
- **The reset synchroniser and the pin/SPI input synchronisers.** For pins, `p_sync` checks pin_s against `pins_in` two clocks earlier. That is checked.
- **Unbounded proofs at spec, mid and big sizes.** These are bounded only.
