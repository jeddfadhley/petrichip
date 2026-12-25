# UART 8N1 transmitter on PetriChip (feat-safe)

## Claimed grade: **pass**

The net makes every bit on the wire and all of its timing. The host only
pushes the message's bytes as given, one host word per byte, into channel 0's
TX FIFO. When the 4-byte FIFO is full it waits, using free STATUS reads.
`finish()` writes nothing. It reads D0_CFG and MARK until the FIFO is empty
and the net is back in IDLE.

## Resources (`uart_tx.pn`, essentially the manual's section 10.1 net)

- Places: 3 (IDLE*, DATA, STOP)
- Rows: 4. Delayed rows: 3, in slots 0-2 (DATA->DATA, DATA->STOP, STOP->IDLE). Immediate: 1, in slot 24 (IDLE->DATA).
- Counters: 1 (counter 0, reload 8). Channels: 1 (D0, lsb).
- Pin: 8 (`uo_out[0]`), declared `high`. `setup()` calls `bench.reset(start_high=True)`, so the line is at mark from clock 0.
- B = 434 clocks per unit interval. The nominal is 434.03, so the error is -0.007 %. Start-to-start is exactly 10·B = 4340 clocks when characters run back to back.

## pncheck (`check_text`, PRESETS["feat-safe"])

States 11, dead markings 0, pin waits 1 (IDLE waiting for a byte). PASS on
1-safety, pin-driver exclusion, counter-action exclusion, channel-action
exclusion, deadlock freedom and home-state reachability ({IDLE}).

## How I checked the waveform

- I wrote `check_uart.py`, a decoder built only from TASK.md. It reads a `run_handin.py --trace` file. For each falling start edge it looks for a Tb in [429.7, 445.2] that puts every edge inside the character within 2 clocks of a multiple of Tb. It samples the bits at mid-bit, LSB first. It checks that the stop element is mark from 9·Tb for at least 427.7 clocks, up to the next start or the end of the recording. It also checks idle mark of at least 429.7 clocks before the first start, that the line ends at mark, and that the decoded bytes equal the messages.
- Test set: 15 messages, 193 bytes. It includes the TASK.md example, single 0x00 and 0xFF, two 32-byte messages, one of them all 0xFF, and random lengths and values. Result: all 193 characters decoded correctly, all limits OK, host rule OK (at most n writes per n-byte message, 0 in finish). Total 898k clocks, well under 4M. The worst case of 12×32 bytes is about 1.72M.
- I printed the raw edge spacing. Every interval is a multiple of 434. Back-to-back characters start 4340 clocks apart.
- I ran a short set on `--core plain` (model.py) and on the fast core. The traces were byte-identical.

## Hard, missing or unclear in the manual; decisions

- §10.1 gives almost exactly this net, so the work was mostly checking it. The tick table there (with B=4) made the hop-clock accounting (`after B-2` on STOP) clear.
- §5.3 and the bench docstring: pins 8-14 are all high after `reset(start_high=True)`. `load()` then writes PIN_OUT, which sets pins 9-14 low and keeps pin 8 high (declared `high`). Only pin 8 is judged, so I left the others as they are.
- The manual does not say how a host keeps a 4-deep FIFO fed for a 32-byte message within the word budget. I decided to poll STATUS bit 12 (TX full, §9.5) before each push, since reads are free. One register access takes about 200 clocks and one character takes 4340, so the host easily keeps up and the FIFO never runs dry inside a message. The judge allows idle between characters anyway.
- I chose the integer divider 434 rather than a fractional one. It is well inside the +1 % / -2.5 % window.
- The checker's end-of-recording time is passed by hand (the clock count `run_handin.py` prints). The trace file lists only changes.
