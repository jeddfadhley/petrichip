# The second checker on the blind round's nets

This is an extra. It was done on 26 December 2026, after the grades of the blind round were in, and it changes none of them. No hand-in and no record was edited.

AI agents wrote 78 nets in the round: 68 for known protocols and 10 for invented ones. `pncheck` had checked them all. Here `pn2` ([SECOND-CHECKER.md](SECOND-CHECKER.md)), a separate program, checks the same files. Its verdict on each of the seven properties and its three counts (states, dead states, waits on a pin) are compared with what `pncheck` recorded in the round.

**Result.**

| | Nets |
|---|---|
| Both finished, with the same verdicts and the same counts | 76 |
| Not finished within the limit | 2 |
| Disagree | 0 |

Of the 76, both pass 72 and both fail 4: `jitter`, `lfast`, `pwm` and `timing`. There was no disagreement to trace to a cause.

**Not finished.** The limit is 10,000,000 states, as in the round.

- `spdif`: both stop at the limit and neither has found a fault by then. `pn2` also stopped at 100,000,000 states, again with no fault found. That proves nothing about the net.
- `f02a`: both stop at the limit, and both report the same two failures: a token arriving at a full place, and two rows acting on counter R. The other properties stay open. `pn2` gave the same answer at 100,000,000 states. The round's record of `f02a` lost its opening lines, so its row below says "not in the record". Running `pncheck` again at the same limit gave both failures and 10,000,000 states. The author's notes argue that both are false alarms. This run does not settle that.

**What a FAIL means.** Both checkers let any wait take any time, so a FAIL can be a path the chip never takes. The six failing paths that `pn2` printed for the five nets were replayed on the Python model with waits left free, and all six replay.

**How the run was checked.** Before the 78, the script gives both checkers eight small nets: `nets/uart_tx.pn`, which must pass, and seven that each break one property. It stops if any answer is wrong. It also checks each net against its sealed hash.

**Pins.** By section 1.3 of [SPEC.md](../SPEC.md) a pin has one level on a clock, so `pn2` ran with `--levels`. Its looser reading (`--free-pins`) gave the same table.

**Limits.** Agreement is not proof. One AI model wrote both checkers, and both follow the same description of the chip. Neither checks timing, or whether a net speaks its protocol.

**Repeat it** from the top folder. It takes about a minute, with at most two nets at once and a limit of 30 minutes and 8 GB for each.

```
PYTHONPATH=sw python3 checker2/blind_check.py
PYTHONPATH=sw python3 checker2/blind_check.py f02a spdif --first --mb 14000                # pncheck again: about 10 minutes
PYTHONPATH=sw python3 checker2/blind_check.py f02a spdif --max-states 100000000 --mb 16000 # pn2 further: about 7 minutes
```

## All 78

"One token" is the rule that a place never gets a second token. The names from `f02a` down are the invented protocols.

