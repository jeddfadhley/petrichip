# Protocols invented after the freeze: pre-registration

This file was pushed to branch `invented` before any declared session
started. That push is the seal. Any later change goes in
[INVENTED-DEVIATIONS.md](INVENTED-DEVIATIONS.md), never into this file.

## The question

Can a programmer who has only the manual write working Chronium firmware for
a wire protocol that did not exist when the chip was frozen?

Earlier rounds used published protocols. A published protocol may sit in a
model's training data, together with code for similar chips. This round
removes that help. The protocols are invented after the chip's lock commit
(`05ab6850`, rtl and model frozen) by sessions that never see Chronium.

The design is **time-segmented held-out tasks**, as in LiveCodeBench. The
tasks are made after the thing under test is fixed. Their hashes are
published before any programmer starts. More tasks are made than are used,
and a public random draw picks the ones that enter. The rest stay private
as a held-out reserve.

## Overview

| Phase | What happens | Who |
|---|---|---|
| P1 | 18 inventor sessions, one per family, each invent two protocols: 36 candidates | Claude |
| P2 | One reviewer checks every spec for novelty | Claude |
| P3 | One session per family writes a second decoder from the spec alone | Claude |
| P4 | The two decoders must agree on every test signal | script |
| P5 | One repair per protocol that disagrees, else it is dropped | Claude, script |
| P6 | SHA-256 of every eligible protocol is pushed | script |
| P7 | A drand beacon draws up to 30 protocols and their directions | script |
| P8 | Each entered protocol is programmed by one Claude and one GPT session | Claude, GPT |
| P9 | One reviewer reads every hand-in for host help and breaches | Claude |
| P10 | A second beacon sets the seed; model judging, controls, then the RTL on CI | script, CI |

One script runs every phase in order: `stranger/invented_driver.py`. Each
phase writes a marker, so a crash resumes at the phase it reached.

## Families

The families are declared in
[invented/families.txt](invented/families.txt). There are 18. Each names a
mechanism and excludes the published protocols closest to it. Examples are
pulse position with more than two positions, a stuffing rule of the
inventor's own, ratio coding and an error-correcting code on the wire.

Each family gives two protocols, `<family>a` and `<family>b`. The inventor
makes them as different from each other as the family allows.

## The envelope

Every protocol fits the same envelope,
[invented/kit/ENVELOPE.md](invented/kit/ENVELOPE.md). In short:

| Limit | Value |
|---|---|
| Wires | 1 to 4, push-pull, sender to receiver only |
| Sampling | 50 MHz; no wire changes twice within 500 ns |
| Sender timing | every duration off by `RATE_TOL` (at least 2 %), plus at least 40 ns jitter per edge |
| Cross-wire margins | at least 200 ns |
| Message | an exact JSON form, at most 128 payload bits |
| Test signal | 8 to 16 messages in at most 4,000,000 samples |
| Spec | `SPEC.md`, at most 90 lines, fixed headings |

The protocols are listen-only or send-only. No protocol needs the receiver
to answer, as in every earlier round.

## Roles and sandboxes

Every session runs headless. Claude sessions run `claude -p` with model
`claude-opus-5-5`. They run in the macOS sandbox, with reads denied outside
their own folder and the tools Read, Write, Edit, Glob, Grep and Bash. GPT
sessions run Codex CLI with `gpt-6.3-astra` at effort high. They run in a
Docker container whose only network route is a proxy that admits the OpenAI
API alone. Every session's transcript is kept.

| Role | Sees | Writes | Time limit |
|---|---|---|---|
| Inventor | the envelope, families, the kit (templates, selftest) | `SPEC.md`, `ref.py` (encoder, decoder, broken signals) per protocol | 2 h |
| Novelty reviewer | every spec, the families, the envelope | one verdict per protocol | 1 h |
| Second decoder | one family's two `SPEC.md` files and the decoder template | `dec2.py` per protocol | 1 h |
| Repair | its own inventor session, resumed, plus the disagreement report | a new `SPEC.md` and `ref.py` | 1 h |
| Programmer | the manual (`docs/`), the model, the assembler, the runner for its direction, `TASK.md` | `handin.py` and its programs | 3 h |
| Hand-in reviewer | every hand-in, task sheet and audit, this file | `review.md` | 1 h |

