# A second checker

`pncheck` searches every position a net can reach before the net is loaded. It was the only tool that did this, and it
had given a false PASS in three ways. This note adds a fourth, and all four are now fixed. `checker2/pn2.cpp` does the same search with separate code in another language.
It reads the `.pn` text itself, while `pncheck` reads the assembled image. Every FAIL prints the steps that lead to it.

**How it was written.** By an AI agent, from a draft of the chip's manual and `sw/petri/netfmt.md`, before `pncheck.py` or `asm.py` was
opened. The draft is not in this repository. The comments give its section numbers. The points it leaves open are in `checker2/QUESTIONS.md`. Two later changes were made after
reading the first tool: the parser fix below, and the forms `after long` and `then`, which follow the repaired tool's own
description. For those two forms pn2 is separate code, not a separate reading.

**What was compared.** pncheck here is the repaired one, now in `sw/petri`. The random row was run again on this version, with the
same numbers.

| Nets | Result |
|---|---|
| 24 in `nets/` and `nets/demos/` | 23 have the same verdicts and the same number of positions. Both refuse the other, which has 44 places. |
| 8,000 random texts (seeds 800000 to 807999), many with `after long` or `then` | 5,766 were accepted by both and searched to the end. No verdict and no position count differs. 2,026 were refused by pn2 and 193 passed the search limit. 78 texts were accepted by one tool only. |
| 5 faults planted in each tool | All 10 changed at least one answer. An earlier version of the random generator missed two. |

**Faults it found in pncheck.**
- In the first published version (commit d4ece4a), 612 of 8,000 random texts got different answers. In 595 the reference model agreed
  with pn2, and 17 were too large to settle that way. The causes were places named twice in a group and names like `C1`
  given to another index. One effect was new: `terminal {A A}` could hide a deadlock.
- In that version and in the first repair, a form feed or U+2028 ended a comment, so text after it ran as a row. One such
  net got PASS on every line and by the manual it deadlocks. The version here refuses such a text.
- In the first repair, which was never published, `after long N do load D` could fire early, because the long wait did not watch for the byte.
  The version here refuses it.

No false PASS was found in the version here. Of the 78 one-sided texts, pncheck alone accepted 63. Rewritten into the form pn2
takes, all 63 got the same answers. `checker2/QUESTIONS.md` lists the causes.

**A fault in pn2.** It accepted `n != 0and not B`, with words run together. The assembler refused it, and now pn2 does.

**What both could share.** A mistake in the manual, since both follow it. The same view of waits: any wait may take any
time, so neither checks timing. One AI model wrote both. The random nets are small, and 3,000 positions was the
limit for each. The model that settled differences loads rows built by `asm.py`. This is testing, not proof. `sh checker2/rerun.sh HEAD 800000` repeats the table; without the seed it takes other random texts.

**Build it and run it** from the top folder. Some home lines FAIL on purpose, for error places the host clears.

```
c++ -O2 -std=c++17 -o checker2/pn2 checker2/pn2.cpp && checker2/pn2 nets/*.pn
```