| Net | pncheck | pn2 | States, pncheck | States, pn2 | Result |
|---|---|---|---|---|---|
| ac97 | PASS | PASS | 167,051 | 167,051 | agree |
| am230x | PASS | PASS | 581 | 581 | agree |
| aud | PASS | PASS | 97,080 | 97,080 | agree |
| avr_pdi | PASS | PASS | 166 | 166 | agree |
| caliper | PASS | PASS | 70 | 70 | agree |
| can | PASS | PASS | 1,021,644 | 1,021,644 | agree |
| cec | PASS | PASS | 115 | 115 | agree |
| cjtag | PASS | PASS | 2,453 | 2,453 | agree |
| counter | PASS | PASS | 5 | 5 | agree |
| dali | PASS | PASS | 49 | 49 | agree |
| dcf77 | PASS | PASS | 5,005,460 | 5,005,460 | agree |
| dsi | PASS | PASS | 25 | 25 | agree |
| em4100 | PASS | PASS | 24,954 | 24,954 | agree |
| em4305 | PASS | PASS | 59,507 | 59,507 | agree |
| flexray | PASS | PASS | 33 | 33 | agree |
| graycode | PASS | PASS | 4 | 4 | agree |
| guess_bitrate | PASS | PASS | 11 | 11 | agree |
| i2c | PASS | PASS | 34 | 34 | agree |
| i2s | PASS | PASS | 137 | 137 | agree |
| ieee488 | PASS | PASS | 3,844 | 3,844 | agree |
| ir_irmp | PASS | PASS | 14,950 | 14,950 | agree |
| ir_nec | PASS | PASS | 450,060 | 450,060 | agree |
| ir_rc5 | PASS | PASS | 140 | 140 | agree |
| ir_rc6 | PASS | PASS | 142 | 142 | agree |
| ir_sirc | PASS | PASS | 4,895 | 4,895 | agree |
| jitter | FAIL: one token | FAIL: one token | 80 | 80 | agree |
| jtag | PASS | PASS | 826 | 826 | agree |
| lfast | FAIL: home | FAIL: home | 185,022 | 185,022 | agree |
| lpc | PASS | PASS | 80 | 80 | agree |
| maple_bus | PASS | PASS | 82 | 82 | agree |
| mcs48 | PASS | PASS | 68 | 68 | agree |
| mdio | PASS | PASS | 284 | 284 | agree |
| microwire | PASS | PASS | 297 | 297 | agree |
| miller | PASS | PASS | 98,235 | 98,235 | agree |
| morse | PASS | PASS | 31 | 31 | agree |
| numbers_and_state | PASS | PASS | 2,246 | 2,246 | agree |
| onewire_link | PASS | PASS | 28 | 28 | agree |
| ook | PASS | PASS | 3,357,604 | 3,357,604 | agree |
| parallel | PASS | PASS | 12 | 12 | agree |
| pjdl | PASS | PASS | 19 | 19 | agree |
| ps2 | PASS | PASS | 58 | 58 | agree |
| pwm | FAIL: home | FAIL: home | 317 | 317 | agree |
| qi | PASS | PASS | 189 | 189 | agree |
| rc_encode | PASS | PASS | 118 | 118 | agree |
| rgb_led_ws281x | PASS | PASS | 6,403 | 6,403 | agree |
| sae_j1850_vpw | PASS | PASS | 103,069 | 103,069 | agree |
| sda2506 | PASS | PASS | 70 | 70 | agree |
| sdcard_sd | PASS | PASS | 27,146 | 27,146 | agree |
| sdq | PASS | PASS | 1,036 | 1,036 | agree |
| seven_segment | PASS | PASS | 6,656 | 6,656 | agree |
| signature | PASS | PASS | 11 | 11 | agree |
| sle44xx | PASS | PASS | 12,109 | 12,109 | agree |
| spdif | not finished | not finished | 10,000,000 | 10,000,000 | not finished |
| spi | PASS | PASS | 5,185 | 5,185 | agree |
| st7735 | PASS | PASS | 37 | 37 | agree |
| stepper_motor | PASS | PASS | 6,216 | 6,216 | agree |
| swd | PASS | PASS | 633 | 633 | agree |
| swim | PASS | PASS | 420 | 420 | agree |
| t55xx | PASS | PASS | 1,158 | 1,158 | agree |
| tdm_audio | PASS | PASS | 8,812 | 8,812 | agree |
| timing | FAIL: home | FAIL: home | 5 | 5 | agree |
| tlc5620 | PASS | PASS | 33 | 33 | agree |
| uart | PASS | PASS | 11 | 11 | agree |
| usb_power_delivery | PASS | PASS | 352 | 352 | agree |
| usb_signalling | PASS | PASS | 5,811 | 5,811 | agree |
| wiegand | PASS | PASS | 545 | 545 | agree |
| xy2-100 | PASS | PASS | 110 | 110 | agree |
| z80 | PASS | PASS | 150 | 150 | agree |
| f02a | not finished | FAIL: one token, counter; rest not finished | not in the record | 10,000,000 | not finished |
| f05a | PASS | PASS | 5,381 | 5,381 | agree |
| f08b | PASS | PASS | 774,956 | 774,956 | agree |
| f11b | PASS | PASS | 62,948 | 62,948 | agree |
| f12b | PASS | PASS | 1,351 | 1,351 | agree |
| f13a | PASS | PASS | 1 | 1 | agree |
| f14b | PASS | PASS | 282 | 282 | agree |
| f15a | PASS | PASS | 33,932 | 33,932 | agree |
| f16a | PASS | PASS | 1,385 | 1,385 | agree |
| f17a | PASS | PASS | 1,142 | 1,142 | agree |
