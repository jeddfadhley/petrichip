"""Run sigrok's protocol decoders, unmodified, on PEMU's pin traces.

sigrok (sigrok.org) is the open-source logic-analyser project. Its protocol
decoders are Python files written by other people, against the protocols'
own specifications, and they run inside libsigrokdecode (C). On a Mac where
sigrok-cli will not build, this module is a stand-in for libsigrokdecode:
it implements the decoder API that the decoders call (wait() with its
conditions, put(), register(), has_channel(), metadata()), following
libsigrokdecode's C source line by line (instance.c: find_match,
sample_matches; type_decoder.c: Decoder_wait). The decoders themselves are
fetched from sigrok's repository at a pinned commit and not changed.
`pemu.independent` cross-checks it: 26 protocol checks with known content.

    from pemu import sigrok
    anns = sigrok.decode("uart", trace, {"rx": 8}, 50e6, {"baudrate": 115200})
"""

import importlib
import os
import subprocess
import sys
import types

REPO = "https://github.com/sigrokproject/libsigrokdecode.git"
COMMIT = "71f451443029322d57376214c330b518efd84f88"
CACHE = os.environ.get("PEMU_SIGROK_DIR",
                       os.path.join(os.path.dirname(__file__), "..", "..", "build", "libsigrokdecode"))

OUTPUT_ANN, OUTPUT_PYTHON, OUTPUT_BINARY, OUTPUT_LOGIC, OUTPUT_META = 0, 1, 2, 3, 4
SRD_CONF_SAMPLERATE = 10000


def decoders_dir():
    """The pinned decoders (cloned once into build/libsigrokdecode).

    Many processes may ask at once (export-independent runs one per CPU).
    The clone and checkout go to a private temporary directory, which is
    renamed into place only when complete: a process never sees a clone
    still being written or not yet at the pinned commit. The first rename
    wins; the others discard their copy and use it."""
    d = os.path.abspath(CACHE)
    if not os.path.isdir(os.path.join(d, "decoders")):
        import shutil
        import tempfile
        os.makedirs(os.path.dirname(d), exist_ok=True)
        tmp = tempfile.mkdtemp(prefix=".libsigrokdecode-", dir=os.path.dirname(d))
        try:
            subprocess.run(["git", "clone", "-q", REPO, tmp], check=True)
            subprocess.run(["git", "-C", tmp, "checkout", "-q", COMMIT], check=True)
            try:
                os.rename(tmp, d)
            except OSError:
                # Another process renamed its complete clone first (or an
                # old, incomplete directory is in the way: the head check
                # below reports it).
                pass
        finally:
            if os.path.isdir(tmp):
                shutil.rmtree(tmp, ignore_errors=True)
    head = subprocess.run(["git", "-C", d, "rev-parse", "HEAD"], capture_output=True,
                          text=True, check=True).stdout.strip()
    if head != COMMIT:
        raise RuntimeError(f"{d} is at {head}, not the pinned {COMMIT}")
    return os.path.join(d, "decoders")


class _Done(Exception):
    """The trace is exhausted (libsigrokdecode raises EOFError in wait())."""


class Decoder:
    """The base class every sigrok decoder derives from (srd.Decoder)."""

    def register(self, output_type, proto_id=None, meta=None):
        self._srd_outputs.append(output_type)
        return len(self._srd_outputs) - 1

    def put(self, ss, es, oid, data):
        kind = self._srd_outputs[oid]
        self._srd_sink.append((ss, es, kind, data))
        if kind == OUTPUT_PYTHON:
            for upper in self._srd_stacked:
                upper.decode(ss, es, data)

    def has_channel(self, index):
        return self._srd_map[index] is not None

    # --- wait(): instance.c find_match() / sample_matches(), type_decoder.c Decoder_wait()
    def wait(self, conds=None):
        if self._srd_samples is None:
            raise TypeError("wait() called on a stacked decoder")
        if not conds:                       # None, {} or []: the next sample
            skip = 1 if (self._srd_cur or self._srd_had_conds) else 0
            conds = [{"skip": skip}]
        elif isinstance(conds, dict):
            conds = [conds]
        self._srd_had_conds = True
        terms = []
        for c in conds:
            ts = []
            for k, v in c.items():
                if k == "skip":
                    ts.append(["s", int(v), 0])
                elif self._srd_map[k] is None:
                    ts.append(["0"])        # an unused channel never matches
                else:
                    ts.append([v, self._srd_map[k]])
            terms.append(ts)
        samples, old = self._srd_samples, self._srd_old
        n = len(samples)
        s = self._srd_cur
        if s == 0 and not self._srd_started:
            old = self._srd_old = samples[0] if n else old
            self._srd_started = True
        while s < n:
            cur = samples[s]
            matched = []
            for ts in terms:
                ok = True
                for t in ts:
                    kind = t[0]
                    if kind == "s":
                        if t[2] == t[1]:
                            continue
                        t[2] += 1
                        ok = False
                    elif kind == "0":
                        ok = False
                    else:
                        b = t[1]
                        new = (cur >> b) & 1
                        o = (old >> b) & 1
                        if kind == "h":
                            ok = new == 1
                        elif kind == "l":
                            ok = new == 0
                        elif kind == "r":
                            ok = o == 0 and new == 1
                        elif kind == "f":
                            ok = o == 1 and new == 0
                        elif kind == "e":
                            ok = o != new
                        elif kind == "n":
                            ok = o == new
                        else:
                            raise ValueError(f"unknown condition {kind!r}")
                    if not ok:
                        # keep advancing other skip counters, as the C code
                        # evaluates every term of a condition only until one fails
                        break
                matched.append(ok)
            old = cur
            if any(matched):
                self._srd_cur, self._srd_old = s, old
                self.samplenum = s
                self.matched = tuple(matched)
                return tuple(0xFF if m is None else (cur >> m) & 1 for m in self._srd_map)
            s += 1
        self._srd_cur, self._srd_old = n, old
        self.samplenum = n
        raise _Done


