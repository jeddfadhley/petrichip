# JTAG test bus controller on PetriChip (feat-safe)

## Claimed grade: pass

The net makes every TCK, TMS and TDI edge: the TAP reset, the TMS path into
Shift-IR or Shift-DR, the n TDI bits (LSB first, TMS=1 on the last one), and
Exit1 -> Update -> Run-Test/Idle. The host passes only the message's fields:

| Host word | What it holds |
|---|---|
| `COUNTER` 0 reload | `n & 0xFF`, the low 8 bits of the length field (256 is written as 0) |
| `D1_FIFO` | the IR/DR field: 1 for IR, 0 for DR |
| `D0_FIFO` x ceil(n/8) | `tdi` split into bytes, least significant byte first |

That is ceil(n/8) + 2 words per message, inside the limit of ceil((n+10)/8) + 4.
`finish()` writes nothing. It only reads until the FIFOs are empty and the
marking is back to `IDLE`.

The net turns `n` into "bits left after this one" itself, with one `dec c`
in the first TMS pulse. 256 is written as 0 and the decrement wraps it to 255.
Host flow control uses reads only: it waits until D1 is empty before it
rewrites the reload register, so the net has already copied the last value
in, and it reads `D0_CFG` (TX empty/full) before pushing bytes.

## Resources (feat-safe: 32 places, 40 rows, 24 timed)

- Places: 22
- Rows: 26, of which 18 are delayed (slots 0-17) and 8 are immediate
- Counters: 3. `c` is the bits left (the host writes its reload register), `b` is the bits left in the D0 byte (reload 8), `r` counts the reset pulses (reload 5).
- Channels: 2. D0 carries the TDI bytes (lsb). D1 carries the header byte; its bit 0 picks IR or DR with `bit1`/`bit0` guards.
- Pins: TCK 8, TMS 9 (starts high), TDI 10. TDO (uio 0) is never driven. Channel D0 has no `in` pin, so it defaults to pin 0 and its `shift` samples TDO, but nothing is ever pushed.

## pncheck (`check_text(text, PRESETS["feat-safe"])`)

```
states 826, dead markings 0, pin waits 34
PASS 1-safety, pin-driver exclusion, counter-action exclusion,
     channel-action exclusion, deadlock freedom, home {IDLE}
```

## Timing (H = 4 clocks, const in jtag.pn)

- TCK high is 4 clocks (80 ns). TCK low is at least 4 clocks (80 ns), in the reset loop. In Shift low is 5 clocks. The minimum period is 8 clocks (160 ns, 6.25 MHz), against a 10 MHz limit.
- TDI changes 1 clock after TCK falls. TMS changes on the TCK fall, or 1 to 2 clocks after it. Neither ever changes on a rising clock: setup is at least 3 clocks and hold at least 4.
- TCK can stop low in the middle of a scan, at a byte boundary, while the net waits for the host's next byte. 1149.1 allows this: TCK may stop at 0 indefinitely. The timing limits set no maximum period.

## How I checked the waveform

I wrote my own decoder, `check_trace.py`, from TASK.md. It replays the 16-state
TAP machine on every rising TCK edge in the `run_handin.py --trace` output, and it checks:
- the first 5 rises have TMS=1
- TMS/TDI never change on a rising clock
- the minimum period, high and low times
- no Pause state, and no Test-Logic-Reset after the start
- TCK is low at the end
- the decoded scans (reg, bits, tdi with LSB first) equal the messages exactly

Results on the model (fast core):
- the TASK.md example plus a 1-bit DR scan: passed
- 40 random messages: passed
- 200 random messages: passed. These include n = 1, 2, 7, 8, 9, 16, 17, 64 and 256, with all-0 and all-1 values.
- 300 DR scans of 256 bits: passed, 2.68 M clocks, under the 4 M limit

The plain Python core gave a byte-identical trace on the 40-message set.
Every run reported "host rule: OK".

## Hard, missing or unclear

- **Speed limit on message count.** The whole run must fit in 4 M clocks. A worst-case message (DR, 256 bits) costs about 8,900 clocks, mostly host SPI time, so roughly 440 such messages fit. If the hidden test sends many more maximum-length messages, it would run out of time.
- **Decision on the length.** I write `n & 0xFF` into a counter reload register. TASK.md allows COUNTER writes, and I read that as splitting the 9-bit length field into bytes, not host computation. I chose this rather than having the host send n-1.
- **Decision on mid-scan pauses.** TCK pausing low inside a scan while a byte is late is legal under 1149.1 (TASK.md cites 4.2). I assumed the judge's decoder does not time out.
- **Manual §5.3 / kit docstring.** It was unclear whether TMS=high from the `pin` line reaches the pad before the net's first edge. It does: `load()` writes PIN_OUT before RUN. The model trace confirms it.
- **Manual §7.1.** It says the `in` pin defaults to pin 0. On a TX-only channel that means `shift` silently samples whatever is on uio 0 (here TDO). That is harmless, but the manual could say so.
- **Manual §9.5.** It does not say how many bytes a TX FIFO holds, only full and empty flags. So the host can only know "1 free" or "4 free". I used both.
- **Manual §3.2/§4.** The age/after rules were exact, and the model matched my hand counts.
- **Sandbox.** Shell heredocs fail in this sandbox, so my message generator lives in `.tmp/gen.py`.
