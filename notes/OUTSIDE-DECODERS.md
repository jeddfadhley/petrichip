# Library nets read by decoders nobody here wrote

24 Dec 2026. Simulation only, never hardware.

Net versions: everything before the last section ran on the first published nets, those of commit d4ece4a, with `gpib_talker` at S = 100. Three nets were corrected afterwards. The last section has their runs. Other commit numbers here and in the logs belong to the development history, which is not in this repository.

**What was done.** Each net but two (`token_ring`, and `uart_spi_bridge4`, which needs the `big` core) was loaded over the host SPI pins into the shipped Verilog (`src/petrichip_core.v`, feat-safe) and given random messages. Bytes went in one at a time, at least 204 clocks apart. The pins were recorded on every clock at 50 MHz and read by Ubuntu 24.04's own `sigrok-cli` 0.7.2 with `libsigrokdecode` 0.5.3. `dpkg --verify` found no changed file in those packages.

**Result.** Every message in the table was decoded as sent: 28 decodings of 19 nets. In each, ten copies with one wrong bit in one random message were all noticed. A copy with every line held still gave no messages, so a decoder that read nothing could not have passed.

| Net | Decoder | Sent = decoded | Damage noticed |
|---|---|---|---|
| `uart_tx` | uart | 100 bytes | 10/10 |
| `two_senders`, `fair_senders` | uart | 100, 100 bytes | 10/10 each |
| `token_ring` (three chips, Python model, B = 434) | uart | 60 bytes | 10/10 |
| `spi_ctrl` at 1 MHz (H = 25) | spi, MOSI and MISO | 60 frames of 4 bytes | 10/10 each |
| `spi_ctrl` at 3.1 MHz | spi, MOSI and MISO | 100 frames | 10/10 each |
| `i2c_ctrl`, `i2c_timeout` | i2c | 50, 50 transfers | 10/10 each |
| `i2c_ctrl_rw` (reads, repeated START) | i2c | 50 transfers | 10/10 |
| `ws2812` | rgb_led_ws281x | 50 frames of 1 to 4 LEDs | 10/10 |
| `onewire_reset` | onewire_link | 50 resets, with and without an answer | 10/10 |
| `gpib_talker` (S = 100) | ieee488 | 100 bytes, inverted (see below) | 10/10 |
| `bridge_uart_spi`, `uart_spi_bridge2` (B = 434, H = 300) | spi | 100, 100 bytes | 10/10 each |
| `uart_spi_bridge4` (B = 434, H = 300; `big` core: too large for the shipped one) | spi | 100 bytes | 10/10 |
| `four` (four protocols at once) | uart, spi MOSI, spi MISO, i2c, uart in | 50 each | 10/10 each |
| `uart_rx` | uart | 100 bytes | 10/10 |
| `spi_dev` | spi, MISO and MOSI | 60 frames | 10/10 each |
| `modbus_rx` | modbus on uart; uart | 50 frames; 473 bytes | 10/10 each |
| `i2c_referee` | i2c | 60 transfers | 10/10 |

**Receiving nets** were driven by free PyPI packages, installed on the GitHub machine only: cocotbext-uart, cocotbext-spi, cocotbext-i2c, and minimalmodbus for the Modbus frames. What the chip gave its host equalled what sigrok read on the same wire: `uart_rx` 100 bytes, `four` 50 bytes, `spi_dev` 143 bytes, `modbus_rx` 50 frames with the right ends. `i2c_referee` raised its alarm on exactly the 12 transfers of 60 where sigrok saw an unanswered address. The I2C controllers talked to the cocotbext-i2c memory, and its contents matched after each run.

## What went wrong, and one thing to know

- **GPIB bytes are inverted.** GPIB is active low, so a real instrument reads the complement of the byte the host loads. The net's own comment says it puts the bits on the wire as levels. The table compares with the complement. A host must invert each byte first. The demo README says so now.
- **First runs.** One run stopped because this sigrok-cli lacks an option. In the next, two cases failed through mistakes in this test: a wrong annotation name for 1-Wire, and a host that pushed one byte into a full FIFO, which left `i2c_ctrl_rw` waiting. No net was changed.

## What the project still checks only with its own reference

- `gpib_bus`, `token_ring_system`: checker-only nets with no pins.
- `railway`, `drums`: no standard protocol, so no decoder exists.
- 1-Wire presence pulses and GPIB listeners: written here, as no free one was found. Sigrok judges the wires, not those partners.
- Clock stretching, the `i2c_timeout` stuck-bus timeout, and the referee's other faults (START or data change inside a byte, SCL held low): the outside I2C parts never do these.
- `uart_rx` and `modbus_rx` with glitches, bad stop bits or a wrong bit rate; the `spi_dev` echo when it has no reply.
- Exact clock counts: sigrok accepts a range of timings.

