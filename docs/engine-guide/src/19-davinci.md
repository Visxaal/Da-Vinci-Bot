# Plugging into DaVinci, and phase 3

## Swapping the base engine

DaVinci finds its base engine through the `BaseEnginePath` option (default `./engines/patricia`, relative to the repo). To use your engine:

1. **Build it** and copy the binary into the repo, for example `engines/vitruvius`. Add it to `.gitignore`, like Patricia's binary.
2. **For a one-off test,** set the option: in En Croissant, set DaVinci's `BaseEnginePath` to your binary's path; in lichess-bot, add `BaseEnginePath: engines/vitruvius` under `uci_options` in `lichess/config.davinci.yml` (DaVinci resolves relative paths against the repo root, wherever it is started from).
3. **To make it the default,** change `BaseEnginePath`'s default in `wrapper/engine.py` (`OPTIONS` list) and update `DESIGN.md` section 2.

Check your engine against the contract in chapter 8 first: options, `movetime` precision, bound lines, `isready` during search, and fast `quit`.

## Testing the swap

1. **DaVinci's own tests:** `test_real_patricia_default_path` in `tests/test_davinci_uci.py` drives DaVinci with a real base engine. Run it with `BaseEnginePath` pointing at your engine (copy the test, change the path).
2. **The style test:** `python -m tools.style_test --engine engines/vitruvius --positions 1000 --movetime 100` measures how often DaVinci-on-your-engine matches your moves. Compare with Patricia's numbers in `DESIGN.md` section 17.
3. **The strength test:** DaVinci on your engine against DaVinci on Patricia:

```bash
python -m tools.match --a ./davinci --opts-a BaseEnginePath=engines/vitruvius \
    --b ./davinci --name-a DaVinci-own --name-b DaVinci-Patricia --games 200 --tc 10+0.1
```

4. **The Elo gap, engine to engine:** `python -m tools.match --a engines/vitruvius --b engines/patricia ...`. This is the number to watch grow over the months.

## What changes in DaVinci's numbers

DaVinci's style layer costs strength in proportion to how much it overrides the base engine (the measured -74 Elo at a 0.5% margin is against Patricia). With a weaker base engine, that cost is the same *relative* cost, on a lower base. Your human opponents won't notice the difference between a 2900 and a 3400 engine. Your own pride will, which is the point of phase 2.

## Phase 3: style inside the search

Today, style acts only at the root: DaVinci picks among moves Patricia already rates nearly equal. With your own engine you can put the style model **inside** the search, where it shapes *which lines get explored*, not just which final move is chosen. Ideas, from safest to boldest:

1. **Root ordering bias.** At the root, order moves with near-equal scores by style score. It's free in strength (ordering only) and mostly reproduces DaVinci's current behaviour, cheaply and with full depth.
2. **History initialisation.** Seed the quiet-move history table at the start of each search with your style model's preferences (scaled small). The engine then explores "your" moves first everywhere in the tree, which shapes its PVs and plans towards your style. Ordering never changes the minimax value at a fixed depth, only *which* equally-good line is found first and how fast. So this is nearly free in strength, if the bonus is small enough not to hurt ordering.
3. **A root score bonus.** Add `λ × style_score(move)` to each root move's score (in cp), with a small λ. That's DaVinci's margin idea expressed inside the search, with exact scores from the same search instead of separate checks.
4. **Style in the evaluation.** Add terms that reward your style's preferences (attacking chances, open files near the enemy king) with tuned weights. This changes *what the engine thinks is good*, so it costs strength unless the terms are genuinely correct. SPRT will tell you.
5. **A style NNUE.** Train an extra output head, or a second small net, on *your* games' moves, and blend it into move ordering. It's a research project: great fun, and hard to keep strong.

Use the same features as DaVinci's style model (`style/features.py`) for 1 to 3, so phase 3 reuses milestone 2's work. Port `features()` and `score_moves()` to C++, and **test the port against the Python version** on thousands of positions. Same idea as DaVinci's train/serve skew rule: the C++ and Python features must produce identical indices.

**Measure every step with both tests:** `tools/style_test.py` (does it play more like you?) and SPRT or `tools/match.py` (what does it cost?).
