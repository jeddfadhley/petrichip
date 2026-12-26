# Did the checker catch real mistakes in the blind round?

This is an extra. It was done after the grades and changes none of them.

In the blind round an agent wrote a net for each of 78 protocols. All 78 agents ran
`pncheck`. We went back through the 78 public transcripts and asked one thing: when
`pncheck` printed a safety FAIL on an agent's own draft, would the chip really have
reached that fault?

**Answer: once in 8.** In `em4305` the fault was real, and the checker showed it before
the agent had run any simulation. In the other seven sessions the 1-safety FAIL was a
false alarm.

## Counts

| what `pncheck` printed on a net of the agent's own | sessions | which |
|---|---|---|
| FAIL 1-safety (a token arrives at a marked place) | 8 | aud can em4305 f02a f08b f11b jitter seven_segment |
| FAIL pin-driver (two rows drive one pin) | 1 | seven_segment |
| FAIL counter-action | 1 | f02a |
| FAIL channel-action | 0 | |
| FAIL mutex | 0 | |
| FAIL deadlock | 1 | em4305 |
| FAIL home (the home marking is not reachable) | 12 | ac97 avr_pdi dali dcf77 dsi em4305 f11b lfast pwm sdcard_sd spdif timing |
| any of these | 18 | |
| only PASS | 60 | all others |

In 9 sessions `pncheck` also ran on an empty file, because the sandbox had refused the
command that should have written the net. It printed "dead marking {}". That is not a
draft, so it is not counted. For 8 of the 60 it is the only FAIL they saw. No FAIL came
from an example net or from a net broken on purpose.

A home FAIL raises no fault flag on the chip, so we did not try to reproduce those. In 8 of
the 12 the default home was a start place that is used once. `pwm`, `spdif` and `timing`
do not return to their start by design. In `lfast` the checker lets the host push
bytes that no frame uses.

## The eight sessions

| session | FAIL | verdict | simulated before the FAIL? | what the agent did | final net in `pncheck` | grade |
|---|---|---|---|---|---|---|
| em4305 | token at NEND | **real** | no | fixed two rows | PASS | pass with host help |
| aud | token at LD | false alarm | no | rewrote the row | PASS | pass |
| can | token at NXD, on its own cut-down copy | false alarm | yes, frames were right | added a join | PASS | pass with host help |
| f02a | token at X1 | false alarm | yes, frames were right | kept the net, said why | FAIL | pass |
| f02a | counter R, on a copy without the CRC rows | **not decided** | yes | kept the net, said why | not finished | pass |
| f08b | token at CK | false alarm | no | added a guard | PASS | pass |
| f11b | token at X | false alarm | no | simulated, then added a guard | PASS | pass |
| jitter | token at TK | false alarm for P = 500, no fault seen for the other periods | no | kept the net, said why | FAIL | partial, for another reason |
| seven_segment | token at B0, and pin SG | false alarm, both | no | added guards and a join | PASS | pass |

The `f02a` copy without the CRC rows also failed 1-safety at X0 to X3. The missing rows are the
ones that empty those places, so that FAIL says nothing about the draft.

## The real one: em4305

The draft let the next queued command start while the end of the last one was still
pending. The agent wrote: "pncheck turned up a real bug where SI can start the next command
while NEND is still pending".

We rebuilt that draft and ran it with the agent's own host file on the 12 messages that the
round's judge used.

- Python model: OVERFLOW at place NEND, first up after clock 1,602,940. The fast model and
  the plain model agree.
- The chip's Verilog: STATUS 0x0005 and FAULT_INFO 0x900c at the end of the run, which is
  OVERFLOW at the same place.
- On the wire: 369 timing errors. The pause between commands is missing.
- Five more draws of 12 messages: the same fault each time.
- The net that was handed in, on the same 12 messages: no fault and no timing errors.

One message alone does not show the fault. Two messages in a row do.

Would the agent have found it without the checker? Probably. It later wrote its own wire
check and ran it on 8 messages. That same test, run on the first draft, reports errors. So
the checker found the fault earlier, before any test existed. We cannot say that the
fault would have been handed in.

The same draft also had a deadlock FAIL. The agent's notes
list it as a second real problem, and also say that it needs the checker's loose timing. By our
search it was a false alarm: with rows that fire at once, no dead marking is reachable.

## Why the others are false alarms

`pncheck` lets every row wait as long as it likes. On the chip a row without `after` fires
on the clock on which it is enabled. In most of these drafts the clash needs such a row to be
late.

`checker2/catches/timed.py` searches the draft again with that one rule added: rows
without `after` fire at once, and the lower slot wins. Waits written with `after` may still
take any time unless the table says otherwise. Pins, bytes and host writes are free. If this
search ends with no fault, no input can cause one.

| draft | states | what else was kept exact | fault left |
|---|---|---|---|
| seven_segment | 514 | nothing | none |
| aud | 60,060 | nothing | none |
| f08b | 3,588 | how full FIFO SND is | none |
| f02a | 12,392 | nothing | none on places; counter R, see below |
| f11b | 15,286 | the bits in D0, pins Z and A | none; one dead marking if N is over 15, which the task rules out |
| can | 170,268 | all waits | none |
| can, cut-down copy | 17,731 | all waits | none |
| jitter, P = 500 | 98,131 | all waits, delays 1 to 249 | none |
| em4305 (control) | 613,450 | nothing | OVERFLOW at NEND, as the model shows |

Each draft also ran on the round's judged messages in the Python model. Only `em4305` raised
a fault flag.

## Not decided

- **f02a, counter R.** Two rows could act on one counter on the same clock. The chip has no
  flag for this. The agent argued that one row waits 5,000 clocks and the other is done after about
  1,100. We saw no clash in 150,000 clocks of the model, but our search with those waits kept
  did not finish.
- **jitter, P = 5,000 to 500,000.** We searched P = 500 only. 72 messages from the round's
  generator raised no fault flag. The net does not send those with P = 10 or 50.

## Limits

- `timed.py` was written for this note. Two things support it. It finds the `em4305` fault.
  And along a model run of each draft (119,000 to 150,000 clocks) it allows every step
  that the model takes.
- We only see drafts that reached `pncheck`. A mistake that an agent fixed before its first
  run is not counted.
- Six more invented protocols are held back and are not part of this count.

## Repeat it

```
python3 checker2/catches/count.py          # the counts
python3 checker2/catches/check.py --rtl    # everything else, one process at a time
```

`rebuild.py` makes the drafts in `checker2/catches/drafts/` from the transcripts, and
`check.py` compares them. `pncheck` gives the same FAIL and the same number of states on
each rebuilt draft as the session printed. We also ran the version of `pncheck` that was
frozen for the round, with the same result.
