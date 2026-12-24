# PetriChip blind round, second part: invented protocols

**Status: SEALED** by the push of this file to the public PetriChip repository on
24 Dec 2026, before the draw and before any verdict of the first part. The owner
approved the candidates, the direction, the model, the prediction, the seal and
the start that day. This file does not change from here on. What happens later
goes in DEVIATIONS.md and RESULTS.md.

The first part's rules (`../PREREG.md`) apply wherever this file does not say
otherwise.

## Question

Can an agent that has never seen PetriChip make it speak a protocol that no
published standard describes? A published protocol may be in a model's training
data. An invented one is only on the task sheet.

## The tasks

An earlier round on the owner's other chip, Chronium, had 36 protocols invented
for it. Their hashes were pushed on 15 Dec 2026. Each has a one-page spec, an encoder and two
strict decoders. Two sessions wrote the decoders apart, the second from the
spec alone. A reviewer marked all 36 as new.

- **The candidates are all 36**, as the first part's rules say.
- **Thirty are public. Six are not.** That round's own draw held six back
  (`f01a f06b f10a f14a f16b f18a`). Only their SHA-256 values are published.
  On 24 Dec the kept files were checked against those values, and all matched.
- **Direction.** Every drawn protocol is a send task, as in the first part. The
  earlier round gave about half of them to receivers.
- The spec, encoder and decoders are used byte for byte. `pub/SHA256SUMS` and
  `pub/SOURCE.txt` name the files and the commit.
- The task sheet is that round's send sheet, changed only by `tasks.py`. Every
  changed line is in `tasks/CHANGES.txt`. The spec is never changed.

## The draw

A drand quicknet beacon picks 10, after the seal.

- The round is **35103412**, published on 24 Dec 2026 at 12:00 UTC. If the seal is
  pushed later than that, the round moves by whole hours (1,200 rounds each).
- With `B` its randomness in hex, the candidates are sorted by
  `sha256("B:petri-invented:<id>")`. The first 10 are drawn (`draw.py`).
- They run in that order. All 10 are attempted, and none is replaced.
- Two drand relays must return the same value.

## What this round can and cannot show

- **The programmers cannot know these protocols from a standard.** They have no
  network, and the sheet holds the whole spec.
- **The protocols are older than the chip.** Thirty were published on 15 Dec
  2026. PetriChip's first commit is from 23 Dec. So its designers could have read
  them, and the six kept ones were on the same computer. On 24 Dec we searched the
  chip's source, tools, notes, manual and `nets/` for all 36 ids and names and
  found none. The first part's claim that the pool is not unseen by the
  project holds here too.
- **No net was tried.** While preparing this round nobody wrote or ran a
  PetriChip net for any candidate. The harness was tested with recorded signals
  and with a practice protocol made for that.
- **Ten is a small number.** One more pass moves the score by ten points. The
  result is given as a count, not as a rate.
- **It is not a fair race with Chronium.** There, Claude passed 27 of 30. On the
  15 send tasks it passed all 15. Those were other tasks, partly receive tasks.
- **Claude invented the protocols, and Claude programs them.** The specs may
  suit it.
- **Everything runs in simulation.**

## Frozen before the seal

| Item | Value |
|---|---|
| Chip, model, assembler, checker, manual | the first part's, by the hashes in `../PREREG.md` |
| First part's harness | unchanged; `python3 blind/manifest.py --check` must report 0 changed |
| This part's harness, sheets and hidden tests | `MANIFEST.sha256` in this folder: SHA-256 of every file |
| Programmer model | `claude-opus-5-5`, as in the first part |

If the first part finds a fault in the chip or the tools, this part still uses
the frozen ones.

## Who does what

As in the first part. A programmer gets TASK.md, the manual, the assembler, the
model, the checker, the bench and the runner. It never sees the encoder, the
decoders, the net library, other hand-ins or the earlier round's hand-ins. The
reviewer gets the hand-ins, sheets, audits and these rules. It works before the
seed is known.

Most of the hidden tests are public, so the sandbox must keep them out. Sessions have no
network and cannot read the home directory outside their own folder. The audit
checks every file each session opened, in the first transcript and in any
"Continue." one.

## The hand-in

As in the first part: one hand-in, one session, one "Continue." after an
infrastructure error. The wires are pins 0 to 3.

**Host rule.** The first part's, unchanged: at most ceil(payload bits / 8) + 4
words per message and 4 in `finish()`, and only FIFO bytes and counter reloads
after setup. Payload bits are counted as the spec counts them.

## Judging

A protocol passes only if all of these hold:

1. **Model.** Both decoders return exactly the messages and report no error. The
   capture runs from the clock `setup()` returns to 100,000 clocks after
   `finish()`.
2. **Limits.** The host rule holds, within 16,000,000 clocks.
3. **RTL.** The same hand-in runs on the frozen core over SPI. Both decoders
   accept the RTL's own trace, and the pins equal the model's on every clock.
4. **Review and audit.** No host help and no breach.

The first part's sigrok-cli step has no counterpart, because sigrok has no
decoder for these protocols. The second decoder stands in its place.

The decoders apply each spec's receiving windows. Some are wider than the
sender's tolerance, so a signal a little off its rate can pass. The earlier
round judged the same way.

The other grades are the first part's: pass with host help, partial, does not
fit, fail, breach. `pncheck` is reported apart.

**Seed.** The messages come from `random.Random("<id>-petri:<beacon>")`. That
beacon is a second drand round, **35132212**, published on 25 Dec 2026 at 12:00
UTC. The first part uses the same round. Before it, every hand-in, audit and
review of this part is committed and their hashes are pushed. If the push is
late, the round moves by whole days (28,800 rounds each).

## Controls

Before the seal, on every candidate present: good signals must pass and broken
ones must fail. On 24 Dec 2026, for all 36 and the practice protocol, 223 good
signals passed and 433 broken ones failed, with no wrong verdict. Randomly
damaged copies can still be valid signals: 403 of 444 were rejected
(`results/dryrun/selfcheck.txt`).

On every pass: the three corrupted captures must each fail, and each plain delay
is moved 25% both ways, as in the first part. No verdict changes because of a
control.

## Prediction

Written before the draw, and before any verdict of the first part.

**4 of 10 pass, range 1 to 7.** Reasons for fewer than the first part's
53%:

- 31 of the 36 specs mention a checksum, CRC, parity or weighted sum.
  PetriChip has no CRC unit and no arithmetic beyond small counters. The host may
  not compute it.
- A spec read for the first time leaves room for misreading, and there is one try.

Reasons for more:

- Every protocol has one to four wires, and only the sender drives them.
- On Chronium every send task passed.

Predicted breaches: 0.

## What is published

As in the first part, whatever the result. If any of the six held-back protocols
is drawn, its files are published at the end. Those not drawn stay private, and
the published harness leaves them out.
