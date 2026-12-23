#!/usr/bin/env python3
"""The eligible list for the sigrok round, made mechanically (SIGROK-PREREG.md,
"Eligibility"). Reads the pinned decoders (evidence/tools/.cache, filled by
`judge.py --standin`), applies the rules and prints one line per decoder.

    python3 evidence/tools/eligible.py            # table
    python3 evidence/tools/eligible.py --list     # eligible ids only (the sealed list)
"""
import importlib
import os
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
DEC = os.path.join(HERE, ".cache", "libsigrokdecode", "decoders")
DRIVE_PINS = 15          # engine pins 0-14 can be driven; 0-7 can also be read back
MEASURE = {"counter", "guess_bitrate", "jitter", "numbers_and_state", "pwm", "signature", "timing"}
EXTERNAL_LIB = {"ir_irmp"}   # needs the IRMP C library, not in stock sigrok-cli packages
# R5: protocols that are worked nets in nets/ or the manual at the lock commit.
# Provisional (nets/ on 23 Dec 2026); fixed from the frozen manual before the seal.
WORKED = {"uart", "spi", "i2c", "rgb_led_ws281x", "onewire_link"}


def load(pd):
    m = types.ModuleType("sigrokdecode")
    m.Decoder = type("Decoder", (), {})
    for i, k in enumerate(("OUTPUT_ANN", "OUTPUT_PYTHON", "OUTPUT_BINARY", "OUTPUT_LOGIC", "OUTPUT_META")):
        setattr(m, k, i)
    m.SRD_CONF_SAMPLERATE = 10000
    sys.modules["sigrokdecode"] = m
    if DEC not in sys.path:
        sys.path.insert(0, DEC)
    return importlib.import_module(pd).Decoder


def rows():
    for pd in open(os.path.join(HERE, "pool68.txt")).read().split():
        try:
            c = load(pd)
            req, opt = len(getattr(c, "channels", ())), len(getattr(c, "optional_channels", ()))
            logic = list(getattr(c, "inputs", [])) == ["logic"]
        except Exception as e:                      # e.g. a decoder that loads a C library
            req = opt = None
            logic = True
            err = type(e).__name__
        why = []
        if not logic:
            why.append("R1 input is not logic")
        if pd in MEASURE:
            why.append("R2 measurement decoder, no message")
        if req is not None and req > DRIVE_PINS:
            why.append(f"R3 needs {req} signals, chip drives {DRIVE_PINS}")
        if pd in EXTERNAL_LIB:
            why.append("R4 needs an external library")
        if pd in WORKED:
            why.append("R5 worked example in the manual or nets/")
        if req is None and pd not in EXTERNAL_LIB:
            why.append(f"decoder did not load ({err})")
        yield pd, req, opt, why


if __name__ == "__main__":
    if not os.path.isdir(DEC):
        sys.exit("no pinned decoders: run judge.py uart_tx --standin <path> once")
    ok = 0
    for pd, req, opt, why in rows():
        ok += not why
        if "--list" in sys.argv:
            if not why:
                print(pd)
        else:
            print(f"{pd:22s} required {req!s:>4} optional {opt!s:>4}  {'eligible' if not why else '; '.join(why)}")
    if "--list" not in sys.argv:
        print(f"{ok} eligible of 68")
