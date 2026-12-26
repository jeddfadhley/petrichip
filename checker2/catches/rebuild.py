#!/usr/bin/env python3
"""Rebuild the drafts that pncheck failed from the round's public transcripts.

    python3 checker2/catches/rebuild.py          # compare with drafts/, exit 1 on a difference
    python3 checker2/catches/rebuild.py --write  # write drafts/

A draft is the file as the agent wrote it (its Write call) plus the shell edits
it made before the checker ran. EDITS holds those edits; each is a line-by-line copy
of a `sed` or a `replace` in the transcript, whose event number is given.
"""
import gzip
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BLIND = os.path.join(HERE, "..", "..", "blind")


def sub(old, new):
    def f(t):
        out = re.sub(old, new, t, flags=re.M)
        assert out != t, old
        return out
    return f


def swap(*pairs):
    def f(t):
        for a, b in pairs:
            assert a in t, a
            t = t.replace(a, b)
        return t
    return f


# draft -> (transcript, the net's file name, which Write of it, edits before the check)
DRAFTS = {
    "aud": ("transcripts/aud", "aud.pn", 0, []),
    "can": ("transcripts/can", "can_tx.pn", 0, []),
    # the agent's own cut-down copy, the text the printed FAIL is about (script pnc.py)
    "can_small": ("transcripts/can", "can_tx.pn", 0, [swap(
        ("reload 18", "reload 2"), ("reload 14", "reload 2"), ("reload TRAIL", "reload 2"),
        ("counter k  = 1 reload 7", "counter k  = 1 reload 2"))]),
    "em4305": ("transcripts/em4305", "em4305.pn", 0, []),
    "jitter": ("transcripts/jitter", "jitter.pn", 0, []),
    "seven_segment": ("transcripts/seven_segment", "seven_segment.pn", 0, []),
    "f02a": ("invented/transcripts/f02a", "hexpair.pn", 0, []),
    # the copy without the rows that shift the check register (`python3 -c`)
    "f02a_no_crc": ("invented/transcripts/f02a", "hexpair.pn", 0, [sub(r"^X.*when P1.*$", "")]),
    "f08b": ("invented/transcripts/f08b", "swl4.pn", 0, [sub("after GAP-66", "after GAP-65")]),
    "f11b": ("invented/transcripts/f11b", "skewpair.pn", 0, [
        sub("do F toggle, G data M$", "do F toggle, G data M, shift M")]),
    "f11b_home": ("invented/transcripts/f11b", "skewpair.pn", 0, [
        sub("do F toggle, G data M$", "do F toggle, G data M, shift M"),
        sub(r"^(place T0 T1 T2.*)$", r"\1\nhome {IDLE RDY GO}")]),
}


def writes(transcript, name):
    with gzip.open(os.path.join(BLIND, transcript + ".jsonl.gz"), "rt") as f:
        for line in f:
            content = (json.loads(line).get("message") or {}).get("content")
            for x in content if isinstance(content, list) else []:
                if x.get("type") == "tool_use" and x["name"] == "Write" \
                        and os.path.basename(x["input"]["file_path"]) == name:
                    yield x["input"]["content"]


def draft(key):
    transcript, name, nth, edits = DRAFTS[key]
    t = list(writes(transcript, name))[nth]
    for e in edits:
        t = e(t)
    return t


def main():
    bad = 0
    for key in DRAFTS:
        path, t = os.path.join(HERE, "drafts", key + ".pn"), draft(key)
        if "--write" in sys.argv:
            with open(path, "w") as f:
                f.write(t)
        same = os.path.exists(path) and open(path).read() == t
        bad += not same
        print(f"{key:14} {'same as the transcript' if same else 'DIFFERENT'}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
