"""The generated RTL as a core for petribench.Bench, alone or in lockstep with
the model.

    python3 blind/judge/rtlcore.py build [preset]      # Verilator, about a minute

RtlCore      the chip's Verilog (src/tt_um_petrichip.v and
             ci/configs/<preset>/petrichip_core.v) at its pads
LockstepCore RtlCore and the model on the same input pads; every output pad
             (uio_out, uio_oe, uo_out with MISO) compared on every clock. The
             bench sees the RTL's pads. After a difference only the RTL runs.
"""
import ctypes
import hashlib
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BLIND = os.path.dirname(HERE)
ROOT = os.path.dirname(BLIND)
sys.path.insert(0, os.path.join(BLIND, "kit"))
import petribench as P                                         # noqa: E402


def sources(preset):
    return [os.path.join(ROOT, "src", "tt_um_petrichip.v"),
            os.path.join(ROOT, "ci", "configs", preset, "petrichip_core.v")]


def digest(preset):
    h = hashlib.sha256()
    for p in sources(preset) + [os.path.join(HERE, "rtl_wrap.cpp")]:
        h.update(open(p, "rb").read())
    return h.hexdigest()


def build(preset, quiet=True):
    """The shared library for a preset, compiled once per content."""
    lib = os.path.join(BLIND, "build", f"rtl-{preset}-{digest(preset)[:12]}.so")
    if os.path.exists(lib):
        return lib
    tmp = f"{lib}.d{os.getpid()}"
    os.makedirs(tmp)
    subprocess.run(["verilator", "--cc", "--exe", "--build", "-j", "4", "-O3",
                    "--x-assign", "unique", "--x-initial", "unique", "-Wno-fatal", "-Wno-lint",
                    "--top-module", "tt_um_petrichip", "--Mdir", tmp, "-o", "lib.so",
                    "-CFLAGS", "-O2 -fPIC", "-LDFLAGS", "-shared",
                    *sources(preset), os.path.join(HERE, "rtl_wrap.cpp")],
                   check=True, stdout=subprocess.DEVNULL if quiet else None)
    os.replace(os.path.join(tmp, "lib.so"), lib)
    shutil.rmtree(tmp)
    return lib


class RtlCore:
    """reset(start_high) works at the real pads: ui_in[7] is high (or low) from
    the start of reset until HOLD clocks after rst_n rises. After that it is
    whatever run() is given. The chip needs 5 clocks (manual, 5.3). The bench
    then runs 16 clocks before clock 0 of the recording."""
    name = "rtl"
    HOLD = 8                        # also rst_n's and the pads' synchronisers

    def __init__(self, cfg, seed=1):
        L = ctypes.CDLL(build(cfg.name))
        L.rtl_new.restype = ctypes.c_void_p
        L.rtl_new.argtypes = [ctypes.c_int]
        L.rtl_run.restype = ctypes.c_int64
        L.rtl_run.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_int64,
                              ctypes.c_void_p]
        L.rtl_free.argtypes = [ctypes.c_void_p]
        L.rtl_reset.restype = ctypes.c_uint32
        L.rtl_reset.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        self.L, self.r = L, L.rtl_new(seed)
        self._o = ctypes.c_uint32(0)
        self._ref = ctypes.byref(self._o)
        self.reset()

    def reset(self, start_high=False):
        ui = P.CS | (0x80 if start_high else 0)
        # every output pad word from the end of reset to the end of the hold
        self.reset_pads = [self.L.rtl_reset(self.r, ui)]
        for _ in range(self.HOLD):
            self.reset_pads.append(self.run(ui, 0xFF, 1)[1])

    def run(self, ui, uio, n):
        k = self.L.rtl_run(self.r, ui, uio, n, self._ref)
        return k, self._o.value

    def out(self):
        return self._o.value

    def close(self):
        if self.r:
            self.L.rtl_free(self.r)
            self.r = None


class LockstepCore:
    """flip=<clock>: turn over one of the model's output bits there, to show
    that the comparison catches it. wrong_start: the model gets the opposite of
    the start level the RTL gets, for the same purpose."""
    name = "lockstep"

    def __init__(self, cfg, flip=None, wrong_start=False):
        self.rtl, self.model = RtlCore(cfg), P.FastCore(cfg)
        self.flip, self.wrong_start = flip, wrong_start
        self.reset()

    def reset(self, start_high=False):
        """Both chips get the same start level; the comparison starts again."""
        self.rtl.reset(start_high)
        self.model.reset(bool(start_high) != self.wrong_start)
        self.compared, self.mismatch = 0, None
        want = self.model.out()
        for k, o in enumerate(self.rtl.reset_pads):
            if o != want and self.mismatch is None:
                self.mismatch = (0, f"RTL pads {o:#09x} {k} clocks after reset, model {want:#09x}")

    def close(self):
        self.rtl.close()
        self.model.close()

    def out(self):
        return self.rtl.out()

    def run(self, ui, uio, n):
        kr, o = self.rtl.run(ui, uio, n)
        if self.mismatch is not None:
            return kr, o
        km, m = self.model.run(ui, uio, kr)
        if self.flip is not None and self.compared + km >= self.flip:
            m ^= 1 << 8
        if (km, m) != (kr, o):
            self.mismatch = (self.compared + km,
                             f"RTL pads {o:#09x} after {kr} clocks, model {m:#09x} after {km}")
        self.compared += km
        return kr, o


if __name__ == "__main__":
    if sys.argv[1:2] != ["build"]:
        sys.exit(__doc__)
    print(build((sys.argv[2:] + [P.DEFAULT_PRESET])[0], quiet=False))
