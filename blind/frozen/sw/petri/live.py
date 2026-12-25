"""Live load: put a second net into free rows while the first keeps running.

The host never clears RUN. It writes only rows, counters and channels that
the running net does not use, then starts the new net with TOKEN_SET.

    old  = asm.assemble_full(uart_text, cfg)            # on the chip, running
    both = asm.assemble_full([uart_text, i2c_text], cfg)
    for addr, words in live.load_writes(old, both):
        host.write(addr, *words)                        # sw/petri_host.Host

pncheck speaks for the image it was given: check `both`, not the two parts.

The loader rule (SPEC 1.3: a row fires only when its IN places are marked):

1. Tokens last. The new net's places stay empty until every row, counter
   reload and channel config is written; then one TOKEN_SET starts it.
2. Per row, IN words last. A row is written twice: first with IN = 0 and a
   counter guard that never holds (CG mode 3), then the real IN words, then
   on to the word with the real guard. So the row is off while its IN words
   land one at a time, and comes on only when every other field is final.
3. Reusing a slot: take the old net's tokens away, turn its rows off, clear
   the IN words first, then the rest (`unload_writes`).
4. Never write PIN_OUT or PIN_OE: they hold the running net's pins too, and
   its last level would be written back over a newer one.

Spacing: with latch config a ROW_DATA word reaches its row 2 clocks after
the SPI write lands, and words must not come closer than 3 clocks. SPI at
clk/8 puts 128 clocks between words, so the host has nothing to do.
"""
from . import config as C
from .asm import Assembly
from .config import image_layout, regmap, row_fields

CG_NEVER = 3        # counter guard mode 3: never true (model.py, hw/src/row.ml)


class LiveLoadError(ValueError):
    pass


def _put(words, cfg, name, value):
    off, w = row_fields(cfg)[name]
    v = sum(x << (16 * i) for i, x in enumerate(words))
    v = v & ~(((1 << w) - 1) << off) | value << off
    return [(v >> (16 * i)) & 0xFFFF for i in range(cfg.row_words)]


def _guard_end(cfg):
    """Words up to and including the counter guard mode (IN comes before it)."""
    off, w = row_fields(cfg)["CG_MODE"]
    return (off + w - 1) // 16 + 1


def row_words(a: Assembly, slot):
    n, base = a.cfg.row_words, image_layout(a.cfg)["ROWS"]
    return list(a.words[base + slot * n: base + (slot + 1) * n])


def row_writes(slot, words, cfg):
    """Rule 2: write one row into a cleared slot."""
    rm = regmap(cfg)
    off = _put(_put(words, cfg, "IN", 0), cfg, "CG_MODE", CG_NEVER)
    return [(rm["ROW_SEL"], [slot]), (rm["ROW_DATA"], off),
            (rm["ROW_SEL"], [slot]), (rm["ROW_DATA"], list(words[:_guard_end(cfg)]))]


def _token_writes(name, mask, cfg):
    rm = regmap(cfg)
    return [(rm[name] + k, [mask >> (16 * k) & 0xFFFF]) for k in range(cfg.mark_words)
            if mask >> (16 * k) & 0xFFFF]


def new_places(old: Assembly, both: Assembly):
    """Bitmask of the places `both` adds to `old`."""
    return sum(1 << i for i, (a, b) in enumerate(zip(old.places, both.places)) if b and not a)


def new_rows(old: Assembly, both: Assembly):
    return [s for s, (a, b) in enumerate(zip(old.rows, both.rows)) if b and not a]


def check(old: Assembly, both: Assembly):
    """`both` must hold `old` unchanged. Raises LiveLoadError."""
    cfg, lay = old.cfg, image_layout(old.cfg)
    if both.cfg != cfg:
        raise LiveLoadError("the two images are for different configs")
    for s, r in enumerate(old.rows):
        if r and row_words(old, s) != row_words(both, s):
            raise LiveLoadError(f"row {s} of the running net ({r.name}) would change; "
                                "list the running net first, or pin its rows with @slot")
    for i, p in enumerate(old.places):
        if p and both.places[i] != p:
            raise LiveLoadError(f"place {i} ({p}) of the running net would move")
    for what, block, used, new in (
            ("counter", "RELOAD", old.counters, both.counters),
            ("channel", "CHAN_CFG", old.channels, both.channels)):
        for k in set(used.values()):
            if old.words[lay[block] + k] != both.words[lay[block] + k]:
                raise LiveLoadError(f"{what} {k} of the running net would change")
        for n, k in new.items():
            if n not in used and k in used.values():
                raise LiveLoadError(f"{what} {k} is in use by the running net ({n} wants it)")
    for reg in ("PIN_OUT", "PIN_OE"):
        if old.words[lay[reg]] != both.words[lay[reg]]:
            raise LiveLoadError(f"the new net needs a {reg} start value; it cannot be written "
                                "while a net runs, so set the pin from a first row instead")
    start = both.marking & new_places(old, both)
    if len(_token_writes("TOKEN_SET", start, cfg)) != 1:
        raise LiveLoadError("the new net must start with tokens in one 16-place word, "
                            "so that one TOKEN_SET write starts it")
    return start


def load_writes(old: Assembly, both: Assembly):
    """Host writes [(addr, [words])] that add `both`'s new net to a chip
    running `old`. Any host traffic for the running net (FIFO refills) may go
    between two entries; a ROW_SEL and its ROW_DATA must stay in order."""
    cfg, lay, rm = old.cfg, image_layout(old.cfg), regmap(old.cfg)
    start = check(old, both)
    w = []
    for s in new_rows(old, both):
        w += row_writes(s, row_words(both, s), cfg)
    for k in sorted(set(both.counters.values()) - set(old.counters.values())):
        w.append((rm["COUNTER"] + k, [both.words[lay["RELOAD"] + k]]))
    for k in sorted(set(both.channels.values()) - set(old.channels.values())):
        w.append((rm["CHAN"] + 2 * k, [both.words[lay["CHAN_CFG"] + k]]))
    return w + _token_writes("TOKEN_SET", start, cfg)


def unload_writes(old: Assembly, both: Assembly):
    """Rule 3: remove `both`'s second net again and leave its slots zero, while
    `old` keeps running. Do it when the net is idle: its pins stay as they
    are, and bytes left in its FIFOs stay there."""
    cfg, rm = old.cfg, regmap(old.cfg)
    clear = _token_writes("TOKEN_CLR", new_places(old, both), cfg)
    rows = new_rows(old, both)
    w = list(clear)
    for s in rows:
        off = _put(row_words(both, s), cfg, "CG_MODE", CG_NEVER)
        w += [(rm["ROW_SEL"], [s]), (rm["ROW_DATA"], off[:_guard_end(cfg)])]
    # with two token words a token can move between the two TOKEN_CLR writes;
    # now that no row can fire, clear again
    w += clear if len(clear) > 1 else []
    for s in rows:
        w += [(rm["ROW_SEL"], [s]), (rm["ROW_DATA"], [0] * cfg.row_words)]
    return w
