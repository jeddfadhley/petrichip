"""The drafts, what pncheck printed for them, and how timed.py looks at each."""

# draft: [(property, detail)] exactly as printed in the session
PRINTED = {
    "aud": [("1-safety", "{LD}")],
    "can_small": [("1-safety", "{NXD}")],
    "em4305": [("1-safety", "{NEND}"), ("deadlock freedom", "{SEG PHB REQ T POD MC}"),
               ("home-state", "{L IDLE SI}")],
    "jitter": [("1-safety", "{TK}")],
    "seven_segment": [("1-safety", "{B0}"), ("pin-driver exclusion", "pin SG")],
    "f02a": [("1-safety", "{X1}")],
    "f02a_no_crc": [("1-safety", "{X0 X1 X2 X3}"), ("counter-action exclusion", "counter R")],
    "f08b": [("1-safety", "{CK}")],
    "f11b": [("1-safety", "{X}"), ("home-state", "{IDLE GO CR}")],
}
# the state limit the agent gave, where it gave one
MAX_STATES = {"f02a": 300_000, "f02a_no_crc": 1_500_000}

# draft: (settings of timed.Search, faults it may still show and why they are not the chip's)
SEARCH = {
    "seven_segment": ({}, {}),
    "aud": ({}, {}),
    "can": (dict(exact="all", free=["nb"]), {}),
    "can_small": (dict(exact="all", free=["nb"]), {}),
    "f08b": (dict(fifos=["SND"], free=["m", "ld"]), {}),
    "f11b": (dict(regs=["D0"], pins=["Z", "A"]), {
        "dead marking {CLK TICK TS FA GO MD}": "needs a first byte over 15; the task allows 0 to 15"}),
    "f02a": (dict(free=["NS", "D", "E", "R", "NB"]), {
        "counter clash on R": "no fault flag exists for it; see the note"}),
    # P = 500 only: every delay 1 to 249 in every cycle, any number of cycles
    "jitter": (dict(exact="all", free=["cn"], drop=["H6A -> MB TK EV", "H7 -> H6B"],
                    values={"c2": [0], "c1": [0], "c0a": range(1, 250), "c0b": range(1, 250)}), {}),
    # control: the search has to find the fault that the model shows
    "em4305": ({}, {"OVERFLOW at {NEND}": "real: the model raises the flag"}),
}
