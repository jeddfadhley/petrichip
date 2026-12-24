# Scoring notes, written before the seed

24 Dec 2026, after the last hand-in and review, before drand round 35132212.
`PREREG.md` is unchanged and wins wherever the two differ. It fixes what a pass
is. These notes settle what it leaves open. None of them can turn a result into
a pass that the rules do not give.

1. **Labels below a pass.** The first that applies: breach, pass with host help
   (the reviewer's ruling), does not fit (the hand-in says so), partial (the
   hand-in says so and at least one message was right), fail. Only a pass counts.
2. **A judge that runs out of time.** It is run once more, alone on the machine,
   with twice the limit. If it still does not finish, the protocol is not a pass.
   Both runs are listed.
3. **The real tool.** Ubuntu 24.04's `sigrok-cli` package, with the decoders at
   the commit named in `PREREG.md`. If the tool cannot load a decoder on that
   system, the protocol is listed as "not checked by sigrok-cli" and is not a pass.
4. **Published audits.** The audits hold folder names from the machine they ran
   on. If names are removed for publication, the original keeps the hash in
   `HANDINS.sha256` and the published copy says what was removed.

Known before scoring:

- **The checker has two faults, both found on 24 Dec.** `pncheck` can say PASS
  wrongly when a `mutex` line names one place twice, or when a counter is named
  `C0` to `C7`. It does not change a grade. Its results are reported from the
  frozen version and from the corrected one.
- **One session read a file outside its folder.** The `z80` session opened the
  file in which its own tool had saved the manual it had just printed. The
  reviewer ruled it no breach, and the transcript confirms what the file held.