## Run it again

`evidence/outside-decoders/ci.sh` on Ubuntu, through `.github/workflows/outside-decoders.yaml` (started by hand, about 16 minutes). Logs are in `evidence/outside-decoders/log/`; `results.json` has the exact sigrok-cli command for each row. The recordings came from two runs, the second for `i2c_ctrl_rw`.

# Recordings of real devices, replayed into the simulated nets

This is a replay of recorded signals into simulated hardware. It is not a hardware test of the chip.

**The plan, committed before any replay.** The recordings come from the sigrok project's `sigrok-dumps` (commit 0ad13477). Its README releases them into the public domain "unless noted otherwise". They are used on GitHub's machine only and are not copied here.

- **Which ones.** Every recording that sigrok's own decoder tests (`sigrok-test`) give to its uart, spi, i2c or modbus decoder, with the pins, rate and polarity written in those tests. Nobody here picked one. A recording is left out only for a limit of the net that its documentation already states, or for want of a usable time base. The full list, with the reason for each one left out, is `evidence/outside-decoders/replay/chosen.tsv`, made by `choose.py`: 206 cases to run.
- **How much.** From 1 ms before the first change on the chosen lines, for at most 0.5 s. The last level is then held for 10 ms.
- **How.** The feat-safe Verilog runs at 50 MHz and is read by a host on its SPI pins. Each level appears at the first clock at or after its sample. UART and Modbus nets get B for the recording's rate. The referee's SCL-low limit is the longest it allows, 65,536 clocks (1.3 ms). `modbus_rx` runs with a 25 MHz clock, because at 9600 baud its gap does not fit at 50 MHz.
- **What counts as the same.** For `uart_rx`, `spi_dev` and `modbus_rx`: every byte equal to sigrok's reading of the same samples, leaving out bytes sigrok marks with a bad stop bit. For Modbus the frame ends must agree as well. For the referee: an alarm for every fault on the bus and no other.

**Results.** All 206 chosen cases ran and none was dropped. 172 of them are captures from devices. 34 are files whose path says they were made by software. A case is one line of one recording, so an SPI recording usually gives two. None of the 71 README files in the collection states another licence.

| Net | Same as sigrok | Of those, from devices | Compared | Time resolution of the recordings |
| --- | --- | --- | --- | --- |
| `spi_dev` | 52 of 89 | 35 of 70 | 58,087 bytes in the 52 | 1 ns to 1 ms |
| `uart_rx` | 71 of 74 | 56 of 59 | 11,013 bytes in the 71 | 10 ns to 10 us |
| `modbus_rx` | 7 of 7 | 7 of 7 | 1,339 bytes, 82 frames | 250 ns to 1 us |
| `i2c_referee` | 34 of 36 | 34 of 36 | 78 alarms in the 34 | 83 ns to 5 us |

**SPI, 37 cases that differ.**

- *A real limit of the net (1 case, `adns5020`; also 2 bytes in each of 2 others).* If the clock rests high and chip select rises before it falls, `spi_dev` drops the last byte of the transfer and raises no flag. The corrected net keeps it. It lost 403 of 806 bytes, every second one. The net is documented as mode 0. sigrok's test calls this recording mode 0 too, and sigrok reads it.
- *Too fast (36 cases).* In 32 the shortest clock level is under 120 ns, the 6 clocks the net needs; bytes lost in the net and bytes lost at the host were not separated. In the other 4 (167 and 300 ns) the net is within its limit but the host cannot empty the 4-byte FIFO in time. The overrun flag was raised in all 36. Played slower (3 to 80 times, first 20,000 changes), all 36 give sigrok's bytes, apart from the clock-high bytes above and one last byte in 2 of them where the 20,000-change cut falls inside a clock pulse.
- Two of the 52 that agree (`nrf905`) contain no bytes in the half second used, so they show nothing.

**UART, 3 differences.**

- `stm32f105`, 8 Mbaud: B rounds to 6 (4% off) and the host overruns. Played 32 times slower, the 6,219 bytes compared are the same.
- `dmx 500khz_all_85`, 2 samples a bit: one start bit was recorded half a bit long. sigrok reports a bad stop bit there; the net reads 55, the value the file's name gives.
- `amulet_lcd/bootup`: contact noise at power-up. sigrok reads two bytes FF from pulses far shorter than a bit; the net ignores them.

**I2C referee, 2 differences.** In `cat24c256` and `rding_temper` SCL and SDA often change in the same sample (1 us and 0.5 us apart), so the recording does not say which came first. As recorded, `cat24c256` raises 103 alarms for 159 refused bytes. With SDA placed a quarter sample after SCL, the alarms match the faults one for one: 159 and 35. `rding_temper` raises the right 35 alarms as recorded; our first reading of its bus was the wrong side.

