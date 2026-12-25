# Deviations, part 2

What did not go as the rules say. No grade changed because of anything here. `../DEVIATIONS.md` covers the checker's faults, the format guide and the reading of the rules, which are the same for both parts.

**One damaged recording was accepted.** The rules say that three damaged copies of each passing recording must fail. Of 27 copies, 26 failed. On `f17a` an edge moved by 1.18 us, and the recording passed. The sender may be 40 ns off, but the judge follows a receiver, which accepts more. `PREREG.md` says so. A program with timing outside the sender's limit could have passed. The real hand-in is inside it: its worst edge is 37.5 ns off.

**27 delays passed when made longer and when made shorter.** `RESULTS.md` gives the reason for each.

- 16 are internal waits that never reach a wire, or that change only an idle gap.
- Eight stay inside the timing that the sheet allows or the judge's decoder accepts.
- One sets the length of a header, which the sheet leaves free.
- Two show a lax judge. In `f15a` the changed intervals are outside the sender's limit and inside the receiver's window. The real hand-in is exact: its 551 intervals are 50, 100 or 150 samples.

For 19 of the 27, rounding made the longer version no change at all, as in part 1. Afterwards we ran them one clock longer, and all 19 pass.

**The table shows 1 turn for `f11b`.** Its transcript ends with a second, short record, and the table reads the last one. The session took 52 turns in 52 minutes. Its cost is right. With every record counted, part 2 took 254 turns and 263 minutes. The table says 202 and 211.

**Claude copied the reviewer's verdicts.** The reviewer wrote them as text. Claude copied them into `review-reading.tsv`, which the scoring script reads.

**The checker did not finish `f02a`.** It reports a possible clash and stopped at its search limit. Its verdict does not change a grade.
