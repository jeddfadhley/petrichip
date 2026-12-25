# SWD host on PetriChip (feat-safe): notes

## Grade claimed: **pass**

The net (`swd.pn`) makes all of the signalling: SWCLK, the start, stop and park bits, the
request parity and the write-data parity (worked out in places, as each bit goes out),
the turnaround and release windows, the 52-cycle line reset and the idle cycles. The host
only packs the message's fields into bytes and computes nothing about the protocol:

| message | host words | bytes |
|---|---|---|
| reset | 1 (limit 5) | D0 ← `0x00` |
| read  | 1 (limit 5) | D0 ← `1 \| ap<<1 \| rnw<<2 \| addr<<1` |
| write | 5 (limit 9) | the same header byte into D0, then `data` into D1, least significant byte first |

`addr` is the register byte address as given (0/4/8/12), so A[2] and A[3] land in header bits
3 and 4. Bit 0 says "transfer" (1) or "line reset" (0). `rnw` is just `op == "read"`.
`finish()` makes no writes: it reads `D0_CFG` and `MARK` until the header FIFO is empty and
the net is back in `IDLE`, which happens only after the last idle cycles.

## Resources

- Places: 22 of 32 (`CLO CHI TICK DONE`, the FSM `IDLE SEL LR AP RW AD STOP PARK RREL WREL DATA NB DPAR IDL`, the parity `PE PO` and the op flags `RDF WRF`).
- Rows: 35 of 40. Delayed rows: 2 of 24 (the two SWCLK rows). The other 33 are undelayed, so 17 of them spill into timed slots. Correctness does not depend on slot order: the rows that leave any one place have guards that exclude each other.
- Counters: 7 of 8 (cA 2, cR 51, cRd 38, cW 5, cB 5, c8 8, cI 9).
- Channels: 2 of 4 (D0 header, D1 write data, both `lsb`, `in` = SWDIO). No bridge.
- Pins: SWCLK = pin 8 (`uo_out[0]`, starts low). SWDIO = pin 0 (`uio[0]`), driven low from load, `release` in the released windows.

## How it works

- **Clock net**, free-running: `CHI -> CLO TICK after 25` drops SWCLK (high phase 26 clocks).
  `CLO DONE -> CHI after 24` raises it (low phase 2+24 = 26 clocks). SWCLK = 52 clocks =
  961.5 kHz.
- **Data net**: every row that consumes `TICK` stands for one SWCLK cycle. It fires 1 clock
  after the falling edge, sets SWDIO for the coming rising edge and gives back `DONE`.
  Rows without `TICK` (byte loads, loop exits) fire in between. `IDLE TICK -> IDLE DONE when
  H empty` keeps the clock turning as idle cycles (SWDIO low) between messages.
- Per transfer: start, APnDP, RnW, A2, A3, parity, stop, park (edges 1-8). For a read, released
  for edges 9-46; for a write, released for edges 9-13, then data at 14-45 and parity at 46.
  Then 9 idle cycles. Line reset: 52 high cycles, then 9 idle cycles.
- Parity: one token in `PE` or `PO`. Each row that sends a 1 swaps it, and the parity row sends
  it and leaves `PE`.
- `RnW` is kept in `RDF`/`WRF` when it is sent, and `PARK` branches on it.
- Byte boundaries: the 8th bit row is followed by the TICK-less rows `DATA -> NB` (dec cB) and
  `NB -> DATA` (load D, reload c8), well before the next falling edge. So `load` never shares a
  row with `data` (manual 3.5).

## pncheck (check_text, PRESETS["feat-safe"])

```
states 633, dead markings 0, pin waits 83
PASS 1-safety, PASS pin-driver exclusion, PASS counter-action exclusion,
PASS channel-action exclusion, PASS deadlock freedom,
PASS home-state reachability: home {CLO DONE IDLE PE}
```

## How I checked the waveform

- `.tmp/decode.py` is my own decoder and checker, written from TASK.md. It works on the trace
  from `kit/run_handin.py --trace`. No target is attached there, so a released SWDIO reads high
  through the pull-up. It samples SWDIO at every SWCLK rise and checks:
  - every phase is at least 25 clocks;
  - every host-driven bit is steady from rise-1 to the next fall, inclusive;
  - request framing and parity;
  - SWDIO never low from after the fall that follows edge 8 to the fall after the last released edge;
  - the write data parity;
  - at least 8 idle cycles before every request or line reset, and after the last message;
  - at least 50 high cycles and then at least 2 idle cycles for a line reset.
  It then compares the decoded messages with the messages sent.
- Runs: 60 mixed messages; 80 writes only; 80 resets each followed by a DPIDR read; 130 corner
  cases (every ap/addr, data 0, all ones, 1, 0x80000000, 0x55.., 0xAA..). All gave ALL CHECKS
  OK and host rule OK. A 1200-message mix took 3,512,220 clocks (limit 4,000,000) and also
  passed. Every SWCLK phase was exactly 26 clocks in every run: the host keeps the FIFOs ahead
  of the wire, so the clock never stretches.
- `--core plain` gives a trace byte-identical to the default C core (60-message run).
- I could not check against the target model, which is not in the kit, or the RTL.

## Hard, missing or unclear in the manual, and what I decided

- **Throughput.** The run is wire-bound at about 56 SWCLK cycles (≈2,900 clocks) per message,
  plus about 50,000 clocks to load. TASK.md does not say how many messages the judge sends.
  With 1200 messages, the most I tried, the run fits in 4M clocks. I kept 1 clock of margin
  per phase (26, not 25) rather than speed up.
- **"Steady until the next falling edge"** (TASK.md rule 2/3): it is not clear whether a
  change on the same clock as SWCLK falling counts. I decided to change SWDIO one clock after
  SWCLK falls, which is safe under either reading.
- **Idle count.** I send 9 idle cycles rather than 8, as margin in case the judge counts one
  differently.
- **Manual §3.2 / §10.2.** The low phase is 2+N clocks for `CLO DONE -> CHI after N`, because
  DONE arrives one clock after CLO. I had to work this out from rules 1-2 of §4. The model
  confirmed it.
- **Manual §3.5** (`load` + `data` in one row sends the old bit). This forced the TICK-less
  reload rows between bytes. The manual covers it well. A short note on "doing bookkeeping
  between clock events" would help.
- **Manual §8.6.** With more than 16 undelayed rows, some spill into timed slots. I made every
  conflict guard-exclusive so that priority does not matter.
- **Host-side packing.** I decided that a header byte with `op` as two bits (transfer / RnW)
  and `ap`/`addr` at fixed positions is "fields as given, split into bytes". The host computes
  no parity, start, stop or park bits and no timing.
- **The heredoc in my shell** could not write to the system temp folder. That is not a chip
  issue, so all scratch scripts are in `.tmp/`.
