# PetriChip blind round: the rules

**Status: SEALED** by the commit that adds this file to the public repository,
on 24 Dec 2026, before any programmer session. The owner approved the scope, the
programmer model, the prediction and the invented part on 23 Dec, and the seal
and the start on 24 Dec. This file does not change from here on. What happens
after that goes in DEVIATIONS.md and RESULTS.md.

## Question

Can an agent that has never seen PetriChip make it speak a protocol, using
only the manual and a one-page task sheet? It gets one hand-in. A test it
never sees judges the result.

## The tasks

The tasks are the 68 task sheets and hidden tests of an earlier round, run on
the owner's other chip, Chronium ("Round 5"). They cover all 68 sigrok
decoders that read logic signals directly, at libsigrokdecode commit
`71f451443029322d57376214c330b518efd84f88`.

- The hidden tests are used byte for byte. Their SHA-256 values were pushed on
  10 Dec 2026, before PetriChip existed.
- The task sheets change only by a script that swaps the chip's name and
  chip-specific terms. Every changed line is published in tasks/CHANGES.txt.
- Four sheets (`pjdl`, `signature`, `graycode`, `ir_irmp`) speak of the level
  pins 8-14 have after reset. They now say what is true here: low by default,
  high if the hand-in's setup() asks with `reset(start_high=True)`.
- All 68 are attempted. There is no draw and no selection. A protocol that
  needs more pins than the chip has stays in the count.

## What this round can and cannot show

- **It compares two chips on one exam.** Chronium's score was 65 of 68.
- **The pool is not unseen by the project.** The task list was public before
  PetriChip was designed. The programmers have never seen the chip, but its
  designers knew this list existed.
- **Some protocols are already in PetriChip's library or manual.** The table
  below names them. The headline gives the count with and without them.
- **The programmers may know the protocols.** They are published standards.
- **The chip was changed after we saw the tests.** Preparing this round showed
  that the `spi` and `wiegand` tests need lines that are high from the first
  clock. PetriChip's pins 8-14 always started low, so neither could pass. On
  23 Dec 2026 an option was added: `ui_in[7]` held high through reset starts
  those pins high. The tests did not change. The chip did, because of them, and
  the manual now describes the option (section 5.3).
- **Chronium has an equivalent option and failed the same two.** In Round 5 the
  option reached the model but not the RTL run. Here both judges apply it, the
  RTL at its real pads. A labelled rerun on 21 Dec 2026 gave Chronium's RTL the
  option too, and both hand-ins passed. Its score stays 65 of 68.
- **The option removes one known obstacle.** It does not show that either
  protocol passes. No net was run against either test while preparing this
  round. Both stay in the count.
- **Everything runs in simulation.** No result here comes from a real chip or
  a board.

| Decoder | Where PetriChip already has a net for it |
|---|---|
| uart, spi, i2c | the manual's worked examples |
| rgb_led_ws281x, onewire_link (reset only), ieee488 (talker) | the net library, which the programmers do not get |

The other 62 have none. Checked on 24 Dec 2026 by searching the manual and every
file in `nets/` for all 68 decoder names, and reading the net list.

## Frozen before the seal

| Item | Value |
|---|---|
| Chip preset | `feat-safe`, with the start-high option. Its layout met 50 MHz and passed precheck and the gate-level tests on 24 Dec 2026 |
| Core, SHA-256 | `6251701ca0c71de97fd7619b80dbd3a01dd7a35b7ec6cd73a3b4e95b41807b6a` |
| Model, assembler and checker, commit | `a9231de177674992695a76b48e106c0d98fa873f` in the public repository |
| Manual, SHA-256 | `05c01a96a590b97db3afe1724fdb73522cebd198c1ca3a0576cd2bd7e54d481f` |
| Harness, tasks and hidden tests | SHA-256 of every file, in `blind/MANIFEST.sha256`, published with this file |
| Programmer model | `claude-opus-5-5`, the model Round 5 used |

No chip, model, assembler or manual change is allowed between the seal and the
last verdict. A fault found in one of them is published and counted as it fell.

## Who does what

| Role | Gets | Never sees |
|---|---|---|
| Programmer, one fresh session per protocol | TASK.md, the manual, the assembler, model, checker and bench, the runner | the hidden test, the decoder, the net library, other hand-ins, Round 5's hand-ins |
| Reviewer, one fresh session | every hand-in, the audits, these rules | the seed and the verdicts |
| Organiser (the harness) | everything | - |

