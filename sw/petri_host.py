"""PetriChip host driver: SPI register access, modelled on Chronium's
(sw/pemu rtl_bench.RtlBench SPI host and sw/ttboard/chronium.py Board).

Wire format (Chronium's, kept until SPEC.md says otherwise): SPI mode 0,
MSB first, SCK at most clk / 8. CS_N low, a command byte {rw, addr[6:0]}
(rw = 1 reads), then 16-bit words; the address increments after each word.

The protocol logic (command bytes, bursts) is in `Host`, which needs only a
`transfer(bytes) -> bytes` callable, so the same code drives the cocotb bench
(`CocotbSpi`, async) and real hardware (any object with a sync transfer).
"""

# Pin bits (info.yaml): ui_in[4] CS_N, ui_in[5] SCK, ui_in[6] MOSI, uo_out[7] MISO
CS_BIT, SCK_BIT, MOSI_BIT, MISO_BIT = 4, 5, 6, 7
HOST_MASK = 1 << CS_BIT | 1 << SCK_BIT | 1 << MOSI_BIT
ADDR_MASK = 0x7F


def write_bytes(addr, values):
    tx = [addr & ADDR_MASK]
    for v in values:
        tx += [(v >> 8) & 0xFF, v & 0xFF]
    return tx


def read_bytes(addr, n):
    return [0x80 | (addr & ADDR_MASK)] + [0, 0] * n


def words(rx, n):
    return [rx[1 + 2 * i] << 8 | rx[2 + 2 * i] for i in range(n)]


class Host:
    """Synchronous host: `transfer(list_of_bytes) -> list_of_bytes`."""

    def __init__(self, transfer):
        self.transfer = transfer

    def write(self, addr, *values):
        self.transfer(write_bytes(addr, values))

    def read(self, addr, n=1):
        w = words(self.transfer(read_bytes(addr, n)), n)
        return w[0] if n == 1 else w


class CocotbSpi:
    """Async SPI host for the cocotb bench: bit-bangs ui_in[6:4], samples
    uo_out[7]. `half` is the SCK half period in clocks (4 = clk / 8)."""

    def __init__(self, dut, half=4):
        self.dut = dut
        self.half = half
        self.bits = 1 << CS_BIT          # CS_N high, SCK low

    def _drive(self, bit, v):
        self.bits = (self.bits & ~(1 << bit)) | (int(v) << bit)
        ui = int(self.dut.ui_in.value) if self.dut.ui_in.value.is_resolvable else 0
        self.dut.ui_in.value = (ui & ~HOST_MASK & 0xFF) | self.bits

    async def _wait(self, n):
        from cocotb.triggers import ClockCycles
        await ClockCycles(self.dut.clk, n, rising=False)

    def _miso(self):
        v = self.dut.uo_out.value
        return (int(v) >> MISO_BIT) & 1 if v.is_resolvable else 0

    async def transfer(self, tx):
        """One SPI mode 0 transaction. Returns the bytes read on MISO."""
        rx = []
        self._drive(CS_BIT, 0)
        await self._wait(self.half)
        for byte in tx:
            r = 0
            for i in range(7, -1, -1):
                self._drive(MOSI_BIT, (byte >> i) & 1)
                self._drive(SCK_BIT, 0)
                await self._wait(self.half)
                self._drive(SCK_BIT, 1)
                await self._wait(1)      # the new SCK level reaches the pin
                r = (r << 1) | self._miso()
                await self._wait(self.half - 1)
            rx.append(r)
        self._drive(SCK_BIT, 0)
        await self._wait(self.half)
        self._drive(CS_BIT, 1)
        await self._wait(self.half)
        return rx

    async def write(self, addr, *values):
        await self.transfer(write_bytes(addr, values))

    async def read(self, addr, n=1):
        w = words(await self.transfer(read_bytes(addr, n)), n)
        return w[0] if n == 1 else w
