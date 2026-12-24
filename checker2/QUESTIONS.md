# Questions the documents leave open, and the reading pn2 takes

Written before `sw/petri/pncheck.py` or `asm.py` was opened.
Sources: a draft of the chip's manual ("M"), which is not in this repository, and `sw/petri/netfmt.md` ("N").
"Old" below is the first published `sw/petri` (commit d4ece4a). "Repaired" is the one here now, unless a line says "first repaired version".

| # | Question | Reading in pn2 |
|---|---|---|
| Q1 | M 9.3: pin guards can be "anything on any clock". Can two rows fire on one clock when one needs `X high` and the other `X low`? | Yes by default, as the words say: it can only add false alarms. `--levels` gives each pin one level per clock, and each channel one end bit. |
| Q2 | Can one row with `when X high, X low` ever fire? | No. M 3.1 needs every guard true, and M 9.3 calls a state stuck when it is stuck "for every possible input". Also never: `X high, X fall`; `X low, X rise`; `X rise, X fall`; `CH empty` with `load CH`. |
| Q3 | N 2 says a row needs an IN place. M 8.7 says the assembler accepts one without. | Accepted; it never fires. |
| Q4 | `do X high, X low` in one row: N 2 calls "resource clashes" errors. M 8.7 does not list it. M 3.6 counts the two slots of one row as a clash. | Accepted; FAIL of the pin check if the row can fire. |
| Q5 | A place named twice on one side of a row or in a group. | Same as once: IN, OUT and groups are sets. |
| Q6 | `6/2Q`: is it `(6/2)*Q` or `6/(2*Q)`? | `(6/2)*Q`, by putting `2*Q` in place of `2Q`. |
| Q7 | `counter a` takes "the lowest free counter". Does a later `counter b = 0` make 0 not free? | No. Lines are read in order, so a and b then share counter 0. |
| Q8 | Two names for one counter with different `reload` values. | Rejected: the chip has one reload register. |
| Q9 | `mutex {} {A}`, or a mutex with one group. | Rejected: it could never fail. |
| Q10 | `net X` a second time. | Reopens X. A repeated full name is still an error. |
| Q11 | Names from the reserved list of M 8.1. "Do not name anything" is advice or an error? | Error. |
| Q12 | A constant, pin, channel or counter declared twice. M 8.7 lists only places. | Error. |
| Q13 | Does `terminal` also excuse a state in the home check? | No: M 9.3 says "from every reachable state". |
| Q14 | What does the search do after a token is lost or two rows act on one counter? | Goes on, as M 3.6 says the step still happens. For a counter it tries each of the actions, as slot order is ignored. |
| Q15 | Does a state count include a counter no guard tests? | Yes: "the marking plus the counter values". |
| Q16 | Two channel names with one index in one row. | One channel. |
| Q17 | `counter n = 0` without `reload`. | Reload value 0. |
| Q18 | Spaces around `->`, `=`, `{`, `}` and `,`. | Not needed. `==` and `!=` need them (M 8.3). `*` must touch its place. |
| Q19 | Can `home` be `{}`? | Yes, the empty marking, as for `terminal`. |

## Added after the comparison: what the first tool does

The old tool, then the first repaired version. The later choices are in the last table. Where nothing is listed, both agree with pn2.

- **Q1.** Both hold a pin at one level per clock, like `--levels`. The manual's "anything on any clock" says more than the tool does. Neither reading can hide a fault.
- **Q2, Q4, Q5, Q7, Q13 to Q16.** Same reading, except that the old tool adds repeated names in a group as numbers (a fault). The repaired tool refuses them (Q5) and refuses the shared counter of Q7.
- **Q6.** The old tool reads `(6/2)*Q`. The repaired one refuses it as ambiguous.
- **Q8, Q12.** The old tool lets the last value win for the whole text. The repaired one refuses unless both lines say the same.
- **Q9.** The old tool accepts an empty group and prints PASS. The repaired one refuses.
- **Q11.** Both accept most reserved words as names. The first repaired version refuses `when after do and not` for places.
- **Empty items.** Both drop them: `when C and`, `when C,, B`, `do X high,`, `A - -> B` and `net` without a name are accepted.
- **Line ends.** Both end a line, and so a comment, at a form feed or U+2028 too. See `found/`.
- **Start levels.** Two start levels for one pin under two names: the repaired tool refuses them. pn2 does not look, as no check depends on them.

## `after long` and `then`

Added later from `sw/petri/netfmt.md` section 11 and a note about it. The agent that wrote pn2 had read `asm.py` of the first repaired
version, so for these two forms pn2 is separate code but not a separate reading.

| # | Question | Reading in pn2 |
|---|---|---|
| Q20 | Section 11 gives one equation for c, K and J. Which values? | The fewest ticks, c at least 1, then the longest tick. Position counts depend on c, and they agree. |
| Q21 | In the first repaired version `after long N do load D` did not watch for the byte: with N = 140,000 and a byte at edge 60,000 the model fired at 140,000, a plain wait at 200,001. | Settled in the version here: refused by both. |
| Q22 | When is "another row takes W"? | When any other row, also a helper row, has a place of W on its IN side. |

## The one-sided texts

8,000 random texts, seeds 800000 to 807999. 78 were accepted by one tool only. "Right" is by the wording
proposed for the next manual. The draft leaves most of these open.

| Texts | Cause | Accepted by | Right |
|---|---|---|---|
| 57 | the same declaration twice | pncheck | pncheck (Q12). pn2 is stricter. |
| 9 | a place named twice in a group, often as `Y` and `C0.Y` | pn2 | pncheck (Q5). The meaning is the same. |
| 6 | no space in `mutex{A}`, or spaces in `( 9 )` | pn2 | pncheck (Q18). The meaning is the same. |
| 2 | nothing after the arrow | pncheck | pncheck, which prints a note |
| 2 | `net` without a name | pncheck | pncheck (Q10) |
| 1 | nothing before the arrow | pncheck | open: the wording covers `-` there, not a blank. The row never fires. |
| 1 | `r1 == 00` | pncheck | pn2 by the manual ("only 0"). The meaning is the same. |

`one_sided.py` rewrites the 63 that pncheck alone accepts and compares the answers: all the same. A second set, seeds
860000 to 867999, had 73 one-sided texts, no other difference, and one more cause: `0X5` for `0x5`.