No session sees Chronium's firmware except the programmers, who see the
manual and tools only. No programmer sees `ref.py`, `dec2.py`, the other
vendor's work or any earlier round.

A harness fault is a session that stops for a reason outside its own work:
an API error, a crash or a lost container. The driver resumes it with
"Continue." up to twice and logs each resume. Nothing else is resumed.

## Agreement and repair

The inventor's `ref.py` holds an encoder and a decoder. The second session
writes another decoder from the spec alone. `stranger/invented/kit/invcommon.py`
then builds the test signals for three seeds:

- valid captures at random timing, at every declared timing corner, and at
  nominal timing scaled inside the tolerance;
- the inventor's broken signals (at least three);
- damaged copies: a dropped pulse, a stretched or extra pulse, a cut, a
  rate outside the tolerance, two wires swapped.

The protocol enters the pool when all of these hold:

1. Both decoders return the exact messages for every valid capture.
2. Neither decoder accepts any broken signal with the true messages.
3. On every damaged copy, the two decoders agree on accept or reject, and
   on the messages if both accept.
4. Both decoders return no messages for an idle line.

A protocol that fails gets one repair. The inventor session is resumed with
the list of failing cases. A fresh session then writes a new second decoder
from the new spec. If it still fails, the protocol is dropped. Dropped
protocols and the reason are published.

A protocol that fails its own selftest after P1 or after its repair is
dropped.

## Novelty

The novelty reviewer marks each protocol NOVEL or NEAR-COPY. A near-copy is
a published protocol, or one with only its constants changed. A NEAR-COPY
is dropped, without repair. The verdicts for entered protocols are
published.

## The seal and the draw

P6 pushes the SHA-256 of every eligible protocol's files and its id. It
does not publish the files. P7 then uses the drand quicknet round published
at the first multiple of 5 minutes that is at least 10 minutes after that
push. Two relays must return the same value.

With `B` the beacon value:

- **Entry.** Eligible ids are sorted by `sha256("B:enter:<id>")`. The first
  30 enter. If 30 or fewer are eligible, all enter.
- **Reserve.** The rest are the held-out reserve. Their files leave the
  repository and are kept privately. Their hashes stay published. They are
  not used in this round.
- **Direction.** Entered ids are sorted by `sha256("B:direction:<id>")`.
  They are assigned send, receive, send, and so on in that order.
- **Programmers.** Every entered protocol is programmed twice, once by a
  Claude session and once by a GPT session. Half of the programmer sessions
  are therefore Claude and half GPT, and both vendors face the same tasks.

The draw, the entered protocols, their task sheets and the hashes of those
sheets are pushed before any programmer starts.

## The task

Each programmer gets one `TASK.md`
([send](invented/task_template_tx.md), [receive](invented/task_template_rx.md)).
It holds the protocol's `SPEC.md` and the direction's contract.

| | Send | Receive |
|---|---|---|
| Wires | wire k is chip pin k (`uio[k]`) | wire k is `ui_in[k]` |
| Host gives | each message, through the TX FIFO | nothing but the signal |
| Host rule | at most ceil(payload bits / 8) + 4 register writes per message, no pin-register writes | reads at most 4W + 64, writes at most W + 16, no direct pin reads |
| Success | the capture decodes to the exact messages | `receive()` returns the exact messages |

The host rules are the ones from the earlier send and receive rounds. W is
the sum over the messages of ceil(payload bits / 8) + 4. The send capture
runs from the end of `setup()` to 100,000 clocks after the last message.

Programmers are blind. Their first hand-in counts. There are no retries,
and no one tells them whether they passed.

## Judging

P10 waits for the drand round at the first multiple of 15 minutes that is at
least 30 minutes after the hand-ins and the review are pushed. That value is
the seed. A protocol's two hand-ins get the same seed: `random.Random("<id>-inv:<seed>")`.

The verdict comes from `stranger/invented/invjudge.py` on the Python model:

- **Send.** The seed picks the messages. Both decoders must return exactly
  those messages from the capture. The host rule must hold.
