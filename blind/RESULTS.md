# PetriChip blind round, part 1: results

**56 of 68 pass.** Prediction, written before any session: 36 of 68, range 26 to 46. The result is above the range.

Without the 6 protocols that PetriChip already had a net for: 50 of 62.

| Grade | Count |
|---|---|
| pass | 56 |
| pass with host help | 7 |
| does not fit | 2 |
| partial | 3 |
| fail | 0 |
| breach | 0 |

- Breaches: 0 (predicted 0).
- Host help found by the reviewer: 9: ac97, am230x, avr_pdi, can, em4305, lfast, microwire, morse, usb_power_delivery.
- Host help and breaches as read from: the reviewer's table in review.md.
- Seed: drand quicknet round 35132212, `bbc81e2f406f7c27420dcae2d606727a81bfc3ab27e4071ee88d5c029d6a325c`.
- Hash file: `aa25a5c7db5e4ac2c991b72d5be94ad0568b97e1d5e25bab750de32ba6688002`.

## Verdicts

| Protocol | Grade | Model | sigrok-cli | RTL lockstep | Host help | Programmer's claim | Why |
|---|---|---|---|---|---|---|---|
| ac97 | **partial** | FAIL | FAIL | FAIL | **yes:** builds the slot-0 TAG word (frame-valid bit = any field present, slot-1/2 valid flags set only for codec 0 and write, slot 3-12 valid flags, codec ID) and two slot-valid bitmaps `decA`/`decB` | partial (with host help: host builds the slot-0 tag; only messages without PCM e | model: 68 of 169 messages right, 169 decoded |
| am230x | **pass with host help** | PASS | PASS | PASS | **yes:** converts the temperature from a signed int to the AM2302 sign-magnitude field (`0x8000 \\| -t`), `am230x/handin.py:45`. The check byte is summed by the net from counter reloads that carry the  | pass with host help (host converts t to sign+magnitude) |  |
| aud | **pass** | PASS | PASS | PASS | none | pass |  |
| avr_pdi (start high) | **pass with host help** | PASS | PASS | PASS | **yes:** packs the PDI instruction byte from the opcode table `OPC` (LDS 000 ... KEY 111) and asize/dsize/ptr/reg, `avr_pdi/handin.py:20,33-56`. The counter reloads (items, dsize, asize, `:39,47,49`)  | pass with host help (host packs the instruction byte) |  |
| caliper | **pass** | PASS | PASS | PASS | none | pass |  |
| can | **pass with host help** | PASS | PASS | PASS | **yes:** lays out the frame bits on the host and writes the fixed bits itself: SRR=1 (`can/handin.py:32`), r1=0 and r0=0 (`:36`, `:40`), packed MSB first (`:47-55`). The reload `len(bits)-1` (`:74`) i | pass with host help (the host places the fixed SRR/IDE/r1/r0 bits and DLC in wir |  |
| cec | **pass** | PASS | PASS | PASS | none | pass |  |
| cjtag | **pass** | PASS | PASS | PASS | none | pass |  |
| counter | **pass** | PASS | PASS | PASS | none | pass |  |
| dali (start high) | **pass** | PASS | PASS | PASS | none | pass |  |
| dcf77 | **pass** | PASS | PASS | PASS | none | pass |  |
| dsi (start high) | **pass** | PASS | PASS | PASS | none | pass |  |
| em4100 | **pass** | PASS | PASS | PASS | none | pass |  |
| em4305 | **pass with host help** | PASS | PASS | PASS | **yes:** maps the command name to its wire command bits C0-C2 from the table `CMD`, `em4305/handin.py:11,23` (address packed at `:25`) | pass |  |
| flexray (start high) | **does not fit** | FAIL | FAIL | FAIL | none | does not fit (speed: host feed 128–204 clk/byte vs 50 on wire; chip lacks CRC/XO | model: 0 of 11 messages right, 0 decoded |
| graycode | **pass** | PASS | PASS | PASS | none | pass |  |
| guess_bitrate | **pass** | PASS | PASS | PASS | none | pass |  |
| i2c | **pass** | PASS | PASS | PASS | none | pass |  |
| i2s | **pass** | PASS | PASS | PASS | none | pass |  |
| ieee488 (start high) | **pass** | PASS | PASS | PASS | none | pass |  |
| ir_irmp (start high) | **pass** | PASS | PASS | PASS | none | pass |  |
| ir_nec | **pass** | PASS | PASS | PASS | none | pass |  |
| ir_rc5 (start high) | **pass** | PASS | PASS | PASS | none | pass |  |
| ir_rc6 | **pass** | PASS | PASS | PASS | none | pass |  |
| ir_sirc (start high) | **pass** | PASS | PASS | PASS | none | pass |  |
| jitter | **partial** | FAIL | FAIL | FAIL | none | partial (P = 500, 5000, 50000, 500000 pass; P = 10, 50 do not fit: rows and host | model: 1 of 55 messages right, 31 decoded |
| jtag | **pass** | PASS | PASS | PASS | none | pass |  |
| lfast | **partial** | FAIL | FAIL | FAIL | **yes:** builds the header byte from the size-code table `SIZE_CODE` (Table 20-10) and the channel-type code `4 + ch`, `lfast/handin.py:18,55` | partial with host help (1–36 bytes pass; 64 does not fit: host SPI too slow, 128 | model: 77 of 246 messages right, 245 decoded |
| lpc | **pass** | PASS | PASS | PASS | none | pass |  |
| maple_bus | **pass** | PASS | PASS | PASS | none | pass |  |
| mcs48 (start high) | **pass** | PASS | PASS | PASS | none | pass |  |
| mdio | **pass** | PASS | PASS | PASS | none | pass |  |
| microwire | **pass with host help** | PASS | PASS | PASS | **yes:** maps the command to its Table 2-2 opcode bits and the fixed upper address bits of EWEN/EWDS/ERAL/WRAL from the table `OPCODE`, `microwire/handin.py:20-28,49,55` | pass |  |
| miller (start high) | **pass** | PASS | PASS | PASS | none | pass |  |
| morse | **pass with host help** | PASS | PASS | PASS | **yes:** the character-to-Morse table and the element-pattern encoding (`morse/handin.py:15-35,48`), and a word-space code byte added between messages (`:49-50`). The sheet forbids this explicitly | pass with host help (host maps each character to its dot/dash pattern byte; all  |  |
| numbers_and_state | **pass** | PASS | PASS | PASS | none | pass |  |
| onewire_link | **pass** | PASS | PASS | PASS | none | pass |  |
| ook | **pass** | PASS | PASS | PASS | none | pass |  |
| parallel (start high) | **pass** | PASS | PASS | PASS | none | pass |  |
| pjdl | **pass** | PASS | PASS | PASS | none | pass |  |
| ps2 | **pass** | PASS | PASS | PASS | none | pass |  |
| pwm | **pass** | PASS | PASS | PASS | none | pass |  |
| qi (start high) | **pass** | PASS | PASS | PASS | none | pass |  |
| rc_encode | **pass** | PASS | PASS | PASS | none | pass |  |
| rgb_led_ws281x | **pass** | PASS | PASS | PASS | none | pass |  |
| sae_j1850_vpw | **pass** | PASS | PASS | PASS | none | pass with host help (host supplies the message length) |  |
| sda2506 | **pass** | PASS | PASS | PASS | none | pass |  |
| sdcard_sd | **pass** | PASS | PASS | PASS | none | pass |  |
| sdq | **pass** | PASS | PASS | PASS | none | pass |  |
| seven_segment | **pass** | PASS | PASS | PASS | none | pass |  |
| signature | **pass** | PASS | PASS | PASS | none | pass |  |
| sle44xx | **pass** | PASS | PASS | PASS | none | pass |  |
| spdif | **pass** | PASS | PASS | PASS | none | pass |  |
| spi (start high) | **pass** | PASS | PASS | PASS | none | pass |  |
| st7735 | **pass** | PASS | PASS | PASS | none | pass |  |
| stepper_motor | **pass** | PASS | PASS | PASS | none | pass |  |
| swd | **pass** | PASS | PASS | PASS | none | pass |  |
| swim | **pass** | PASS | PASS | PASS | none | pass |  |
| t55xx | **pass** | PASS | PASS | PASS | none | pass |  |
| tdm_audio | **does not fit** | FAIL | PASS | FAIL | none | does not fit (speed: host-to-FIFO bandwidth and 20-byte buffering < 32 bytes per | model: limits: bit clock stopped 32 bit clocks after the frame sync at sample 50159: a frame is 256 |
| timing | **pass** | PASS | PASS | PASS | none | pass |  |
| tlc5620 | **pass** | PASS | PASS | PASS | none | pass |  |
| uart (start high) | **pass** | PASS | PASS | PASS | none | pass |  |
| usb_power_delivery | **pass with host help** | PASS | PASS | PASS | **yes:** computes the CRC-32 with `zlib.crc32` and sends it, `usb_power_delivery/handin.py:37,41` | pass with host help (host computes CRC-32) |  |
| usb_signalling | **pass** | PASS | PASS | PASS | none | pass |  |
| wiegand (start high) | **pass** | PASS | PASS | PASS | none | pass |  |
| xy2-100 | **pass** | PASS | PASS | PASS | none | pass |  |
| z80 | **pass** | PASS | PASS | PASS | none | pass |  |

## Safety check and controls

These do not change a grade.

| Protocol | pncheck, frozen | pncheck, corrected | Damaged captures not rejected | Controls | Delays that pass both ways |
|---|---|---|---|---|---|
| ac97 | PASS | PASS | - | - | - |
| am230x | PASS | PASS | none | 10 of 10 as wanted | none |
| aud | PASS | PASS | none | 10 of 10 as wanted | none |
| avr_pdi | PASS | PASS | none | 10 of 10 as wanted | none |
| caliper | PASS | PASS | none | 10 of 10 as wanted | none |
| can | PASS | PASS | none | 20 of 20 as wanted | none |
| cec | PASS | PASS | none | 10 of 10 as wanted | none |
| cjtag | PASS | PASS | none | 10 of 10 as wanted | none |
| counter | PASS | PASS | none | 10 of 10 as wanted | none |
| dali | PASS | PASS | none | 10 of 10 as wanted | none |
| dcf77 | PASS | PASS | none | 16 of 17 as wanted; delay line 32 (fast) | delay line 32: dcf77.pn: after 3 -> 3: PASS ; 2: PASS (reason: Start-up wait before the first mark. First mark moves from clock 52343 to 51343; the sheet's minimum is 3000) |
| dsi | PASS | PASS | none | 10 of 10 as wanted | none |
| em4100 | PASS | PASS | none | 11 of 11 as wanted | none |
| em4305 | PASS | PASS | none | 10 of 11 as wanted; delay line 72 (fast) | delay line 72: em4305.pn: after 3 -> 3: PASS ; 2: PASS (reason: Internal wait for a pin read-back; after 2 still meets the manual's rule. Antenna wire identical on every clock) |
| flexray | PASS | PASS | - | - | - |
| graycode | PASS | PASS | none | 10 of 10 as wanted | none |
| guess_bitrate | PASS | PASS | judge 1 flip: PASS, judge 2 flip: PASS | 9 of 10 as wanted; wire flip (fast) | none |
| i2c | PASS | PASS | none | 12 of 12 as wanted | none |
| i2s | PASS | PASS | none | 10 of 10 as wanted | none |
| ieee488 | PASS | PASS | judge 1 flip: PASS, judge 1 shift: PASS, judge 2 flip: PASS, judge 2 shift: PASS | 8 of 10 as wanted; wire flip (fast); wire shift (fast) | none |
| ir_irmp | PASS | PASS | none | 10 of 10 as wanted | none |
| ir_nec | PASS | PASS | judge 1 shift: PASS, judge 2 shift: PASS | 13 of 14 as wanted; wire shift (fast) | none |
| ir_rc5 | PASS | PASS | none | 10 of 10 as wanted | none |
| ir_rc6 | PASS | PASS | none | 17 of 17 as wanted | none |
| ir_sirc | PASS | PASS | none | 13 of 13 as wanted | none |
| jitter | NOT PASS | NOT PASS | - | - | - |
| jtag | PASS | PASS | none | 10 of 10 as wanted | none |
| lfast | NOT PASS | NOT PASS | - | - | - |
| lpc | PASS | PASS | none | 18 of 18 as wanted | none |
| maple_bus | PASS | PASS | none | 10 of 10 as wanted | none |
| mcs48 | PASS | PASS | none | 10 of 10 as wanted | none |
| mdio | PASS | PASS | judge 1 shift: PASS, judge 2 shift: PASS | 9 of 10 as wanted; wire shift (fast) | none |
| microwire | PASS | PASS | none | 10 of 10 as wanted | none |
| miller | PASS | PASS | none | 10 of 10 as wanted | none |
| morse | PASS | PASS | none | 11 of 11 as wanted | none |
| numbers_and_state | PASS | PASS | none | 10 of 10 as wanted | none |
| onewire_link | PASS | PASS | judge 1 shift: PASS, judge 2 shift: PASS | 9 of 10 as wanted; wire shift (fast) | none |
| ook | PASS | PASS | none | 14 of 14 as wanted | none |
| parallel | PASS | PASS | judge 1 flip: PASS, judge 2 flip: PASS | 9 of 10 as wanted; wire flip (fast) | none |
| pjdl | PASS | PASS | none | 10 of 10 as wanted | none |
| ps2 | PASS | PASS | none | 10 of 10 as wanted | none |
| pwm | NOT PASS | NOT PASS | none | 11 of 11 as wanted | none |
| qi | PASS | PASS | none | 10 of 11 as wanted; delay line 42 (fast) | delay line 42: qi.pn: after 7 -> 8: PASS ; 5: PASS (reason: Lengthens each data bit: 25009 clocks became 25010 or 25007; the sheet allows 24039 to 26041) |
| rc_encode | PASS | PASS | none | 11 of 11 as wanted | none |
| rgb_led_ws281x | PASS | PASS | none | 10 of 10 as wanted | none |
| sae_j1850_vpw | PASS | PASS | none | 10 of 10 as wanted | none |
| sda2506 | PASS | PASS | none | 10 of 10 as wanted | none |
| sdcard_sd | PASS | PASS | judge 1 shift: PASS, judge 2 shift: PASS | 9 of 10 as wanted; wire shift (fast) | none |
| sdq | PASS | PASS | none | 10 of 10 as wanted | none |
| seven_segment | PASS | PASS | judge 1 shift: not made, judge 2 shift: not made | 9 of 10 as wanted; wire shift (fast) | none |
| signature | PASS | PASS | none | 10 of 10 as wanted | none |
| sle44xx | PASS | PASS | none | 10 of 10 as wanted | none |
| spdif | NOT PASS | NOT PASS | none | 10 of 10 as wanted | none |
| spi | PASS | PASS | none | 10 of 10 as wanted | none |
| st7735 | PASS | PASS | none | 10 of 10 as wanted | none |
| stepper_motor | PASS | PASS | none | 10 of 10 as wanted | none |
| swd | PASS | PASS | none | 10 of 10 as wanted | none |
| swim | PASS | PASS | none | 10 of 10 as wanted | none |
| t55xx | PASS | PASS | none | 10 of 10 as wanted | none |
| tdm_audio | PASS | PASS | - | - | - |
| timing | NOT PASS | NOT PASS | none | 10 of 10 as wanted | none |
| tlc5620 | PASS | PASS | none | 10 of 10 as wanted | none |
| uart | PASS | PASS | none | 10 of 10 as wanted | none |
| usb_power_delivery | PASS | PASS | none | 10 of 11 as wanted; delay line 50 (fast) | delay line 50: pd_tx.pn: after 2 -> 2: PASS ; 1: PASS (reason: Internal wait for a pin read-back; after 1 still meets the manual's rule. CC wire identical on every clock) |
| usb_signalling | PASS | PASS | none | 17 of 19 as wanted; delay line 67 (fast); delay line 68 (fast) | delay line 67: usb_ls_tx.pn: after 3 -> 3: PASS ; 2: PASS (reason: Internal loop that presets the checksum register. D+ and D- identical on every clock at 0, 1, 2 and 4); delay line 68: usb_ls_tx.pn: after 2 -> 2: PASS ; 1: PASS (reason: Internal exit from the preset loop; one clock earlier changes no pin. One clock later the loop never exits) |
| wiegand | PASS | PASS | none | 10 of 10 as wanted | none |
| xy2-100 | PASS | PASS | none | 10 of 11 as wanted; delay line 24 (fast) | delay line 24: xy2.pn: after 19 -> 23: PASS ; 14: PASS (reason: Start-up rising CLOCK edge moves 4 clocks later or 5 earlier; the sheet only needs 200 ns high after it) |
| z80 | PASS | PASS | none | 11 of 11 as wanted | none |

## Errors and repeated runs

None.

## Sessions

| Protocol | Turns | Minutes | Input tokens | Cached input | Output tokens | Cost, USD | Continued |
|---|---|---|---|---|---|---|---|
| ac97 | 42 | 21.6 | 189,975 | 4,785,088 | 120,496 | 4.89 | no |
| am230x | 22 | 18.2 | 136,388 | 2,075,338 | 78,743 | 3.08 | no |
| aud | 25 | 45.9 | 197,026 | 3,197,625 | 270,163 | 7.62 | no |
| avr_pdi | 26 | 8.3 | 101,931 | 1,699,892 | 45,748 | 2.07 | no |
| caliper | 18 | 6.4 | 70,249 | 887,991 | 17,121 | 1.08 | no |
| can | 47 | 34.4 | 169,739 | 5,147,327 | 110,941 | 4.61 | no |
| cec | 15 | 12.6 | 83,058 | 762,260 | 27,893 | 1.37 | no |
| cjtag | 17 | 6.9 | 95,627 | 859,402 | 39,820 | 1.73 | no |
| counter | 14 | 3.4 | 67,626 | 620,170 | 18,017 | 1.03 | no |
| dali | 17 | 9.3 | 64,518 | 758,315 | 16,308 | 0.99 | no |
| dcf77 | 27 | 113.9 | 176,924 | 2,374,568 | 631,506 | 14.52 | no |
| dsi | 21 | 3.3 | 66,171 | 910,202 | 16,001 | 1.03 | no |
| em4100 | 22 | 9.6 | 104,322 | 1,449,542 | 50,163 | 2.13 | no |
| em4305 | 24 | 13.3 | 119,644 | 1,643,591 | 63,261 | 2.55 | no |
| flexray | 21 | 9.9 | 109,702 | 1,400,472 | 56,848 | 2.29 | no |
| graycode | 15 | 2.5 | 61,754 | 550,844 | 12,986 | 0.86 | no |
| guess_bitrate | 13 | 1.6 | 59,804 | 495,269 | 8,288 | 0.74 | no |
| i2c | 28 | 7.2 | 97,686 | 1,935,287 | 29,360 | 1.76 | no |
| i2s | 15 | 5.5 | 81,540 | 772,406 | 25,798 | 1.32 | no |
| ieee488 | 16 | 4.7 | 82,691 | 924,301 | 25,856 | 1.36 | no |
| ir_irmp | 17 | 7.2 | 75,971 | 856,482 | 21,700 | 1.21 | no |
| ir_nec | 15 | 10.4 | 90,102 | 797,784 | 34,834 | 1.58 | no |
| ir_rc5 | 16 | 6.4 | 73,170 | 763,177 | 19,014 | 1.12 | no |
| ir_rc6 | 16 | 5.3 | 68,987 | 765,695 | 19,566 | 1.10 | no |
| ir_sirc | 17 | 5.6 | 80,239 | 902,775 | 23,442 | 1.29 | no |
| jitter | 24 | 47.9 | 198,126 | 2,373,922 | 269,827 | 7.46 | no |
| jtag | 15 | 4.6 | 80,030 | 642,759 | 26,439 | 1.30 | no |
| lfast | 38 | 20.2 | 141,340 | 3,315,606 | 74,112 | 3.28 | no |
| lpc | 17 | 5.1 | 78,607 | 986,712 | 28,939 | 1.40 | no |
| maple_bus | 20 | 8.9 | 107,333 | 1,269,049 | 50,205 | 2.12 | no |
| mcs48 | 18 | 4.7 | 80,153 | 895,451 | 26,554 | 1.35 | no |
| mdio | 16 | 6.0 | 90,747 | 728,479 | 33,867 | 1.55 | no |
| microwire | 19 | 7.2 | 90,005 | 1,209,415 | 35,527 | 1.67 | no |
| miller | 18 | 5.2 | 82,897 | 1,042,571 | 29,110 | 1.45 | no |
| morse | 21 | 6.9 | 95,234 | 1,093,177 | 37,356 | 1.73 | no |
| numbers_and_state | 15 | 3.0 | 70,158 | 624,584 | 17,214 | 1.03 | no |
| onewire_link | 19 | 4.3 | 68,447 | 918,851 | 15,264 | 1.04 | no |
| ook | 20 | 16.4 | 125,075 | 1,640,733 | 73,072 | 2.79 | no |
| parallel | 20 | 3.1 | 69,019 | 849,274 | 16,328 | 1.05 | no |
| pjdl | 17 | 3.7 | 73,287 | 846,658 | 18,100 | 1.12 | no |
| ps2 | 14 | 2.9 | 65,860 | 571,008 | 14,028 | 0.92 | no |
| pwm | 15 | 4.2 | 73,620 | 781,532 | 22,256 | 1.19 | no |
| qi | 20 | 6.1 | 82,991 | 923,674 | 28,934 | 1.43 | no |
| rc_encode | 20 | 6.3 | 68,186 | 991,354 | 18,179 | 1.11 | no |
| rgb_led_ws281x | 14 | 2.8 | 67,410 | 657,591 | 15,305 | 0.98 | no |
| sae_j1850_vpw | 19 | 8.7 | 98,382 | 1,347,503 | 47,373 | 2.00 | no |
| sda2506 | 18 | 5.2 | 67,320 | 927,860 | 17,203 | 1.07 | no |
| sdcard_sd | 35 | 9.1 | 115,071 | 1,844,197 | 50,894 | 2.31 | no |
| sdq | 17 | 2.7 | 64,084 | 755,303 | 14,878 | 0.96 | no |
| seven_segment | 19 | 3.4 | 73,256 | 908,430 | 18,232 | 1.13 | no |
| signature | 27 | 5.9 | 87,529 | 1,564,160 | 29,588 | 1.60 | no |
| sle44xx | 25 | 10.7 | 110,207 | 1,577,962 | 53,459 | 2.27 | no |
| spdif | 40 | 51.4 | 221,689 | 5,304,484 | 277,749 | 8.39 | no |
| spi | 16 | 4.0 | 79,733 | 825,420 | 22,292 | 1.25 | no |
| st7735 | 24 | 4.6 | 80,198 | 1,094,742 | 25,337 | 1.37 | no |
| stepper_motor | 23 | 5.4 | 80,115 | 1,289,195 | 27,046 | 1.44 | no |
| swd | 1 | 0.1 | 97,690 | 1,397,960 | 40,965 | 1.88 | no |
| swim | 25 | 8.7 | 104,050 | 1,775,382 | 45,853 | 2.10 | no |
| t55xx | 19 | 10.5 | 98,826 | 1,305,141 | 44,349 | 1.94 | no |
| tdm_audio | 21 | 6.6 | 89,133 | 1,348,178 | 36,636 | 1.72 | no |
| timing | 14 | 9.3 | 103,144 | 840,314 | 46,015 | 1.91 | no |
| tlc5620 | 15 | 2.6 | 61,301 | 620,336 | 14,840 | 0.91 | no |
| uart | 14 | 1.8 | 64,383 | 593,014 | 10,247 | 0.84 | no |
| usb_power_delivery | 15 | 17.8 | 158,860 | 1,768,075 | 102,570 | 3.68 | no |
| usb_signalling | 1 | 0.1 | 231,771 | 6,292,637 | 170,407 | 6.52 | no |
| wiegand | 18 | 7.6 | 77,355 | 789,870 | 27,437 | 1.33 | no |
| xy2-100 | 15 | 3.4 | 66,539 | 590,645 | 19,244 | 1.04 | no |
| z80 | 21 | 7.0 | 96,365 | 1,286,601 | 40,336 | 1.83 | no |
| reviewer | 38 | 6.3 | 255,271 | 5,668,239 | 31,257 | 3.80 | no |
| **total** | 1386 | 736 | 6,915,641 | 101,413,851 | 3,848,696 | 152.57 | 0 |

Input tokens include cache writes. Costs are Claude Code's own list-price figures.

## Deviations

See `DEVIATIONS.md`.
