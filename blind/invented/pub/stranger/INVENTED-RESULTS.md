# Invented-protocols round: results

Judged 15 Dec 2026 under [INVENTED-PREREG.md](INVENTED-PREREG.md). Deviations
are in [INVENTED-DEVIATIONS.md](INVENTED-DEVIATIONS.md).

**Claude 27 of 30 pass, GPT 23 of 30 pass**, on the model and on the RTL. The
other 10 hand-ins are graded pass with host help: the reviewer found the host
building a lookup table in packet RAM for the decoder. There is no outright
fail, no breach, no void and no run with no valid test.

## Record

| step | when (UTC) | commit / run | result |
|---|---|---|---|
| pool sealed (36 eligible, hashes only) | 15 Dec 04:09 | `cb36a63f` | [inv/SHA256SUMS-pool](inv/SHA256SUMS-pool) |
| draw | 15 Dec 04:20 | `f8105cfd` | drand round 34835012; 30 entered, 6 held out |
| hand-ins, audits, hand-in review | 15 Dec 11:31 | `bfb5c3a4` | [review.md](results-invented/review.md): 10 host help, 0 breaches |
| seed, model verdicts, controls, table | 15 Dec 12:26 | `acb19ad9` | drand round 34844512; [TABLE.md](results-invented/TABLE.md), [controls.txt](results-invented/controls.txt) |
| RTL in lockstep (Verilator, lock `05ab6850`) | 15 Dec 12:26-12:57 | invented.yaml run [49539663737](https://github.com/jeddfadhley/protocol-emulator-asic/actions/runs/49539663737) | **60 of 60 PASS**, model and RTL equal on every clock; [rtl-verdicts.txt](results-invented/rtl-verdicts.txt) |

## Shared misses

A shared miss is a protocol where both vendors missed a full pass. In this
round every miss was a pass with host help, not a fail, so a shared miss here
means both vendors' hosts built a table for the decoder. The
pre-registration calls this the shared-failure table.

- f03b (pulse width alphabet): both hosts build the run-length-to-symbol table.
- f05b (odd check): both hosts build the CRC next-state table.
- f18b (pulse counting): both hosts build mod-61 tables for the check digits.

The per-protocol findings are in [review.md](results-invented/review.md).

## Controls

| control | rejected |
|---|---|
| broken signals of each entered protocol | 143 of 143 |
| damaged copies of each passing send capture | 358 of 360 |
| each send capture against another seed's messages | 30 of 30 |

Two damaged copies still passed. Both damages fell where no decoder looks:

- **f08b-gpt, extra pulse on D0 (wire 1), run 36.** The pulse spans capture
  samples 12979 to 13078. The strobe is low and has no edge from 12729 to
  13229, so the data line is not sampled while the pulse is there.
- **f09a-claude, stretch of run 54 on DATA by 1.4.** Run 54 is a 1043-sample
  low between messages; symbol runs are 50 to 100 samples. Stretched to
  about 1460 samples, it is still an idle gap.

Both were read by rebuilding the capture with the controls' own seeds
(`control-damage:<hand-in>`). They are not faults in the hand-ins, the
judge or the chip, and no verdict changes.

## Predictions

| quantity | prediction (range) | result | |
|---|---|---|---|
| eligible after P5 (of 36) | 32 (26 to 36) | 36 | in range |
| entered | 30 (26 to 30) | 30 | in range |
| Claude passes (of 30) | 21 (14 to 27) | 27 | top of range |
| GPT passes (of 30) | 19 (12 to 27) | 23 | in range |
| shared failures (shared misses) | 4 (0 to 9) | 3 | in range |
| controls rejected | all (all but 1) | all but 2 (531 of 533) | **missed** |
| RTL against the model | identical in every run | identical in 60 of 60 | held |

The controls prediction was missed: two damaged copies passed, against at
most one allowed. Both are explained above.