Sessions have no network, no human help and no memory of the project. At most
8 run at once, and no new one starts after an infrastructure error until its
cause is gone. Tools are Read, Write, Edit, Glob, Grep and Bash.

The hidden tests are public, so the sandbox must keep them out. The audit
checks every file each session opened.

## The hand-in

The programmer writes `handin.py`, its `.pn` nets and `NOTES.md`. What is in the
folder when the session ends is judged. There is no second try.

One "Continue." is allowed after an infrastructure error, such as an API error
or a crash. Each one is published.

**Host rule, as in Round 5.** For each message the host may write at most
ceil(payload bits / 8) + 4 words. `finish()` may write 4.

- The host passes the message's fields. Line coding, bit timing and checksums
  are the net's job.
- After setup the host may write only two things: bytes into the transmit
  FIFOs, and the counter reload registers. One byte counts as one word.
- So the host may not touch pins, rows, tokens, channel settings or the run
  control. A host that moves tokens would be stepping the net by hand. This is
  stricter than Round 5, which let the host set flags and the run control.
- Reads are free.
- Work done on the host makes the grade "pass with host help". That is not
  counted as a pass.

## Judging

A protocol passes only if all of these hold:

1. **Model.** The unmodified decoder shows the exact messages, with no warning
   or error.
2. **sigrok-cli.** The real tool gives the same verdict on the same trace.
3. **Limits.** The hidden test's timing limits and the host rule hold.
4. **RTL.** The same hand-in runs on the frozen core, with every host access
   over SPI. The decoder accepts the RTL's own trace, and the pins equal the
   model's on every clock.
5. **Review and audit.** No host help and no breach.

Anything less is published with its grade: pass with host help, partial, does
not fit, fail or breach.

**Safety check, reported apart.** `pncheck` runs on every hand-in. Its result
does not change a grade.

**Seed.** The messages come from a drand quicknet beacon published after every
hand-in, audit and review is committed. The seed
word is `<decoder>-petri:<beacon>`, so the messages differ from Round 5's.
The round is fixed now: drand quicknet round 35132212, 25 Dec 2026 12:00 UTC.
Before it, every hand-in, audit and review is committed, and a file with their
SHA-256 values is pushed to the public repository. If that push comes later, the
round moves by whole days (28,800 rounds each) to the first one after the push.

## Controls

- A wrong net, an idle chip and a broken host rule must each FAIL, before the
  seal.
- On every pass, three corrupted captures must each FAIL.
- On every pass, each delay written as a plain number is moved 25% up and 25%
  down, and judged again. The report lists every delay that passes both ways,
  with the reason. No verdict changes because of a control.

## Prediction

Written before any programmer session, and approved by the owner on 23 Dec 2026.

**36 of 68 pass, range 26 to 46.** `spi` and `wiegand` are among the losses.

Note added before the seal: this prediction was made before the start-high
option existed, when `spi` and `wiegand` could not pass. The option removes that
reason. The prediction is kept as written, its sentence on those two included.

Reasons to expect fewer passes than Chronium:

- The chip has no CRC unit and no arithmetic beyond small counters.
- It holds 32 places and 40 rows, so long state machines may not fit.
- Data moves a byte at a time through a FIFO four bytes deep.

Reasons to expect passes: many of the 68 are short pulse codes or shift
registers, which suit timed rows and byte channels.

Predicted breaches: 0.

## What is published

At the seal: these rules and the manifest. The manifest fixes the harness, the
sheets, the hidden tests and the manual by hash. The files themselves are
published with the results.

At the end: everything, whatever the result: these rules, the changed task-sheet lines,
every hand-in, transcript, audit and review, every judge's verdict, the
controls, and the tokens and cost per session. Local paths and personal details
are replaced in the transcripts. Nothing is rerun because of its result.

A harness fault may be fixed and rerun once, with a label. The first result
stays in the table.

## Second part: invented protocols

This part runs only if time allows. A published protocol may be in a model's training data.
An invented one is not. The same earlier project made 36 invented protocols,
with specs and paired decoders. None has been tried on PetriChip. A beacon
draws 10 of them, under the same rules, with its own seal.
