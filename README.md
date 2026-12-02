# DaVinci Bot

<p>
  <img src="assets/davinci.png" alt="DaVinci: a sketched chess knight inside a circle and square" width="220">
  <img src="assets/little-davinci.png" alt="Little DaVinci: a sketched pawn dreaming of becoming a queen" width="220">
</p>

A UCI chess engine that plays at near full strength but picks its moves the way I do. See `DESIGN.md` for the design and `docs/superpowers/plans/` for the step-by-step plans.

**Building your own engine (phase 2):** `docs/engine-guide/DaVinci-Engine-Guide.pdf`, an 86-page offline guide, with a tested reference engine in `docs/engine-guide/reference/`.

## Setup

Requires Python 3.11 or newer.

```bash
python3 -m venv .venv
```

```bash
source .venv/bin/activate
```

```bash
pip install -r requirements.txt
```

Run the tests from the repo root:

```bash
pytest -v
```

## Data

Put the exported PGN of my games at `data/raw/games.pgn` (gitignored). Then:

```bash
python -m data.load_pgn data/raw/games.pgn --out data/games.jsonl
```
