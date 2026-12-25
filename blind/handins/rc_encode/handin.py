"""EV1527 encoder hand-in: the net does all bit timing; the host only splits
the message fields into bytes and pushes them into D0's TX FIFO."""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
NET = os.path.join(HERE, "rc_encode.pn")
CH = 0
ASM = None


async def setup(bench):
    # DOUT idles low: default reset level (pins start low), and the net
    # declares DOUT low, so load()'s PIN_OUT write keeps it low.
    global ASM
    ASM = await bench.load(open(NET).read())


async def send(bench, msg):
    code = int(msg["code"]) & 0xFFFFF
    data = int(msg["data"]) & 0xF
    # 4 host words (limit 7): code split into bytes, data as given.
    await bench.send(CH, [code & 0xFF, (code >> 8) & 0xFF, (code >> 16) & 0xF, data])


async def finish(bench):
    # Wait (reads only) until the FIFO is empty and the net is back in Q0,
    # i.e. the last word's sync low has completed.
    a = ASM
    q0 = 1 << a.symbols["places"].index("enc.Q0")
    rm = bench.rm
    while True:
        st = await bench.read(rm["CHAN"] + 2 * CH)
        mark = await bench.read(rm["MARK"]) | (await bench.read(rm["MARK"] + 1)) << 16
        if (st & 0x100) and mark == q0:
            return
        await bench.run(5000)