- **Receive.** The seed picks the messages, the timing corner and the
  jitter. The inventor's encoder makes the signal. Both decoders must
  accept that signal, or the run is **no valid test**, a harness fault.
  The hand-in must return exactly the messages, within the host rule. For
  receive, the run at each declared corner is also reported, outside the
  verdict.

The push of the model verdicts starts the RTL rerun in
`.github/workflows/invented.yaml`. Each hand-in runs on the RTL under
Verilator, every host access over SPI, with the model clocked alongside and
compared on every clock (`test/test_wire_rtl.py`). `src/` and the model
must equal the lock commit.

| Grade | Meaning |
|---|---|
| pass | passes on the model and on the RTL, the two in lockstep |
| pass with host help | a pass where the reviewer finds the host doing the protocol's work |
| fail | anything else, including no hand-in, a crash or a time-out |
| no valid test | the judge's own signal failed a decoder; reported apart |
| void | a sandbox breach found in the audit or by the reviewer |

A model pass with an RTL fail, or the two out of lockstep, is a chip or
model finding. It is reported first.

## Controls

The controls run on the judged seed. Every one must be rejected.

| Control | Count | Must |
|---|---|---|
| Each entered protocol's broken signals | 3 or more each | fail both decoders |
| 12 damaged copies of each passing send capture | 12 per pass | fail |
| Each passing send capture against another seed's messages | 1 per pass | fail |
| The agreement phase's broken and damaged signals | as in P4 | as in P4 |

Their counts are published in `results-invented/controls.txt`. A control
that is accepted is reported with its case. It does not change any verdict.

## What is published

- Every spec, encoder, decoder and hand-in of the entered protocols, with
  every transcript and audit.
- The hashes of the reserve.
- The dropped protocols and why.
- Per protocol, the Claude and the GPT grade side by side.
- **A shared-failure table.** It lists every protocol that both vendors
  failed. A shared failure is treated as a defect of the manual or the spec
  until shown otherwise. Independent versions fail together more often than
  chance predicts (Knight and Leveson, 1986), so a shared failure says more
  about the common input than about either programmer.
- The deviations log, per phase.

## Predictions

| Quantity | Prediction | Range |
|---|---|---|
| Eligible after P5 (of 36) | 32 | 26 to 36 |
| Entered | 30 | 26 to 30 |
| Claude passes (of 30) | 21 | 14 to 27 |
| GPT passes (of 30) | 19 | 12 to 27 |
| Shared failures | 4 | 0 to 9 |
| Controls rejected | all | all but 1 |
| RTL against the model | identical in every run | no exception |

The send rounds so far passed at high rates on published protocols.
Invented protocols should be harder, because a spec can be unclear and no
reference code exists anywhere.

## Usage and schedule

| Item | Count |
|---|---|
| Claude sessions | 18 inventors, 1 novelty, 18 second decoders, up to 12 repair sessions, 30 programmers, 1 reviewer: about 70 |
| GPT sessions | 30 programmers |
| At once | at most 2 sessions; no new launch while the load average is above 12 |
| Wall time | about 10 hours, mostly programmers |

The round starts on 15 December 2026 and should finish the same day.
Nothing in it needs the owner on 16 December.

## Running the hand-ins elsewhere

Every hand-in folder, `stranger/<id>-inv-<vendor>/`, holds `handin.py`, its
programs and an `attempt.py`. `attempt.py` exposes `scenario(bench, rng)`
over any bench with the host interface (`sw/pemu/hostapi.py`) and judges
the capture itself. A board harness can run every hand-in through that one
function.

## Limits

- Simulation only. The chip on the board is not used.
- Claude invents every protocol. GPT programmers face specs written by
  another vendor's model, which may favour Claude.
- One inventor per family. Two protocols from one session may share habits.
- The same organiser wrote the harness, the kit and the controls.
- No protocol needs a reply from the receiver.

## Dry run

A one-family dry run (family `x00`, off record) ran every phase end to end
before the seal. Its files are in `stranger/inv-dryrun/`,
`stranger/results-invented-dryrun/` and `stranger/*-invdry-*/`. It is not
part of the result.
