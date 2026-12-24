# Formal checks on the real core (by AI agents, 23 Dec 2026)

The properties in `formal/petri_props.sv` run on the Hardcaml core, not only on the self-test core. `formal/run.sh` builds the core, the probe wrapper and the properties, then runs yosys-smtbmc with bitwuzla.

On 23 Dec an AI agent brought the checks back to green on the current core: asynchronous reset, latch config, the SPEC 1.5 features, and the lean pin rule that both tape-out candidates use. No RTL was changed and no RTL bug was found.

## What is proved, and on which core

| Core | Sizes (P R T C K D) | Variant | Check | Result |
|---|---|---|---|---|
| `generate.exe -small` (Config.Small) | 16 8 4 2 1 4 | full rules, flop config | BMC 12 + k-induction 4 | PASS, PROVED (local, 23 Dec) |
| `-config small-lean-latch` | 16 8 4 2 1 4 | lean, latch config | BMC 8 + k-induction 4; 3 latch mutants | PASS, PROVED, 3/3 killed (local) |
| `-config small-feat-lean` | 16 8 4 4 2 4 | lean, every SPEC 1.5 feature | BMC 6 + k-induction 4; 6 feature mutants | PASS, PROVED, 6/6 killed (local; CI runs BMC 8) |
| `ci/configs/fit-default` (candidate) | 32 44 28 4 2 8 | lean, latch config | BMC 5 | PASS (local, steps 0-4 in 11 min) |
| `ci/configs/feat-lean` (candidate) | 32 44 28 8 4 4 | lean, latch, every SPEC 1.5 feature | BMC 5 | PASS (local, steps 0-4 in 13 min) |
| `src/petrichip_core.v` (feat-safe, shipped) | 32 40 24 8 4 4 | lean, latch, every SPEC 1.5 feature | BMC 5 | PASS (24 Dec) |
| `ci/configs/spec` | 32 48 32 4 2 8 | full rules, flop config | BMC 5 | CI only |
| `ci/configs/mid`, `big` | 48 64 32 8 4 8 / 64 64 48 8 4 8 | full rules, flop config | BMC 5 | CI only |
| self-test core (tiny) | 8 8 4 2 2 4 | its own sync-reset core | BMC 12 + k-induction 4; 19 mutants | PASS, PROVED, 19/19 killed (local, after the property changes) |

"Free state" means BMC starts from any register values: any configuration, marking, ages, counters, FIFO counts and SPI state. Every next-state property is a one-clock relation, so a bounded pass of depth 2 or more already checks each relation from every state (reachable or not); the extra depth covers the multi-clock checks (DELAY timing observer, the pin synchroniser, the two-clock latch write). The unbounded results (k-induction) are for the small builds only. The candidates and spec, mid and big are bounded.

The same RTL generator builds every size and the properties are written for any size, so the small proofs are evidence for the logic of the big builds, not a proof of them.

**Depth.** Each BMC step on a full-size core costs much more than the one before (fit-default locally: steps 0-2 in 12 s, step 3 2.7 min, step 4 5.4 min, step 5 about 10 min). Depth 8 never finished: the `full`, `mid` and `big` jobs of run 51223338721 were cancelled at the 60 min limit. CI now uses `FULL_DEPTH=5` (workflow input `full_depth`).

## What was wrong in CI run 51229004673, and the fixes

1. **Rate limit, not the design.** `check (selftest)` and the `mutant` jobs `fire_lost tiny`, `mark_stuck full` and `ovf_not_sticky tiny` failed in `YosysHQ/setup-oss-cad-suite@v3` ("API rate limit exceeded") before any check ran. Fix: the action now gets `github-token`. There is no pass/fail inversion in the mutant jobs: a job passes when its mutant is killed.
2. **Asynchronous reset.** State flops now clear asynchronously from the synchronised reset, so on a clock where `rst_s2` is low the registers already show their reset values. The next-state properties assumed a synchronous clear and compared them with a normal step: the small counterexample is a trace where the reset goes low at its last clock, and full, mid and big failed the same next-state properties. Fix: next-state checks need this clock out of reset too, and a new `p_areset` checks that every state register (and the pin synchroniser) is at its reset value while the reset is held. The self-test core keeps a synchronous clear (`-DPETRI_SYNC_RESET`, set by run.sh for tiny).
3. **Latch config.** A ROW_DATA write now lands one clock later: the word, row and word index are captured at the write edge (`cfg_wdata`, `cfg_trow`, `cfg_tword`), `cfg_arm` then `cfg_pulse` opens the target latches for one clock. The latches are modelled by yosys `async2sync` at clock granularity (Q = G ? D : held), which is exact when G and D settle within a clock. run.sh detects a latch core from its wires (`-DPETRI_LATCH_CFG`); then `p_cfg_pipe` checks the capture pipeline and `p_row_land` checks that the captured word lands on the pulse clock and nothing else changes. One assumption is added: no ROW_DATA write while a write is armed or pulsing. The RTL relies on this (writes are a full 16-bit SPI word apart); the SPI decoder is proved to space writes at least 32 clocks apart, `p_wr_space` below).
4. **Lean pins (SPEC 1.3b).** Both candidates are lean. The properties now follow `model.py` for lean cores: a pin takes the OR of the 3-bit codes of every slot acting on it, and two firing rows producing into one place do not raise OVERFLOW (a token landing on a held place still does).
5. **SPEC 1.5 features.** Added to the properties, each only when the preset has it:
   - INC: counter action mode 3 adds one.
   - Bridge: D_CFG is 6 bits; a bridged PUSH goes into channel k^1's TX FIFO after that FIFO's LOAD pop, overflows set channel k's OVERRUN, and a host push into a FIFO a bridge pushed into at the same edge is dropped.
   - Breakpoint: `p_bp` checks BP_PLACE, BP_ROW and the sticky STATUS bit; `p_ctrl` checks that RUN clears on a hit.
   - FAULT_INFO: `p_finfo` checks the first-fault word (kind bits and the lowest overflowing place, else clashing pin, else dropping channel), held until CLR_FAULT.
