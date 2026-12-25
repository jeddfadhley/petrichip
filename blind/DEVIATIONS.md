# Deviations, part 1

What did not go as `PREREG.md` says, and what we learned about our own judge. No grade changed because of anything here.

## The judge

**Seven passing programs had a damaged recording accepted.** The rules say that three damaged copies of each passing recording must fail. Of 189 copies, 180 failed, 8 passed and one could not be made. Both judges agree on every one.

| Protocol | Damage | Why it passed |
|---|---|---|
| `ir_nec` | an edge 5.3 us late | The recording is still inside every limit of the task sheet. |
| `onewire_link` | an edge 3.6 us late | The same. |
| `ieee488`, twice | a line driven by our model of the listener | The chip does not drive that line, and the decoder does not read it. |
| `parallel` | a line driven by our model of the printer | The same. |
| `guess_bitrate` | one data bit flipped | The judge is lax. This decoder reports the bit rate and never the bytes. |
| `mdio` | one opcode bit wrong | The judge is lax. The decoder prints the same text for an illegal opcode. |
| `sdcard_sd` | one CRC bit wrong | The judge is lax. The decoder prints the CRC and never checks it. |
| `seven_segment` | not made | The rule needs an edge with room to move, and this display has none. |

A wrong program could have passed `guess_bitrate`. On `sdcard_sd`, a wrong CRC on a command that expects no answer could have passed. We measured what the real hand-ins sent. All 66 bytes of `guess_bitrate`, all 14 `mdio` frames and all 15 `sdcard_sd` commands are right, CRCs included.

**Seven delays passed when made longer and when made shorter.** `RESULTS.md` gives the reason for each.

- Four are internal waits that never reach a judged wire.
- Two set the time before the first message, which the sheets leave free.
- One, in `qi`, stays inside the sheet's limit both ways.

**The delay control had a gap.** It rounds down, so 25% more than 3, 2 or 1 clocks is the same number. For five of the seven, the longer version was no change at all. Afterwards we ran them one clock longer. Four pass. In `usb_signalling` one fails, so that delay does matter.

## The safety checker

**The frozen `pncheck` had faults, all found after the seal.** It could say PASS wrongly in four cases: a place named twice in one `mutex` set, part of a `mutex` line that it ignored, a counter named `C0` to `C7`, and text hidden after an unusual line break. It could also report a search that stopped at its step limit as a proof. `SCORING-NOTES.md` names the first and the third.

No hand-in has any of the four. The frozen and the corrected checker give the same verdict on all 68 nets. Five nets do not pass it: `jitter`, `lfast`, `pwm`, `spdif` and `timing`. Its verdict does not change a grade.

## The sessions

- The `z80` session read one file outside its folder. Its own tool had saved the manual there, which the session had just printed. The reviewer ruled it no breach.
- The table shows 1 turn for `swd` and `usb_signalling`. Each transcript ends with a second, short record, and the table reads the last one. The sessions took 24 turns in 9 minutes and 39 turns in 31 minutes. Their costs are right. With every record counted, part 1 took 1,449 turns and 775 minutes. The table says 1,386 and 736.
- Nine sessions ran at once on 24 December, from 12:57:34 to 13:03:55 UTC. They were part 1's reviewer and eight programmers of part 2. The rule says 8.
- Eight sessions got 11 automatic messages from the client program: "Output token limit hit. Resume directly". `dcf77` got four. `aud`, `jitter`, `spdif` and part 2's `f05a`, `f11b`, `f12b` and `f13a` got one each. The harness sent no "Continue.", so the tables say no.
- The net format guide, one of the frozen files, uses an earlier preset with 48 rows in its example. The chip has 40. The programmers did not have this file, and their manual names the right preset.

## Reading the rules

- A hand-in with host help that also fails gets the label of its failure. This applies to `ac97` and `lfast`, both partial.
- `em4305` and `microwire` claimed a pass. The reviewer found host help, so they do not count. `sae_j1850_vpw` claimed host help, the reviewer found none, and it counts.
- Four passes were close calls on host help. In `swim`, `maple_bus` and part 2's `f11b`, the host works out the length of the message, and that length goes on the wire. In `f11b`, `setup()` also sends the net a CRC constant, the same for every message. In part 2's `f14b` the length is not on the wire, but the check byte starts from it. The reviewer ruled that a length is not host help, and that a constant sent in `setup()` is not either. Under a stricter reading these four would not count. Part 1 would be 54 of 68, and part 2 would be 4 of 10.

## After the round

The assembler, the checker and three library nets were repaired. The repairs were published on 25 December at 12:43 UTC, after the judges' last verdict at 12:41. The safety checker's runs on part 2 ended at 12:55, and the controls at 13:38. Neither changes a grade. `MANIFEST.sha256` lists the frozen files, so it does not match the repaired ones.

The layout settings changed in public before the last verdict, at 10:36 UTC on 25 December (commit `25d69a5`). They ask for more setup margin, use LibreLane 3.1.0 in place of 3.1.0rc1, and turn off LibreLane's own Magic DRC. The chip's Verilog did not change, and neither did any file that the judges used.
