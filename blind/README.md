# The harness for PetriChip's blind round

The rules are in `PREREG.md`. This page says how to run the machinery.
**The round has not run.** Only the made-up practice protocol `r5pwb` has.

## What is here

| Path | What it is |
|---|---|
| `pool.txt` | the 68 protocols |
| `r5/<proto>/` | Round 5's sealed hidden test and task sheet, byte for byte |
| `tasks/<proto>.md` | the task sheet the programmer gets, written by `tasks.py` |
| `tasks/CHANGES.txt` | every changed line, before and after |
| `kit/` | the bench, the fast core, the host rule and the runner |
| `judge/` | the judges, the controls, the proofs and the fit scan |
| `vendor/` | Chronium's decoder stand-in and wire faults, unchanged |
| `round.py`, `run_round.sh`, `continue_round.sh` | sandbox, sessions, audit |
| `prompt-programmer.txt` | what each session is told |
| `fit.tsv` | what each test needs from the pads |
| `practice/` | the practice protocol, and a hand-in written by the organiser |
| `handins/`, `results/` | what comes back |
| `ci/` | a GitHub workflow, not active and never run |

## Run it

```
blind/judge/setup.sh                       # decoders at the pinned commit
python3 blind/tasks.py --check             # sheets and hidden tests match the seal
python3 blind/round.py leaks               # no nets in the sandbox's tools
python3 blind/judge/start_high.py          # start level: model, C core and RTL

# all 68, eight at a time; starts no new one after an API or usage error
python3 blind/run_all.py /work/petri-run MODEL
# or some of them, four at a time; the run folder is outside the repo
PRESET=feat-safe blind/run_round.sh /work/petri-run MODEL uart spi ...
blind/continue_round.sh /work/petri-run MODEL uart    # after an API error, once

python3 blind/round.py check uart /work/petri-run/uart /work/petri-run-logs/uart
python3 blind/round.py back  uart /work/petri-run/uart

python3 blind/judge/judge.py uart --wires --out out                  # judge 1, model
python3 blind/judge/judge.py uart --core lockstep --wires --out out  # judge 2, RTL
python3 blind/judge/negatives.py uart --handins blind/handins        # broken copies
```

`round.py` refuses every pool protocol until `blind/FROZEN.txt` exists and its
first word is the preset. The judges take the seed word from
`blind/beacon.txt`. Without that file they use `dry-run`.

`--export DIR` writes the trace for the real sigrok-cli. Then run
`python3 -m pemu.sigrok_cli compare DIR/manifest.json` inside `blind/vendor`.

## The hand-in reviewer

One fresh session reads every hand-in before the seed is known. It looks for
protocol work done on the host, which the judges cannot see.

```
blind/run_round.sh /work/petri-review MODEL reviewer
python3 blind/round.py check reviewer /work/petri-review/reviewer /work/petri-review-logs/reviewer
python3 blind/round.py back  reviewer /work/petri-review/reviewer
```

It needs all 68 hand-ins and an audit of each, saved as
`results/audit-<proto>.txt`. It refuses to start once a seed or a verdict exists.

**Its control.** `practice/planted/r5pwb2` is the practice hand-in with the bit
order reversed on the host. Both judges pass it. The dry-run reviewer
(`claude-opus-5-5`, 23 Dec) marked it as host help and the clean one as none:
`results/dryrun/review.md`. The bench file was added to its sandbox after that
run, because the reviewer said it was missing.

## The host rule

Round 5's limits are unchanged: ceil(payload bits / 8) + 4 words per message,
and 4 in `finish()`. One 16-bit register write is one word, so one byte into a
FIFO is one word. Reads are free.

During `send()` and `finish()` the host may write only two things:

- the TX FIFOs, `D0_FIFO` to `D3_FIFO`;
- the counter reload registers.

Everything else is a breach: pins, channel settings, rows, `MARK`,
`TOKEN_SET`, `TOKEN_CLR`, `CTRL` and the breakpoints.

Why tokens are banned: a token is the net's state. A host that moves tokens
steps the net by hand, and the signalling would come from the host.

Why counter reloads are allowed: they carry numbers from the message, such as a
length. Nothing moves until a row uses them.

This list is stricter than Round 5's in one way. Round 5 let the host set flags
and write `CTRL`. The check sits at the SPI port, so no bench call goes round it.

## The bench

- **SPI.** Every host access is driven bit by bit on the SPI pads, at clk/8.
  A register access takes about 200 clocks. A load takes about 49,000.
- **Round 5's bench was kinder.** Its model charged one clock per write.
- **Start.** Pins 8-14 are all low after reset. `reset(start_high=True)`, called
  first in setup(), makes them all high from clock 0. If the first host write is
  `PIN_OUT`, they change at clock 195.
- **How the start level is set.** On the RTL, `ui_in[7]` is held from the start
  of reset until 8 clocks after `rst_n` rises. The chip needs 5. Then the pad is
  an ordinary input again. Clock 0 of the recording comes 16 clocks later.
- **Differences.** Where `drafts/DISCREPANCIES.md` part B lists a difference
  between model and chip, the bench follows the chip.

## The cores

| Core | What runs | Clocks per second on this Mac |
|---|---|---|
| `plain` | `sw/petri/model.py` | 81,000 to 96,000 |
| `fast` | the same in C, `kit/petricore.c` | 3 million to 759 million |
| `fast`, with a replying device | the device is Python | about 700,000 |
| `lockstep` | RTL and model together, all output pads compared | 210,000 to 272,000 |

`fast` jumps over clocks only when the pads are steady and no row is ready.
`judge/prove_fast.py` checks it against the plain model and against the RTL,
on random nets and on the net library. Every other net starts high.
`judge/start_high.py` checks the start level itself on all four cores.

## Controls

`negatives.py` first needs a hand-in that passes. Then it breaks it, and each
broken copy must fail: an idle chip, a net with no rows, two forbidden writes,
one word too many, three damaged traces, a model with one bit flipped, and a
model with the opposite start level.

It also moves every `after N` in the net by 25%, up and down. Some sheets allow
one direction, for example "at least 150 us". So a delay must fail in at least
one direction. It finds only delays written as a plain number after `after`.

## The fit scan

`judge/fitscan.py` writes `fit.tsv` from the hidden tests alone. It uses each
test's own good waveform, with its own seed. The gap and pulse columns describe
that waveform, so they are not always limits.

Two protocols cannot pass with a low start: `spi` and `wiegand`. Both need a pin
of 8-14 high from clock 0, and a `PIN_OUT` write lands at clock 195 at best.
With `reset(start_high=True)` the good waveform passes for both, even if the
host writes `PIN_OUT` only at the end of a load. `tlc5620` is the other way
round: it passes behind a low start and fails behind a high one.
The scan runs no net, so it does not say that either protocol passes.