6. **Probe names.** With fault capture the step and pin modules are `petrichip_step_fc` and `petrichip_pins_fc`; `probes.map` now allows alternatives (`A|B`, first that exists) and zeros for a feature the core lacks.

New mutant controls: `formal/mutants_feat.tsv` (breakpoint flag and mask, FAULT_INFO valid and where, the bridge bit, a lean pin output) on small-feat-lean, and `formal/mutants_latch.tsv` (pulse lost, captured data bit, word index) on small-lean-latch. Each must be killed by the property it names. These sit on probe registers, so they show the new properties are not vacuous; a mutant inside the breakpoint-to-RUN path was not possible (yosys `mutate` sees only a generated name, `petrichip_debug._55`, there).

## FIFO order, host reads and SPI framing (lane formal2, 23 Dec)

Two kinds of check close these three gaps.

**1. The two blocks on their own: `formal/unit.sh`.** The SPI decoder (`petrichip_spi`) and the data channel are cut out of the generated core and checked alone, every input free, starting in reset. The base case plus k-induction (depth 5) is an unbounded proof. `unit.sh same` compares the module text: all 13 generated cores (`src/` and every `ci/configs/`) hold exactly the modules proved here, so these results are not limited to the small sizes.

| Block | Build it comes from | Result (local) | Controls |
|---|---|---|---|
| `petrichip_spi` | every build | PROVED | 13/13 killed |
| `petrichip_channel`, FIFO depth 8 | spec, mid, big, the fit presets | PROVED | 11/11 killed |
| `petrichip_channel_br`, FIFO depth 4 | feat, feat-lean, feat-safe | PROVED | 14/14 killed |

- **SPI framing (`spi_props.sv`).** The reference counts SCK rising edges after CS_N falls. Proved for any behaviour of SCK, CS_N and MOSI, at any speed:
  - A word completes exactly on rising edge 24, 40, 56... of a frame, as a write or a read by the command bit, and never otherwise (`p_frame`).
  - The address is the command's 7 bits plus one per word, and stays put at a stream port (`p_addr`, `p_addr_inc`). The written word is that word's 16 MOSI bits, MSB first (`p_wdata`).
  - A frame cut by CS_N at any bit completes nothing, and the next frame decodes from its first bit (`p_abort`, `p_frame`).
  - A read word is latched once, before its first bit (`p_load`). MISO shows bit 15-i when the host raises SCK for bit i and holds it three more clocks, provided SCK was sampled low for the three clocks before (`p_miso`, `p_miso_hold`). At the limit of clk/8 the low phase is four clocks, so there is one clock to spare for sampling jitter.
  - Two writes are at least 32 clocks apart (`p_wr_space`). This discharges the write-spacing assumption the latch-config checks make.
- **FIFO order (`chan_props.sv`).** Tag any one accepted byte and count the bytes ahead of it: that byte, unchanged, is what LOAD puts in the shift register (`p_tx_order`) or what the host reads (`p_rx_order`) when its turn comes. The whole channel also equals a plain queue model: flags, overrun, shift register, end bit, and on the bridge build the byte sent to the partner, accept and drop.

**2. New properties in the whole core: `petri_props.sv`** (real cores only, `PETRI_HOST`; they are one-clock relations like the others).

