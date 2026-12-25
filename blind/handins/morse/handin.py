"""Morse keyer hand-in for PetriChip (feat-safe), 20 WPM at 10 kHz.

HOST HELP (declared in NOTES.md): the character-to-Morse table does not fit
the chip's 40 rows, so the host maps each character to one byte, the
sentinel-coded element pattern (1, then dot=0/dash=1, first element most
significant; space -> 0x00). One byte per character, as the payload counts.
All signalling (element lengths, element, letter and word spaces, the
keying itself) comes from the net in morse.pn.
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
CH = 0

MORSE = {
    'a': '.-', 'b': '-...', 'c': '-.-.', 'd': '-..', 'e': '.', '\u00e9': '..-..',
    'f': '..-.', 'g': '--.', 'h': '....', 'i': '..', 'j': '.---', 'k': '-.-',
    'l': '.-..', 'm': '--', 'n': '-.', 'o': '---', 'p': '.--.', 'q': '--.-',
    'r': '.-.', 's': '...', 't': '-', 'u': '..-', 'v': '...-', 'w': '.--',
    'x': '-..-', 'y': '-.--', 'z': '--..',
    '1': '.----', '2': '..---', '3': '...--', '4': '....-', '5': '.....',
    '6': '-....', '7': '--...', '8': '---..', '9': '----.', '0': '-----',
    '.': '.-.-.-', ',': '--..--', ':': '---...', '?': '..--..', "'": '.----.',
    '-': '-....-', '/': '-..-.', '(': '-.--.', ')': '-.--.-', '"': '.-..-.',
    '=': '-...-', '+': '.-.-.', '@': '.--.-.',
}


def code(ch):
    if ch == ' ':
        return 0x00
    v = 1
    for e in MORSE[ch]:
        v = v * 2 + (e == '-')
    return v


_state = {"first": True, "asm": None}


async def setup(bench):
    with open(os.path.join(HERE, "morse.pn")) as f:
        _state["asm"] = await bench.load(f.read())
    _state["first"] = True


async def send(bench, msg):
    data = [code(c) for c in msg]
    if not _state["first"]:
        data = [0x00] + data          # the word space between two messages
    _state["first"] = False
    await bench.send(CH, data)        # waits (with free STATUS reads) while the FIFO is full


async def finish(bench):
    """Return when the FIFO is empty and the net is back in IDLE (line low)."""
    a = _state["asm"]
    idle = 1 << a.symbols["places"].index("IDLE")
    rm = bench.rm
    while True:
        if await bench.tx_empty(CH):
            mark = await bench.read(rm["MARK"])
            if mark == idle and await bench.tx_empty(CH):
                return
        await bench.run(500)
