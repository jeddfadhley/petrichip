"""PetriChip sizes and the derived row / image / register layouts.

Every size is a parameter. SPEC is the SPEC.md v0.1 preset (8x4); DEFAULT
is the shipped chip, with sizes that AI agents chose (notes/AREA.md, FEATURES.md). All other modules take a Config.
See sw/petri/netfmt.md for the bit layout these functions compute.
"""
from dataclasses import dataclass, field, replace

WORD = 16
NPINS = 16          # engine pins, fixed by the pinout (SPEC 1.4)
PIN_BITS = 4

# Field encodings (netfmt.md "Row word layout")
PG_NONE, PG_HIGH, PG_LOW, PG_RISE, PG_FALL = range(5)
PA_NONE, PA_HIGH, PA_LOW, PA_TOGGLE, PA_DATA, PA_RELEASE, PA_OD_DATA = range(7)
CG_NONE, CG_ZERO, CG_NONZERO = range(3)
DG_NONE, DG_BIT1, DG_BIT0, DG_TXEMPTY = range(4)
CA_NONE, CA_RELOAD, CA_DEC, CA_INC = range(4)   # INC only with ctr_inc (SPEC 1.5)
DA_NONE, DA_LOAD, DA_SHIFT, DA_PUSH = range(4)
TEST_READ, TEST_INHIBIT = 0, 1

# Fault bits (StepResult.faults, STATUS[1:0])
F_OVERFLOW, F_PINCLASH = 1, 2

# CTRL bits
CTRL_RUN, CTRL_STEP, CTRL_HALT, CTRL_CLR = 1, 2, 4, 8

# SPEC 1.5 features
STATUS_BREAK = 8                         # STATUS bit 3: breakpoint hit (sticky)
CHAN_BRIDGE = 0x20                       # D_CFG bit 5: PUSH feeds partner k^1's TX FIFO
FI_VALID = 0x8000                        # FAULT_INFO: bit 15 valid, 7..0 place / pin / channel
FI_OVERFLOW, FI_PINCLASH, FI_OVERRUN = 0x1000, 0x2000, 0x4000   # bits 14..12 kind


def clog2(n):
    """Bits to index n items (at least 1)."""
    return max(1, (n - 1).bit_length())


def nwords(bits):
    return (bits + WORD - 1) // WORD


@dataclass(frozen=True)
class Config:
    places: int = 32        # P
    rows: int = 48          # R
    timed: int = 32         # T: rows 0..T-1 have a DELAY field and an age counter
    counters: int = 4       # C
    channels: int = 2       # K (<= 4: STATUS packs 4 bits per flag group)
    fifo_depth: int = 8     # D, for both TX and RX FIFOs
    delay_bits: int = 16
    counter_bits: int = 8
    chan_bits: int = 8      # shift register width
    lean: bool = False      # SPEC 1.3b: cheap pin-clash combine, no two-producer OVERFLOW
    # SPEC 1.5 features, all off by default (off = the chip of SPEC 1.3)
    bridge: bool = False         # D_CFG bit 5: channel k's PUSH writes channel k^1's TX FIFO
    fault_capture: bool = False  # FAULT_INFO register: first fault's kind and row
    breakpoint: bool = False     # BP_PLACE / BP_ROW masks: RUN clears on a hit
    ctr_inc: bool = False        # CA mode 3 = INC (else no action)
    start_high: bool = False     # ui_in[7] high through reset: pins 8-14 start high
    name: str = field(default="custom", compare=False)

    def __post_init__(self):
        assert 1 <= self.places and 1 <= self.rows
        assert 0 <= self.timed <= self.rows
        assert 1 <= self.counters and 1 <= self.channels <= 4
        assert self.fifo_depth >= 1 and 1 <= self.delay_bits <= 32
        assert 1 <= self.counter_bits <= 16 and 1 <= self.chan_bits <= 16
        rm = regmap(self)
        assert rm["_end"] <= (0x79 if self.features else 0x80), "register map too big"

    # derived widths
    @property
    def place_bits(self): return clog2(self.places)
    @property
    def counter_idx_bits(self): return clog2(self.counters)
    @property
    def chan_idx_bits(self): return clog2(self.channels)
    @property
    def test_bits(self): return self.place_bits + 2
    @property
    def mark_words(self): return nwords(self.places)
    @property
    def fired_words(self): return nwords(self.rows)

    @property
    def chan_cfg_mask(self): return 0x3F if self.bridge else 0x1F
    @property
    def features(self): return self.bridge or self.fault_capture or self.breakpoint or self.ctr_inc

    @property
    def fields(self):
        return row_fields(self)

    @property
    def row_words(self):
        f = row_fields(self)
        return nwords(max(o + w for o, w in f.values()))

    @property
    def image_words(self):
        return image_layout(self)["_end"]


