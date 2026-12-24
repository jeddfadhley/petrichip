# Head to head: plan, fixed before any solution was written

24 December 2026. The question: "The board this chip plugs into already has a
microcontroller with programmable I/O. Name one protocol job your chip does
that it cannot."

## The two machines

| | This chip (`feat-safe`, the shipped preset) | RP2350 | RP2040 |
|---|---|---|---|
| Clock | 50 MHz | 150 MHz | 133 MHz; 200 MHz certified by SDK 2.1.1 at 1.15 V |
| Reactive parts | 40 rows (24 timed), 32 places, 8 counters, 4 channels | 12 state machines (3 blocks of 4) | 8 state machines (2 blocks of 4) |
| Program store | 40 rows | 32 slots a block, 96 in all | 32 slots a block, 64 in all |
| Beside it | nothing: needs a host to load it and feed bytes | 2 cores, 16 DMA channels, CRC sniffer, 12 PWM slices | 2 cores, 12 DMA channels, CRC sniffer, 8 PWM slices |

The verdict is against the **RP2350**. The Tiny Tapeout guide names an RP2350B
on the latest demo board. The RP2040 is on older boards and is a second column.
The PIO side may use every part above, including both cores.

## Jobs

Times are at the pins. Both sides get the same stimulus in nanoseconds.

| # | Job | Requirement | Test |
|---|---|---|---|
| 1 | UART sender | 8N1, 1 Mbaud, bytes from a queue, back-to-back frames | decode random bytes; every bit 1 us within 1% |
| 2 | Frame with a checksum | 32 bytes on the UART, then their CRC-16/CCITT, sent with no help from outside the machine | decode; compare with a separate CRC routine |
| 3a | Watchdog on 12 lines | each line has its own limit (20 us to 1 ms). A line that has not changed level for its limit, high or low, raises one ALARM and can be named. Never early; at most **1 us** late | random edges, all 12 lines, including edges close to the limit and at once |
| 3b | The same, tight | at most **100 ns** late | same |
| 4 | Two senders, one wire | two independent byte queues, one UART wire. Frames never overlap; a waiting byte starts within 2 frame times; no wasted turn when the other queue is empty; and an exhaustive check covers **every** arrival timing | random and greedy traffic; the exhaustive check; a broken version that the check must catch |
| 5 | Referee and talker | watch an I2C bus and flag START inside a byte, data change while SCL is high, a NACK, and SCL stuck low, **while** a UART sender runs on the same machine | legal traffic and injected faults at about 1 MHz SCL; back-to-back UART bytes |
| 6 | Multi-way handshake | GPIB three-wire talker with three listeners of different speeds; DAV never falls unless all are ready; data settled 160 ns first | random bytes and listener delays; no listener present |

Jobs 1 and 2 were chosen because PIO should win them. Jobs 3 and 4 were chosen
because they should suit a net: many waits at once, and a shared token.

Nets: 1 `uart_tx`, 4 `fair_senders`, 5 `i2c_referee` + `uart_tx`, 6
`gpib_talker`, all as they are in `nets/`. Job 3 needs a new net; a watchdog is
not a named protocol, so it may be written.

## Measures

For each job and side: does it work; the largest share of any one resource it
uses; the worst reaction in ns; what happens on a clash; what can be checked
before running and by which tool; program size. Every figure is marked
**M** measured in simulation, **D** computed from the datasheet, or **E** estimated.

## Rule for the winner

1. A side that misses the requirement loses.
2. If both meet it, compare the largest share of any one resource. Half or less
   of the other side's share wins. Otherwise it is a tie.
3. Faster reaction and ready-made checking are reported. They do not change the
   winner, unless the requirement asks for them (3b, 4).
4. A job answers the judge only if the RP2350 cannot do it with **all** its
   parts. If we merely failed to find a way, we say that.
5. The chip needs a host for every job, and the host is that microcontroller.
   This is not counted in the share, which favours the chip. It is stated.
6. If the requirement turns out to be decided by a number we picked (such as
   100 ns), say where the line lies instead of claiming a win.

## Predictions

| Job | Prediction | Why |
|---|---|---|
| 1 | PIO | 4 published instructions, 1 state machine of 12 |
| 2 | PIO | the chip has no sum or XOR; the DMA sniffer computes this CRC |
| 3a | PIO side, on one core | a polling loop over 12 lines should take well under 1 us |
| 3b | RP2350: tie, both machines full (12 of 12 state machines; 24 of 24 timed rows). RP2040: the chip wins | the RP2040 has 8 state machines; its cores should be too slow for the other 4 lines |
| 4 | PIO | two state machines passing IRQ flags; 2 of 12 against 2 of 4 channels. It will need a checker that we must write |
| 5 | PIO | from the published row counts, 38 + 4 = 42 rows do not fit in 40 |
| 6 | PIO | one short program; the wires do the joining |

Overall prediction: **no job that the RP2350 cannot do.** The most likely honest
difference is the ready-made check, not a capability.

## Method

- Nets: `sw/petri/model.py`, and the RTL in lockstep for the new net.
- PIO: no emulator is installed here and nothing may be installed, so a small
  cycle-accurate one is written from the RP2350 datasheet, chapter 11, and
  checked against programs published there and in pico-examples.
- Cores: C compiled for the Cortex-M0+ by the clang already on this machine, run
  on a small instruction model with the M0+ cycle counts. DMA is modelled as
  bytes that arrive, with latency from the datasheet.
- Known before this plan: the row counts in `nets/README.md`, the bounds in
  `nets/demos/README.md`, the datasheets. No solution or timing had been run.