What the first round never exercised:

- *Refused bytes.* sigrok sees them in 7 recordings. Outside `cat24c256`, 21 alarms answer them. The referee raises one alarm per transfer: in the two `mlx90614` recordings, 24 refusals in 8 transfers give 8 alarms.
- *Stuck clock.* 5 recordings hold SCL low past the 1.3 ms limit, 8 times in all, up to 127 ms. All 8 raised the alarm.
- *Clock stretching.* 7 recordings have some SCL lows of 52 to 335 us, 8 or more times the usual length, and none of these set off the time limit. Two wires do not show who holds the clock, so this is probable stretching, not proven.
- *SDA moving in the ninth clock.* The three `rding_temper` recordings and two EEPROM power-ups raise this alarm. In the one place looked at closely, the stop comes during the acknowledge clock. sigrok calls it a plain Stop; the referee is stricter.

**What this does not show.**

- sigrok has no alarm for a stuck clock or a late SDA change. Those were checked against our own reading of the two lines, written with the referee's rules in view.
- Modbus frame ends were checked against gaps between sigrok's bytes, not sigrok's Modbus decoder. 62 of the 82 frames have a right CRC. (Most of the rest were joined messages: see the last section.)
- Each recording was used for at most half a second. The replies the nets would drive were not checked, because a recording cannot answer back.

**Corrections made after the first run.** The first run gave 19 of 74 for UART: our test host stopped before reading the last byte of a recording. That was fixed and every UART and SPI case was run again. The nets, the list and the pass condition did not change. Logs of all three runs are in `evidence/outside-decoders/replay/log/`. GitHub time: 45 minutes.

# The three corrected nets, old and new

`spi_dev`, `modbus_rx` and `gpib_talker` were corrected after the replay above and a tolerance study. Everything above this heading describes the old nets. Same recordings, same RTL, still a replay into simulated hardware. No case got worse.

| Check | Old net | Corrected net |
| --- | --- | --- |
| `spi_dev`, cases the same as sigrok | 52 of 89 | 53 of 89 |
| of those, from devices | 35 of 70 | 36 of 70 |
| `adns5020`, bytes delivered (sigrok reads 806) | 403 | 806 |
| `dualioreads` played 80 times slower, bytes delivered, each line (sigrok reads 950) | 948 | 950 |
| `modbus_rx`, cases the same as sigrok | 7 of 7 | 7 of 7 |
| Modbus frames with a right CRC | 62 of 82 | 99 of 101 |
| First round: `spi_dev`, `modbus_rx`, `gpib_talker` | 7 of 7 checks | 7 of 7 checks |

- **Still different: 36 SPI cases.** They are the same 36 that are too fast for the net or its host. They deliver the same number of bytes as before and all raise the overrun flag. Played slower, 34 match in full. The other two differ by one last byte, where the 20,000-change window ends inside a clock pulse.
- **The old Modbus 7 of 7 hid a fault.** The net and our comparison both waited for 3.5 characters of silence. The four `flowmeter` recordings have shorter pauses between messages, so both joined messages together. The CRC showed it: 20 of 82 frames were wrong, 19 of them in those four.
- **What changed in the comparison, committed before the run (79e6e2c2).** It now splits sigrok's bytes at 2.5 characters, as the corrected net does, and sets GAP = 55*B/2, the net's rule up to 19200 baud. By the old 3.5-character split, the four `flowmeter` cases would differ. The limit again follows the net, so the CRC is the independent evidence.
- **The two frames still wrong** are in `flowmeter_target_20liter` and in the `wizmodbus` line with 22 bad stop bits. sigrok marks bad stop bits in both, and those bytes are missing from the frames.
- **The Modbus clock is still 25 MHz.** At 50 MHz the wait at 9600 baud does not fit.
- **GPIB.** The first round already ran with S = 100, so what is new there is only the wait before DAV is released. sigrok reads all 100 bytes, active low, as before.

Logs: `replay/log/fourth-run-corrected-nets.txt` and `log/decode-corrected-nets.txt`. GitHub time: 17 minutes.

**Run it again.** `.github/workflows/outside-replay.yaml`, started by hand, now runs only the 96 cases of `spi_dev` and `modbus_rx`, the corrected nets. With its `ONLY` list empty it runs all 206, on the nets as they are now.

**A fault in the script, repaired after these runs.** `replay/ci.sh` could not report a crash or the time limit, because a pipe hid the exit code. So we read the logs again. The first run has a line for each of the 206 cases, the second for its 168 and the fourth for its 96. No line reports a crash. Each of these logs ends with the totals, which are printed after the last case, and the totals match the lines. The third run, a list of single checks, reaches its last line too. We found no failure that had been hidden.
