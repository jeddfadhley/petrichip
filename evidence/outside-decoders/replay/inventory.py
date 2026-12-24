# SPDX-License-Identifier: Apache-2.0
"""Sizes, rates and channel names of every recording, without decoding any.

    python3 inventory.py DUMPS_DIR > inventory.tsv
"""
import configparser
import os
import sys
import zipfile

top = sys.argv[1]
print("path", "samplerate", "samples", "seconds", "channels", sep="\t")
for d, _, files in sorted(os.walk(top)):
    for f in sorted(files):
        if not f.endswith(".sr"):
            continue
        p = os.path.join(d, f)
        try:
            with zipfile.ZipFile(p) as z:
                c = configparser.ConfigParser(strict=False)
                c.read_string(z.read("metadata").decode())
                s = next(c[x] for x in c.sections() if x.startswith("device"))
                num, unit = (s.get("samplerate", "0") + " Hz").split()[:2]
                rate = float(num) * {"Hz": 1, "kHz": 1e3, "MHz": 1e6, "GHz": 1e9}[unit]
                logic = s.get("capturefile", "logic-1")
                size = sum(i.file_size for i in z.infolist()
                           if i.filename == logic or i.filename.startswith(logic + "-"))
                n = size // int(s.get("unitsize", 1))
                names = " ".join(f"{k[5:]}={v}" for k, v in s.items() if k.startswith("probe") and k[5:].isdigit())
                print(os.path.relpath(p, top), int(rate), n, f"{n / rate:.6f}" if rate else "?", names, sep="\t")
        except Exception as e:
            print(os.path.relpath(p, top), "unreadable", repr(e), sep="\t")
