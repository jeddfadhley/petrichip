# Every library net on the shipped Verilog

**All 20 nets that fit the shipped chip and have pins behave as the model does, on every clock compared. Every row of every net fired.** This is simulation only.

Each net is loaded through the SPI pads of `src/tt_um_petrichip.v` under Verilator, by `host/petrichip.py`. From the start on, the Python model (`sw/petri/model.py`) gets the same input pins. All outputs and output enables are compared on every clock. Bytes go in and out as SPI frames, and every word read is compared. At the end the host stops the net and reads the marking, faults, counters, FIFO flags, received bytes and `FIRED`.

| Net | Clocks | Rows fired | Stimulus |
|---|---|---|---|
| `uart_tx` | 11,347 | 4 of 4 | 12 bytes back to back |
| `uart_rx` | 23,156 | 8 of 8 | 30 frames with glitches, bad stop bits and 2% rate error |
| `spi_ctrl` | 15,551 | 7 of 7 | 5 transfers of 1 to 8 bytes, device replies |
| `spi_dev` | 63,308 | 10 of 10 | 26 transfers, each way to end one, with and without replies |
| `i2c_ctrl` | 12,030 | 16 of 16 | 6 writes, clock stretching, refused bytes |
| `i2c_timeout` | 46,338 | 21 of 21 | SCL stuck in three places, SDA stuck, NACK then stuck |
| `ws2812` | 17,498 | 10 of 10 | 2 LED frames |
| `onewire_reset` | 103,904 | 6 of 6 | one reset with an answer, one without |
| `two_senders` | 38,584 | 8 of 8 | two queues, full together, then random |
| `bridge_uart_spi` | 22,968 | 15 of 15 | UART with glitches and bad stop bits; SPI device |
| `modbus_rx` | 32,204 | 14 of 14 | 6 frames, glitches, bad stop bits |
| `four` | 27,539 | 35 of 35 | all four protocols at once, with errors |
| `drums` | 17,072 | 14 of 14 | none needed: 5 bars at L = 600, 5 at 1200 |
| `fair_senders` | 27,054 | 10 of 10 | two queues, full together, then random |
| `gpib_talker` | 21,740 | 11 of 11 | 40 bytes to 3 listeners of different speed |
| `i2c_ctrl_rw` | 92,631 | 36 of 36 | 9 transfers: reads, writes, stretching, repeated START, NACK |
| `i2c_referee` | 23,592 | 38 of 38 | 23 stretches of legal and faulty I2C traffic |
| `i2c_referee_36` | 23,592 | 36 of 36 | 23 stretches of legal and faulty I2C traffic |
| `railway` | 24,080 | 14 of 14 | two trains and random buttons |
| `token_ring` | 153,584 | 8 of 8 | three chips in a ring, 5 runs |
| `uart_spi_bridge2` | 37,059 | 28 of 28 | UART that obeys CTS_N; glitches and bad stop bits |

The folders hold 24 `.pn` files. `uart_spi_bridge4` needs a larger core. `gpib_bus` and `token_ring_system` have no pins. `i2c_referee_36` is a smaller `i2c_referee`, so it is in the table but not in the 20.

**Token ring.** Its input TIN is pin 12, which is also the host's chip select. So the ring needs a switch on that pad.

- *Quiet host, 4 runs.* The host loads each chip, queues up to 4 bytes, starts it, and lets go of the pad while it is low. The chip that holds the token starts last. Every byte arrived intact and no two chips drove the line.
- *Ordinary frames break the ring.* A frame ends with chip select high, and a waiting chip takes that for a token. With ordinary start frames, 3 chips held a token at once. `host/petrichip.py` ends its frames this way, so it cannot start a ring. One status read in a running ring made a second token. Both times two chips drove the line together.
- *A host can feed a running ring if it leaves chip select to TIN.* It sends one write in each gap between token pulses. With W = 440 the gap is at least 229 clocks and a write takes 200. All 30 bytes arrived. With the file's W = 8 the gap can be 13 clocks, which is too short.

`uart_spi_bridge2` receives on the same pad. A UART line rests high, as chip select does, and SCK stays still, so it only needs a quiet host.

**Controls.**

- *One bit cleared in a loaded row, three per net:* 56 of 60 noticed. Two of the missed four are guards that another row makes redundant here (`uart_rx`, `spi_ctrl`). The other two shorten a wait in `onewire_reset` by one clock, and no pin moves when it ends.
- *Rows loaded into the chip only, or into the model only:* 40 of 40 noticed.
- *A model with one changed rule:* waits one clock longer, noticed by 19 nets. A row that lost a conflict fires too, 4 nets. `fall` needs only a low level, 4 nets. The other nets behave the same under the changed rule with this traffic.

**Limits.**

- The partners were written here, most of them for `sw/tests`. `OUTSIDE-DECODERS.md` has the runs with decoders from elsewhere.
- A shift of one clock that moves no pin can go unseen, as those two bits show.
- Bit rates are mostly faster than the files' own, to keep the run short.
- The host asks the model when a FIFO has room or data. A real host polls the flags.
- Row contents cannot be read back from the chip.

**Run it.** `python3 scripts/all-nets/run.py` needs Verilator and pytest. It takes about 70 seconds with two processes, after a build of about 20. The log is `evidence/all-nets/run.txt`.
