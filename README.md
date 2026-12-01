# DaVinci Bot

A UCI chess engine that plays at near full strength but picks its moves the way I do. See `DESIGN.md` for the design and `docs/superpowers/plans/` for the step-by-step plans.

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