- `p_tx_data`, `p_rx_data`: the FIFO contents, read as a queue, change only by losing the oldest entry on a pop and gaining the right byte on a push: the host's, the channel's own shift register, or the partner's for a bridged PUSH.
- `p_fifo_ptr`, `p_fifo_head`: the pointers agree with the count, and the head that LOAD and the host see is the oldest entry.
- `p_rd_data`: the read multiplexer returns the addressed register for all 128 addresses: CTRL, STATUS (every flag, with the breakpoint bit), MARK, PIN_*, COUNTER, D_CFG with its status bits, D_FIFO, ROW_SEL, ROW_DATA, FIRED, FAULT_INFO, BP_*, ID and sizes, and 0 elsewhere. The expected values follow `model.reg_read`.
- `p_rd_latch`: the word is captured at `rd_load` and held. `p_rx_open`, `p_rx_read`: while a FIFO byte is being clocked out it stays the head, so the byte popped at the end is the byte the host got.
- `p_spi_wires`, `p_stream`: the proved decoder sits on the core's SPI pins, and the stream ports are exactly ROW_DATA and the FIFOs.

| Core | Check with the new properties | Result (local) |
|---|---|---|
| small, small-lean-latch, small-feat-lean | BMC 6 + k-induction 4 | PASS, PROVED |
| fit-default (candidate) | BMC 5 | PASS (14 min) |
| feat-lean (candidate) | BMC 5 | PASS (20 min) |
| spec, mid, big | BMC 5 | not run since these properties were added (CI) |

Controls: `formal/mutants_host.tsv` and one swap of MOSI and SCK in the core text (`run.sh host-mutants`), 13/13 killed by the named property on small-feat-lean at `MUT_DEPTH=3`. In the unit controls only the named property is left in, so nothing else can take the credit.

**ROW_DATA reads.** `row_readback` is on only in the small builds. On every other build, both candidates included, a ROW_DATA read returns 0 and still advances the pointer. `model.py` returns the stored word, so the model and those builds differ there. This is a known build option (notes/QUESTIONS-D.md), not a new bug.

## Mutants on the real core

Each control in `formal/mutants.tsv` injects one fault (`yosys mutate`) at the wire behind a probe. It must be caught by the property it names.

- Local, Config.Small, MUT_DEPTH 6: `enable_flip` was killed by `p_enabled`, `fire_lost` by `p_fire`, and `tx_count` by `p_ch_fifo`. All 3 of 3 were caught by the named property.
- CI: every control runs as a mutant job against `full` (the real `src/petrichip_core.v`) and against `tiny`. Results are in the `mutant-full-*` artifacts.

## A missing probe now fails

Before 23 Dec, a real-core job whose probes were missing printed "SKIPPED: probes not mapped" and still passed. That was a false green: 28 of the 30 probes were missing.

Now `run.sh small|full|mid|big|preset|mutant|mutants|feat-mutants|latch-mutants|sample` exits with code 4 and prints "FAIL: probes not mapped" if any probe wire is missing. `SKIP_UNMAPPED` has been removed.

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

## Start-high option (SPEC 1.5 item 6)

`p_start`, `p_start_quiet`, `p_pins` and `p_pin_port` check it; controls `start_stuck` and `start_pad` are killed. The first version assumed that every bounded run starts just out of reset, which made the full-size runs weaker than the rest of this note says. An independent review found it. Now a run may start on any clock. Control: `DEPTH=3 DEFS=-DPETRI_START_CTRL formal/run.sh preset small-feat-lean` must FAIL on `p_start_ctrl` (it does; with the old assumption it passes).

## Not covered (honest list)

- **One end-to-end SPI-to-register proof.** Framing is proved on the decoder and register effects on the core with the decoder's state free. The two meet at the decoder's ports (`p_spi_wires`, `p_stream`); no single run goes from SCK edges to a register.
- **SPI electrical timing.** SCK, CS_N and MOSI are values sampled once per clock. Metastability, and MISO delay through the pad, are not modelled.
- **Latch timing.** The latch model is at clock granularity. Glitches on G and setup/hold around the pulse are not covered here, and the layout tool's timing run skips them too ("unclocked register/latch pins"). `ci/latch_timing.py` checks them on the finished layout's delays. feat-safe (run 51422966735, without the start-high option): all 5,264 latches pass at all three corners. Worst margins, slow corner: decode 14.8 ns before the pulse, pulse width 18.3 ns over the minimum, data 34.5 ns before the close. Controls fail: `--lead 0`, `--period 4`, a data input wired to a gate net.
- **The fit-stretch, fit-safe and feat presets** are not run at full size. They are the same generator with different sizes or the full pin rule, all covered by the small proofs above. feat-safe passed the depth-5 bounded check on 24 Dec 2026, start-high option included.
- **The reset synchroniser.** The properties see `rst_s2`. The pin synchroniser is checked (`p_sync`, `p_areset`).
- **Unbounded proofs at full size.** The candidates, spec, mid and big are bounded (depth 5).
