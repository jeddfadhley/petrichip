# The harness for the invented protocols

The rules are in `PREREG.md`. Everything
builds on the first part's scripts, which are frozen and not edited: each file
here loads its namesake in `blind/` and points it at this folder.

| Path | What it is |
|---|---|
| `pub/` | the earlier round's files, byte for byte, at their own paths |
| `candidates.txt` | the ids the draw chooses from; six are marked `held` |
| `draw.py` | the draw; writes `pool.txt`, once |
| `tasks.py` | writes `tasks/<id>.md`, `prompt-programmer.txt` and `tasks/CHANGES.txt` |
| `hidden.py` | gives a decoder pair the shape `judge.py` expects |
| `judge.py`, `round.py`, `run_round.sh`, `run_all.py` | the shared scripts, for this folder |
| `audit_continue.py` | the audit of a session's "Continue." transcript |
| `selfcheck.py` | good and broken signals through the judging path |
| `practice/` | a practice protocol, `xpwb`, with the organiser's hand-in |
| `kit`, `prompt-reviewer.txt` | links to the first part's |

## Before the seal

```
python3 blind/manifest.py --check                 # the first part's files: 0 changed
python3 blind/invented/tasks.py --check
python3 blind/invented/draw.py test               # made-up beacon values
python3 blind/invented/round.py leaks
python3 blind/invented/selfcheck.py               # needs no net; about 3 minutes
python3 blind/invented/judge.py negatives xpwb    # model and RTL
```

The six held-back protocols are in place. `draw.py draw` and the judges refuse a
file whose hash is not the one sealed on 15 Dec 2026.

## The round

```
# 1. seal, then the draw: put "<randomness> <round>" in draw-beacon.txt
python3 blind/invented/draw.py draw               # -> pool.txt
git add blind/invented/pool.txt blind/invented/draw-beacon.txt   # and commit
# 2. the sessions
python3 blind/invented/run_all.py /work/petri-inv-run MODEL
python3 blind/invented/round.py check ID <run>/ID <run>-logs/ID > blind/invented/results/audit-ID.txt
python3 blind/invented/audit_continue.py ID <run>/ID <run>-logs/ID    # if it was continued
python3 blind/invented/round.py back ID <run>/ID
blind/invented/run_round.sh /work/petri-inv-review MODEL reviewer
# 3. the second beacon in beacon.txt, then both judges and the controls
python3 blind/invented/judge.py ID --wires --out blind/invented/results/judge1
python3 blind/invented/judge.py ID --core lockstep --wires --out blind/invented/results/judge2
python3 blind/invented/judge.py negatives ID --handins blind/invented/handins
```
