# Tolerance of the listening nets

Net versions: the nets measured are the first published versions, those of commit d4ece4a. Shortfalls 1 to 3 below, and the NDAC spike, are fixed in the later versions of `modbus_rx` and `gpib_talker` now in `nets/`. `spi_dev` also changed later, to store a last byte that ends with the clock high. Its speed limit is the same.

Measured on 24 Dec 2026 by an AI agent, on the model of the shipped chip (`feat-safe`). All of it is simulation. The standards and the predictions were written and committed before any run: `evidence/tolerance/PREDICTIONS.md`. The commits that show this order are in the development history, not in this repository. It defines each disturbance and quotes the clauses. One clock is 20 ns.

## Shortfalls

1. **`modbus_rx` joined legal frames.** The standard separates frames by at least 3.5 characters. The net needed 3.5 characters plus 2 clocks, so it joined 300 of 300 at exactly 3.5. *Fixed: `GAP = 55*B/2`, 2.5 characters, up to 19,200 baud.*
2. **`modbus_rx` split legal frames at its default of 115,200 baud.** Above 19,200 baud the standard recommends 750 us inside a frame and 1750 us between. `GAP` was 334 us, so a 750 us pause split 300 of 300. *Fixed: `GAP = 62500`, 1250 us, now the default.*
3. **`gpib_talker` put DAV down too early.** IEEE 488.1 asks for 2 us of settled data with open-drain drivers. The net gave 160 ns. *Fixed: `S = 100`, exactly 2 us at 50 MHz.*
4. **`i2c_referee` has no spike filter.** Fast-mode asks inputs to ignore spikes up to 50 ns. One 20 ns spike gave a wrong verdict in 56% of transfers. Not fixed.
5. **Two timeouts are shorter than the I2C specification, which sets no limit.** `i2c_timeout` gives up after 1 ms of stretching. `i2c_referee` alarms after 20 us of SCL low, so a bus below 25 kHz always alarms. Both are the constant `TO`. Not changed.

No standard was found that asks `gpib_talker` to ignore spikes, but one 20 ns spike on NDAC could lose a byte. *Fixed: DAV is released after NDAC has been high for S clocks, so spikes up to S - 1 clocks do no harm.*

`uart_rx` and `i2c_ctrl` met everything asked of them. A spike that runs into SCL's real rise can still cut `i2c_ctrl`'s high time below the 4.0 us minimum. We saw it in `i2c_timeout`, which drives SCL the same way: 127 clocks, 2.5 us, with a spike of 125 clocks. Neither net lost a byte to a spike of up to 249 clocks.

`sw/tests/test_legal_limits.py` fails on the measured versions and passes on the new ones, on the model. It was also run against the RTL, with a test bench that is not in this repository.

## Last good and first bad value, versions measured

| Net | Disturbance | Asked | Good / bad |
|---|---|---|---|
| uart_rx | sender slow; fast | 2.5%; 2.3% | 5.55 / 5.60%; 4.95 / 5.00% |
| uart_rx | jitter; slow edge | none; 13 | 107 / 108; 215 / 216 |
| modbus_rx | sender slow; fast | 2%; 2% | 5.55 / 5.60%; 5.50 / 5.55% |
| modbus_rx | pause inside a frame | 37,500 | **16,710 / 16,711** |
| spi_dev | SCK half period | none (net says 6) | 5 / 4.75 |
| i2c_ctrl | ACK after SCL falls; spike | 172; none | 499 / 500; 249 / 250 |
| i2c_timeout | stretch | no limit | **49,997 / 49,998** |
| i2c_referee | quarter period | 31 at 400 kHz | 1 / 0.95 fast, 499.5 / 500 slow |
| i2c_referee | spike; slow edge | 2.5; 15 | **none / 1; 1 / 1.25** |
| gpib_talker | NRFD later than NDAC; slow edge | none | 96 / 97; 15 / 20 |

Units are clocks unless marked. One spike of 1 clock can also spoil a message in `uart_rx` (0.3% of frames), `modbus_rx` (18%) and `spi_dev` (50%); no standard asks for more. Every point is in `evidence/tolerance/results.csv`. Three predictions missed: the 3.5-character limit by 0.005%, the NRFD lag by 2 clocks and the GPIB slow edge.

The edge points were also played into the RTL through the chip's pins: 34 runs, 92 million clocks, every output the same as the model's (`rtl.csv`).

## Limits

- Inputs are clean 0s and 1s at the clock edge, so metastability cannot show. `i2c_referee` has no guard time for an edge that settles a clock late on one wire.
- The slow-edge model is random levels until the edge ends. That is harsher than a pad with hysteresis.
- One disturbance at a time. Spikes shorter than a clock were not swept. For I2C and GPIB only the chip's input is disturbed.
- V.14, a modem rule, is the nearest written tolerance found for UART senders. TIA-485-A and IEEE 488.1 were read through reprints.
- Not measured: 1-Wire, the SPI controller and `i2c_ctrl_rw`.

Run: `sweep.py`, `rtl.py` and `fixes.py` in `scripts/tolerance` (they need numpy, and `rtl.py` needs Verilator). They undo the later changes in memory, so they measure the versions above.
