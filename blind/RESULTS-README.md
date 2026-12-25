# Blind round: where things are

Part 1 is in this folder, part 2 in `invented/`.

- `RESULTS.md`, `DEVIATIONS.md`: the scores, and what did not go to plan
- `handins/`, `tasks/`: the programs and their task sheets
- `transcripts/`, `results/audit-*`, `results/review.md`: the sessions and their checks
- `results/judge1`, `judge2`, `sigrok`, `controls`: every verdict; `results.json` adds tokens and cost
- `r5/`, `invented/pub/`: the hidden tests
- `REDACTIONS.md`: files that differ from their hash, and why
- `../drafts/manual.md`: the manual as it was frozen. Its old banner ("DRAFT ... Not public until the owner has read it") is still there. Two files it names, `drafts/DISCREPANCIES.md` and `drafts/check_manual.py`, are not here.

## Check the hashes

From the top of the repository:

```
grep -h /handins/ blind/HANDINS.sha256 blind/invented/HANDINS.sha256 | shasum -a 256 -c
```

## Judge a hand-in again

The round used the tools of commit `a9231de`. Make a copy with them:

```
git worktree add ../round a9231de177674992695a76b48e106c0d98fa873f
cp -R blind drafts ../round/
cp blind/frozen/sw/petri/* ../round/sw/petri/
cd ../round
python3 blind/manifest.py --check       # lists the files in REDACTIONS.md
blind/judge/setup.sh                    # sigrok's decoders
python3 blind/judge/judge.py uart i2c
python3 blind/judge/judge.py uart i2c --core lockstep
python3 blind/invented/judge.py f08b
python3 blind/invented/judge.py f08b --core lockstep
```

Plain is judge 1, the model. `--core lockstep` is judge 2, the Verilog.
Needs Python 3, a C compiler, Verilator, pkg-config and glib.