def _module():
    m = types.ModuleType("sigrokdecode")
    m.Decoder = Decoder
    for k, v in globals().items():
        if k.startswith("OUTPUT_") or k.startswith("SRD_"):
            setattr(m, k, v)
    return m


def _load(pd_id):
    d = decoders_dir()
    if d not in sys.path:
        sys.path.insert(0, d)
    sys.modules["sigrokdecode"] = _module()
    return importlib.import_module(pd_id).Decoder


def _instance(pd_id, options, sink):
    """A decoder instance with its options set. start() and metadata() are
    called later by _session_start(), in libsigrokdecode's order."""
    cls = _load(pd_id)
    inst = cls()
    inst._srd_outputs, inst._srd_sink, inst._srd_stacked = [], sink, []
    inst.options = {o["id"]: o["default"] for o in getattr(cls, "options", ())}
    for k, v in (options or {}).items():
        if k not in inst.options:
            raise KeyError(f"{pd_id} has no option {k!r}")
        inst.options[k] = v
    inst.samplenum, inst.matched = 0, None
    inst._srd_samples = None
    inst.annotations_list = getattr(cls, "annotations", ())
    return inst


def _send_meta(inst, samplerate):
    """session.c srd_inst_send_meta(): metadata() to this instance, then to
    every decoder stacked on it."""
    if hasattr(inst, "metadata"):
        inst.metadata(SRD_CONF_SAMPLERATE, int(samplerate))
    for up in inst._srd_stacked:
        _send_meta(up, samplerate)


def _start(inst):
    """instance.c srd_inst_start(): start(), then samplenum = 0 and
    matched = None, then the same for every decoder stacked on it."""
    if hasattr(inst, "start"):
        inst.start()
    inst.samplenum, inst.matched = 0, None
    for up in inst._srd_stacked:
        _start(up)


def _session_start(base, samplerate):
    """What sigrok-cli does before the first sample: it sets the session's
    samplerate (srd_session_metadata_set, which calls every decoder's
    metadata()) and only then starts the session (srd_session_start, which
    calls every decoder's start()). Decoders may read self.samplerate in
    start() (swim does). The order was start() first until 2026-12-07."""
    if samplerate:
        _send_meta(base, samplerate)
    _start(base)


def decode(pd_id, trace, channels, samplerate, options=None, stack=()):
    """Decode a trace (a list of ints, one per sample; bit k = signal k)
    with decoder `pd_id`. `channels` maps the decoder's channel ids to bit
    numbers in the trace. `stack` is a list of (decoder id, options) run on
    top of it (e.g. [("dmx512", {})] on "uart"). Returns a list of
    (ss, es, decoder id, kind, data) in order, kind = "ann" / "python" /
    "binary" / "meta"; for "ann", data = (annotation name, texts)."""
    sink = []
    base = _instance(pd_id, options, sink)
    cls = type(base)
    ids = [c["id"] for c in getattr(cls, "channels", ())] + \
          [c["id"] for c in getattr(cls, "optional_channels", ())]
    unknown = set(channels) - set(ids)
    if unknown:
        raise KeyError(f"{pd_id} has no channels {unknown}; it has {ids}")
    base._srd_map = [channels.get(i) for i in ids]
    for c in getattr(cls, "channels", ()):
        if c["id"] not in channels:
            raise KeyError(f"{pd_id} needs channel {c['id']!r}")
    samples = trace if isinstance(trace, list) else list(trace)   # read only: no copy
    base._srd_samples, base._srd_cur, base._srd_old = samples, 0, 0
    base._srd_had_conds, base._srd_started = False, False
    sinks = {id(base): (pd_id, base)}
    layer = base
    for up_id, up_opts in stack:
        up_sink = []
        up = _instance(up_id, up_opts, up_sink)
        layer._srd_stacked.append(up)
        sinks[id(up)] = (up_id, up)
        layer = up
    _session_start(base, samplerate)
    try:
        base.decode()
    except (_Done, EOFError):
        pass
    out = []
    for name, inst in sinks.values():
        anns = getattr(type(inst), "annotations", ())
        kinds = {OUTPUT_ANN: "ann", OUTPUT_PYTHON: "python", OUTPUT_BINARY: "binary",
                 OUTPUT_META: "meta", OUTPUT_LOGIC: "logic"}
        for ss, es, kind, data in inst._srd_sink:
            if kind == OUTPUT_ANN:
                data = (anns[data[0]][0], list(data[1]))
            out.append((ss, es, name, kinds[kind], data))
    out.sort(key=lambda r: (r[0], r[1]))
    return out


def texts(results, ann=None, decoder=None):
    """The first (longest) text of every annotation named `ann`."""
    return [d[1][0] for ss, es, name, kind, d in results
            if kind == "ann" and (ann is None or d[0] == ann)
            and (decoder is None or name == decoder)]


class Trace:
    """A bench monitor that records every pin, every clock: bits 0-15 are
    the wires (uio and uo, after the devices), bits 16-23 are ui_in as the
    devices drive it. Use as b.monitor(Trace(b))."""

    def __init__(self, bench):
        self.bench, self.samples = bench, []
        self._same = {}       # one int object per distinct value: real-time traces run
                              # to tens of millions of samples

    def step(self, wires):
        v = wires & 0xFFFF | (self.bench.ui_drive & 0xFF) << 16
        self.samples.append(self._same.setdefault(v, v))

    @staticmethod
    def ui(k):
        """The trace bit of ui_in[k] (pin 8 + k as an input)."""
        return 16 + k