def row_fields(cfg):
    """{name: (lsb offset, width)} within the row's concatenated words
    (word 0 = bits 15..0). DELAY starts on a word boundary."""
    out, off = {}, 0

    def add(name, w):
        nonlocal off
        out[name] = (off, w)
        off += w

    P, pb, cb, kb = cfg.places, cfg.place_bits, cfg.counter_idx_bits, cfg.chan_idx_bits
    add("IN", P)
    add("OUT", P)
    for i in (0, 1):
        add(f"T{i}_IDX", pb); add(f"T{i}_VALID", 1); add(f"T{i}_POL", 1)
    for i in (0, 1):
        add(f"PG{i}_PIN", PIN_BITS); add(f"PG{i}_MODE", 3)
    add("CG_CTR", cb); add("CG_MODE", 2)
    add("DG_MODE", 2)
    for i in (0, 1):
        add(f"PA{i}_PIN", PIN_BITS); add(f"PA{i}_MODE", 3)
    add("CA_CTR", cb); add("CA_MODE", 2)
    add("DA_CHAN", kb); add("DA_MODE", 2)
    off = nwords(off) * WORD
    add("DELAY", cfg.delay_bits)
    return out


def image_layout(cfg):
    """Flat config image: offsets (in words) of each block."""
    lay, off = {}, 0
    lay["ROWS"] = off; off += cfg.rows * cfg.row_words
    lay["MARK"] = off; off += cfg.mark_words
    lay["RELOAD"] = off; off += cfg.counters
    lay["CHAN_CFG"] = off; off += cfg.channels
    lay["PIN_OUT"] = off; off += 1
    lay["PIN_OE"] = off; off += 1
    lay["_end"] = off
    return lay


def regmap(cfg):
    """Host register addresses (SPEC 1.4, generalised). Multi-word registers
    occupy consecutive addresses, word 0 = bits 15..0."""
    m, a = {}, 0x01
    m["CTRL"] = a; a += 1
    m["STATUS"] = a; a += 1
    mw = nwords(cfg.places)
    m["MARK"] = a; a += mw
    m["TOKEN_SET"] = a; a += mw
    m["TOKEN_CLR"] = a; a += mw
    m["PIN_OUT"] = a; a += 1
    m["PIN_OE"] = a; a += 1
    m["PIN_IN"] = a; a += 1
    m["COUNTER"] = a; a += cfg.counters
    m["CHAN"] = a; a += 2 * cfg.channels       # D<k>_CFG at CHAN+2k, D<k>_FIFO at CHAN+2k+1
    a = (a + 7) // 8 * 8
    m["ROW_SEL"] = a; a += 1
    m["ROW_DATA"] = a; a += 1
    m["FIRED"] = a; a += nwords(cfg.rows)
    if cfg.fault_capture:
        m["FAULT_INFO"] = a; a += 1
    if cfg.breakpoint:
        m["BP_PLACE"] = a; a += mw
        m["BP_ROW"] = a; a += nwords(cfg.rows)
    m["_end"] = a
    return m


SPEC = Config(name="spec")                                       # SPEC.md v0.1, 8x4
TT4X2 = Config(places=16, rows=16, timed=16, counters=2, channels=1, name="4x2")
MID = Config(places=48, rows=64, timed=32, counters=8, channels=4, name="mid")
BIG = Config(places=64, rows=64, timed=48, counters=8, channels=4, name="big")


def lean_of(cfg):
    """The SPEC 1.3b lean variant of a preset (same sizes, lean=True)."""
    return replace(cfg, lean=True, name=cfg.name + "-lean")


SPEC_LEAN, MID_LEAN, BIG_LEAN = lean_of(SPEC), lean_of(MID), lean_of(BIG)

# SPEC 1.5: the default sizes (notes/AREA.md: P32 R44 T28), 8 counters,
# 4 channels with 4-deep FIFOs, every feature on. Must equal hw/src/config.ml
# Feat. Predicted area: notes/FEATURES.md.
FEAT = Config(places=32, rows=44, timed=28, counters=8, channels=4, fifo_depth=4,
              bridge=True, fault_capture=True, breakpoint=True, ctr_inc=True,
              start_high=True, name="feat")
FEAT_LEAN = lean_of(FEAT)
# the fit presets without SPEC 1.5 features (hw/src/config.ml Fit_default, Fit_safe)
FIT_DEFAULT = Config(places=32, rows=44, timed=28, lean=True, name="fit-default")
FIT_SAFE = replace(FIT_DEFAULT, rows=40, timed=24, name="fit-safe")
FIT_STRETCH = replace(SPEC_LEAN, name="fit-stretch")
# feat-lean on the fit-safe sizes (P32 R40 T24), hw/src/config.ml Feat_safe
FEAT_SAFE = replace(FEAT_LEAN, rows=40, timed=24, name="feat-safe")
DEFAULT = FEAT_SAFE     # the shipped chip: must equal hw/src/config.ml Ship
# small build with every feature (hw/src/config.ml Small_feat), for cosim
SMALL_FEAT = Config(places=16, rows=8, timed=4, counters=4, channels=2, fifo_depth=4,
                    bridge=True, fault_capture=True, breakpoint=True, ctr_inc=True,
                    start_high=True, name="small-feat")
PRESETS = {c.name: c for c in (SPEC, TT4X2, MID, BIG, SPEC_LEAN, MID_LEAN, BIG_LEAN,
                               FEAT, FEAT_LEAN, FEAT_SAFE,
                               FIT_DEFAULT, FIT_SAFE, FIT_STRETCH)}
