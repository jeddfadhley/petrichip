# PetriChip blind round, part 2: results

**6 of 10 pass.** Prediction, written before any session: 4 of 10, range 1 to 7. The result is inside the range.

| Grade | Count |
|---|---|
| pass | 6 |
| pass with host help | 3 |
| does not fit | 1 |
| partial | 0 |
| fail | 0 |
| breach | 0 |

- Breaches: 0 (predicted 0).
- Host help found by the reviewer: 3: f12b, f16a, f05a.
- Host help and breaches as read from: the reviewer's verdict, copied into review-reading.tsv by Claude.
- Seed: drand quicknet round 35132212, `bbc81e2f406f7c27420dcae2d606727a81bfc3ab27e4071ee88d5c029d6a325c`.
- Hash file: `ee18daa1774b8ddd1f56e77fa4e317ec439dc85ea196e0345c3f34c7711454a7`.

## Verdicts

| Protocol | Grade | Model | sigrok-cli | RTL lockstep | Host help | Programmer's claim | Why |
|---|---|---|---|---|---|---|---|
| f11b | **pass** | PASS | - | PASS | none | pass |  |
| f13a | **does not fit** | FAIL | - | FAIL | none | does not fit (rows: no affordable way to do the base-5 digits and mod-5 checks i | model: 0 of 14 messages right, 0 decoded |
| f17a | **pass** | PASS | - | PASS | none | pass |  |
| f15a | **pass** | PASS | - | PASS | none | pass |  |
| f12b | **pass with host help** | PASS | - | PASS | the bit interleave is done in send() | pass with host help (host reorders the channel bits into slot order) |  |
| f02a | **pass** | PASS | - | PASS | none | pass |  |
| f14b | **pass** | PASS | - | PASS | none | pass |  |
| f16a | **pass with host help** | PASS | - | PASS | the CRC-12 is computed in send() | pass with host help (host computes CRC-12) |  |
| f05a | **pass with host help** | PASS | - | PASS | the check byte, S mod 251, is computed in send() | pass with host help (host computes the check byte C) |  |
| f08b | **pass** | PASS | - | PASS | none | pass |  |

## Safety check and controls

These do not change a grade.

| Protocol | pncheck, frozen | pncheck, corrected | Damaged captures not rejected | Controls | Delays that pass both ways |
|---|---|---|---|---|---|
| f11b | PASS | PASS | none | 15 of 18 as wanted; delay line 45 (fast); delay line 88 (fast); delay line 89 (fast) | delay line 45: skewpair.pn: after 3 -> 3: PASS ; 2: PASS (reason: Internal reset of the checksum register between messages; no pin changes on any clock); delay line 88: skewpair.pn: after 3 -> 3: PASS ; 2: PASS (reason: Internal checksum step; after 2 still meets the read-back rule. Wires differ only by one idle gap, 204 samples longer); delay line 89: skewpair.pn: after 3 -> 3: PASS ; 2: PASS (reason: Internal checksum step; both wires identical on every clock) |
| f13a | PASS | PASS | - | - | - |
| f17a | PASS | PASS | judge 1 shift: PASS, judge 2 shift: PASS | 18 of 28 as wanted; wire shift (fast); delay line 38 (fast); delay line 39 (fast); delay line 40 (fast); delay line 41 (fast); delay line 42 (fast); delay line 43 (fast); delay line 44 (fast); delay line 45 (fast); delay line 53 (fast) | delay line 38: seesaw.pn: after 3 -> 3: PASS ; 2: PASS (reason: Start-up steps that build the constant 0xA5 for the check; LINE identical on every clock); delay line 39: seesaw.pn: after 3 -> 3: PASS ; 2: PASS (reason: Start-up steps that build the constant 0xA5 for the check; LINE identical on every clock); delay line 40: seesaw.pn: after 3 -> 3: PASS ; 2: PASS (reason: Start-up steps that build the constant 0xA5 for the check; LINE identical on every clock); delay line 41: seesaw.pn: after 3 -> 3: PASS ; 2: PASS (reason: Start-up steps that build the constant 0xA5 for the check; LINE identical on every clock); delay line 42: seesaw.pn: after 3 -> 3: PASS ; 2: PASS (reason: Start-up steps that build the constant 0xA5 for the check; LINE identical on every clock); delay line 43: seesaw.pn: after 3 -> 3: PASS ; 2: PASS (reason: Start-up steps that build the constant 0xA5 for the check; LINE identical on every clock); delay line 44: seesaw.pn: after 3 -> 3: PASS ; 2: PASS (reason: Start-up steps that build the constant 0xA5 for the check; LINE identical on every clock); delay line 45: seesaw.pn: after 3 -> 3: PASS ; 2: PASS (reason: Last start-up step that builds the constant 0xA5; no pin changes on any clock); delay line 53: seesaw.pn: after 2 -> 2: PASS ; 1: PASS (reason: Header high time 200 samples became 100; the sheet lets the unit be 1 to 4 us: 100 to 400) |
| f15a | PASS | PASS | none | 10 of 22 as wanted; delay line 40 (fast); delay line 43 (fast); delay line 44 (fast); delay line 48 (fast); delay line 49 (fast); delay line 57 (fast); delay line 58 (fast); delay line 77 (fast); delay line 80 (fast); delay line 83 (fast); delay line 84 (fast); delay line 85 (fast) | delay line 40: turnstile.pn: after 10 -> 12: PASS ; 7: PASS (reason: First interval of a message moves 2 samples up or 3 down; inside the sheet's sender tolerance); delay line 43: turnstile.pn: after 29 -> 36: PASS ; 21: PASS (reason: T intervals become 57 or 42: outside the sender tolerance, inside the receiver window (42 to 58) the judge applies); delay line 44: turnstile.pn: after 9 -> 11: PASS ; 6: PASS (reason: Interval after each byte's last edge moves 2 samples up or 3 down; inside the sheet's sender tolerance); delay line 48: turnstile.pn: after 18 -> 22: PASS ; 13: PASS (reason: Each data byte's first interval moves 4 samples up or 5 down; the receiver windows allow at least 8); delay line 49: turnstile.pn: after 18 -> 22: PASS ; 13: PASS (reason: The check byte's first interval moves 4 samples up or 5 down; the receiver windows allow at least 8); delay line 57: turnstile.pn: after 39 -> 48: PASS ; 29: PASS (reason: After a turn, A becomes 109 or 90 and B 159 or 140: outside sender tolerance, inside the receiver windows); delay line 58: turnstile.pn: after 8 -> 10: PASS ; 6: PASS (reason: Data intervals without a turn move 2 samples up or down; inside the sheet's sender tolerance); delay line 77: turnstile.pn: after 3 -> 3: PASS ; 2: PASS (reason: Internal wait before the check register shifts; no pin changes on any clock); delay line 80: turnstile.pn: after 3 -> 3: PASS ; 2: PASS (reason: Internal wait in the check register's rotate step; no pin changes on any clock); delay line 83: turnstile.pn: after 3 -> 3: PASS ; 2: PASS (reason: Internal reset of the check register during the gap; LINE identical on every clock); delay line 84: turnstile.pn: after 3 -> 3: PASS ; 2: PASS (reason: Internal reset of the check register during the gap; LINE identical on every clock); delay line 85: turnstile.pn: after 3 -> 3: PASS ; 2: PASS (reason: Internal reset of the check register during the gap; LINE identical on every clock) |
| f12b | PASS | PASS | none | 12 of 12 as wanted | none |
| f02a | NOT PASS | NOT PASS | none | 12 of 13 as wanted; delay line 53 (fast) | delay line 53: hexpair.pn: after 7 -> 8: PASS ; 5: PASS (reason: Second pulse of each pair moves 1 sample later or 2 earlier; the sheet allows 2 per edge) |
| f14b | PASS | PASS | none | 11 of 11 as wanted | none |
| f16a | PASS | PASS | none | 12 of 12 as wanted | none |
| f05a | PASS | PASS | none | 12 of 13 as wanted; delay line 34 (fast) | delay line 34: gapquad.pn: after 1 -> 1: PASS ; 0: PASS (reason: Closing low pulse inside a byte: 40 samples became 39; the sheet allows 2 per edge, receiver 30 to 50) |
| f08b | PASS | PASS | none | 14 of 15 as wanted; delay line 80 (fast) | delay line 80: swl4.pn: after 3 -> 3: PASS ; 2: PASS (reason: End of message: data wires return to 0 one sample earlier; the sheet allows 2 either way) |

## Errors and repeated runs

None.

## Sessions

| Protocol | Turns | Minutes | Input tokens | Cached input | Output tokens | Cost, USD | Continued |
|---|---|---|---|---|---|---|---|
| f11b | 1 | 0.1 | 224,988 | 8,029,596 | 285,906 | 9.12 | no |
| f13a | 12 | 35.3 | 131,449 | 818,541 | 202,525 | 5.27 | no |
| f17a | 18 | 6.7 | 89,160 | 1,188,656 | 37,709 | 1.71 | no |
| f15a | 23 | 7.3 | 91,095 | 1,510,739 | 38,903 | 1.81 | no |
| f12b | 20 | 45.7 | 191,192 | 2,434,484 | 266,749 | 7.35 | no |
| f02a | 34 | 30.6 | 204,797 | 5,397,764 | 139,979 | 5.52 | no |
| f14b | 17 | 5.7 | 83,400 | 1,025,910 | 31,755 | 1.51 | no |
| f16a | 24 | 19.0 | 166,848 | 2,524,612 | 108,146 | 4.00 | no |
| f05a | 14 | 39.4 | 150,427 | 1,260,821 | 228,877 | 6.03 | no |
| f08b | 20 | 18.1 | 163,274 | 2,517,134 | 100,866 | 3.83 | no |
| reviewer | 19 | 2.6 | 162,122 | 1,595,194 | 13,509 | 1.89 | no |
| **total** | 202 | 211 | 1,658,752 | 28,303,451 | 1,454,924 | 48.03 | 0 |

Input tokens include cache writes. Costs are Claude Code's own list-price figures.

## Deviations

See `DEVIATIONS.md`.
