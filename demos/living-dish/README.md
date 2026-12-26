# The living dish

A page that shows software grow a net. Download the repository and open `demos/living-dish/index.html` in a browser. It needs no server and no network. Everything is simulated.

A program on the host reads eight recordings of one wire, each with the bytes it carried. It works out the shape of a message and builds a net that sends in the same way. The chip does not learn. It only runs the finished net.

The page shows three invented signals:

- **Fern** and **Moth**: the program grows a net, and the net sends a word that is in none of the recordings.
- **Check bit**: the last level depends on all eight data bits. The program can't build that, so it refuses.

## How it works

1. Cut each recording where the level changes.
2. Guess where the bytes repeat, and lay all the bytes side by side.
3. While the bytes agree, extend the net. Where they differ, find one data bit that explains the difference and split there.
4. If no single bit explains it, drop the guess. If no guess is left, refuse.
5. Fold equal parts together, and keep the smallest net.
6. Run the net on every recording. Refuse if one clock differs.

The page draws the program's own steps in order, slowed down. Wrong guesses are not drawn.

## Limits

- One output wire. Nothing that has to listen.
- Clean recordings, one sample per chip clock. Noise or drift makes it refuse.
- No checksums, no check bits, and no pauses of varying length.
- The signals were invented by the author of the program, to fit what it can build.
- Every data bit must change somewhere in the recordings. Plain text alone is refused.

## Check it

From the top of the repository, with Python 3, pytest and Node:

    node demos/living-dish/check.js
    PYTHONPATH=sw python3 -m pytest -q sw/grower/tests

The first compares what the page shows with the data. The second grows the nets again, and damages the data in seven ways that the first must catch. `sw/grower/` is the program, and `make_data.py` writes `data.js`.
