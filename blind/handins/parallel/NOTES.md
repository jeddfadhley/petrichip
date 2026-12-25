# parallel (IEEE 1284 compatibility mode, host/forward) — notes

## Claimed grade: pass

The net produces all the signalling: it waits for Busy, puts the byte on D0-D7,
times the setup, the nStrobe pulse and the hold. The host only pushes each
message byte into D0_FIFO (one host word per byte, so n words against a limit
of n+4). It reads STATUS, which is free, to wait while the FIFO is full
(`bench.send`). finish() writes nothing. It reads D0_CFG and MARK until the
TX FIFO is empty and the net is back in IDLE.

## Resources (feat-safe)

- Places: 12 of 32 (IDLE, S0..S7, SETUP, LOW, HOLD)
- Rows: 12 of 40. 3 of them are delayed (SETUP->LOW, LOW->HOLD, HOLD->IDLE, in
  timed slots 0-2). 9 are immediate (slots 24-32).
- Counters: 0
- Channels: 1 (channel 0, lsb, TX only)
- Pins: outputs 0-7 (D0-D7, `low`, drive on from load), output 8 (nStrobe
  = uo_out[0], `high`), input 8 (Busy = ui_in[0]). nAck is not used (TASK.md
  only requires waiting for Busy low).

## How it works

- `IDLE -> S0 when BUSY low do load TX` waits for a byte and for Busy low.
- `S0..S7`: each row does `Dk data TX, shift TX`, so bit k goes to pin k, one
  pin per clock (lsb channel: the end bit is bit 0 and shift moves right). I
  used one row per pin because a row has only one data action and one channel,
  and this keeps the host at one word per byte.
- `SETUP -> LOW when BUSY low after TS-1`: nStrobe falls TS = 50 clocks (1 us)
  after the last data pin was written.
- `LOW -> HOLD after TP-1`: nStrobe is low for 50 clocks (1 us).
- `HOLD -> IDLE after TH-1`: the data stays for at least 50 clocks after
  nStrobe rises. By construction that is at least 51 clocks, plus any time
  spent waiting for Busy. The smallest hold I measured was over 100 clocks,
  because the host's pushes were slower.
- setup() calls `bench.reset(start_high=True)`, so nStrobe is high from
  clock 0 and has no falling edge before the first byte.

## pncheck (check_text, PRESETS["feat-safe"])

states 12, dead markings 0, pin waits 2. Every check PASSes: 1-safety,
pin-driver exclusion, counter-action exclusion, channel-action exclusion,
deadlock freedom, and home-state {lpt.IDLE}.

## How I checked the waveform

- `.tmp/test.py`: my own judge. It runs the hand-in through `kit/blindkit.run`,
  which applies the same host-word rule the runner uses. The printer model is
  on ui_in[0]/ui_in[1] and follows TASK.md: Busy rises 5 clocks after nStrobe
  falls, a random 25-1000 clock processing time (sometimes always 1000), nAck
  low for 250 clocks, then Busy low 25 clocks later. It counts any strobe
  while Busy is high. The checker records every clock and checks:
  - the decoded bytes (D0-D7 at each nStrobe fall) equal the messages
  - data setup ≥ 37.5 clocks
  - pulse width between 37.5 and 25,000 clocks
  - no data change while nStrobe is low or within 37.5 clocks after it rises
  - Busy is low on the clock of the fall and the clock before
  - nStrobe is high at clock 0
  - every hold completes inside the trace

  Result: 40 random seeds (1-8 messages, 1-40 bytes, repeated bytes 0x00/0xFF
  included) all OK, host rule OK, no ignored strobes.
- `.tmp/margins.py`: the same checks on the fast core and on `--core plain`
  (model.py). Both give identical results: setup 50 min, width exactly 50,
  hold 345 min (with the printer model). The last rise is about 10,600 clocks before the end of the trace.
- `kit/run_handin.py parallel .tmp/m.json --trace .tmp/t.txt` (no printer, so
  Busy stays low, which is the fastest case): host rule OK, the decoded bytes
  are correct, setup 51-55, width 50.

## Hard, missing or unclear in the manual; decisions

- §5.1/§5.3: there is no worked example of a pin whose input and output are
  different pads under one index. I declared `pin NSTB = 8 high` and
  `pin BUSY = 8` as §5.1 allows. It works on the model.
- §7: the manual has no parallel-output pattern (a byte onto 8 pins at once).
  I decided to serialise the byte across the pins with `data`+`shift`, one pin
  per clock. The data lines settle over 8 clocks, which TASK.md allows because
  setup counts from the last change.
- I decided to wait for Busy low before putting the byte on the lines (the
  TASK.md order). I also guard the strobe row on Busy low, as a second
  safeguard: the synchroniser's 2-clock delay is harmless because only our
  strobe can raise Busy.
- I chose 50 clocks (1 us) for setup, width and hold, against 37.5. This
  leaves margin and costs little next to the printer's ≥ 6 us busy time.
- The bench docstring says ui devices "idle high until the device speaks". I
  assumed the judge's printer drives Busy low from its first clock. If Busy
  were briefly high at the start, the net would only wait.
- nAck is ignored. TASK.md says the next byte may start as soon as Busy is low.
