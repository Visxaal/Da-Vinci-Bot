# Running the bots on Lichess

Both bots run on your Mac through [lichess-bot](https://github.com/lichess-bot-devs/lichess-bot), which connects an engine to a Lichess BOT account. Each bot needs its own account.

| Engine | Suggested account | Config |
|---|---|---|
| DaVinci | `VitruvianBot` | `config.davinci.yml` |
| Little DaVinci | `SfumatoBot` (Leonardo's soft-blending technique) | `config.little.yml` |

## One-time setup

**1. Create the accounts.** Sign up at https://lichess.org/signup once per bot. Use each account only for the bot: **an account that has played any game can't become a bot**. Lichess usernames can't be changed later, apart from capitalisation.

**2. Create a token for each account.** While logged in as the bot, open
https://lichess.org/account/oauth/token/create?scopes[]=bot:play&description=lichess-bot
and create the token. Lichess shows it only once. Save each in a private file (replace the `xxxx` with the token):

```bash
mkdir -p ~/.config/davinci-bot
```

```bash
printf '%s' 'xxxx' > ~/.config/davinci-bot/davinci.token
```

```bash
printf '%s' 'xxxx' > ~/.config/davinci-bot/little.token
```

```bash
chmod 600 ~/.config/davinci-bot/*.token
```

The tokens never go into the repo. `run-bot.sh` reads them from these files, or from the `LICHESS_BOT_TOKEN` environment variable.

**3. Install lichess-bot inside the repo.** The `lichess-bot/` folder is gitignored. lichess-bot needs **Python 3.11 or newer** (see "Python version" below if your default `python3` is older). Run these from the repo root:

```bash
git clone --depth 1 https://github.com/lichess-bot-devs/lichess-bot.git lichess-bot
```

```bash
python3 -m venv lichess-bot/venv
```

```bash
lichess-bot/venv/bin/pip install -r lichess-bot/requirements.txt
```

**4. Upgrade each account to a BOT and start it.** This is **irreversible**: the account can never play as a human again.

```bash
lichess/run-bot.sh davinci -u
```

Once the upgrade succeeds, the bot comes online. Stop it with `Ctrl-C`, then do the same for Little DaVinci:

```bash
lichess/run-bot.sh little -u
```

### Python version

If `run-bot.sh` says lichess-bot needs Python 3.11, rebuild its environment with a newer Python. With pyenv:

```bash
pyenv install -s 3.12
```

```bash
rm -rf lichess-bot/venv
```

```bash
"$(pyenv root)/versions/$(pyenv latest 3.12)/bin/python" -m venv lichess-bot/venv
```

```bash
lichess-bot/venv/bin/pip install -r lichess-bot/requirements.txt
```

DaVinci itself runs from the project's own `.venv`, so only lichess-bot needs this.

## Running

**To run it 24/7 on a free Oracle Cloud server instead of your Mac,** see `deploy/README.md`.


From the repo root, one terminal per bot:

```bash
lichess/run-bot.sh davinci
```

```bash
lichess/run-bot.sh little
```

A bot is online while its terminal runs. Stop it with `Ctrl-C`.

- **Keep the Mac awake.** `run-bot.sh` uses `caffeinate`, so the Mac won't idle-sleep. Closing the lid still sleeps a MacBook, though, so leave it open.
- **Both at once is fine:** DaVinci uses 4 threads and Little DaVinci 1.
- **To try one,** challenge it from your own account: any time control from 1-minute bullet to 60-minute classical.
- **Game records** are saved in `lichess-bot/game_records/`.

## What the configs do

**Challenges** (both bots):
- **Time controls:** bullet, blitz, rapid and classical, with 1 to 60 minutes base and up to 20 s increment.
- **Two games at once,** with one slot always kept free for humans. When several challenges wait, humans go first.
- **Rated games:** VitruvianBot accepts casual and rated. SfumatoBot (Little DaVinci) stays **casual only**, because it plays weaker human-style moves on purpose, and lichess-bot's own config says to accept rated games only with engines that try to win.

**Matchmaking:** after 10 idle minutes (Lichess allows a bot at most 100 games a day against other bots), each bot challenges another bot within 300 rating points, at 3+2 or 5+3. VitruvianBot's challenges are rated, SfumatoBot's casual. This earns a rating, fills the game history, and keeps the bots visible in the active bots list.

**Engine:**
- **Threads:** VitruvianBot uses 2 threads per game, so two games share the Air's 4 performance cores. SfumatoBot uses 1.
- **Speed:** up to 15 s per move, at most 2 s in the first 10 moves, and about 0.5 s for book moves.
- **Moves come only from the engine.** Online books, cloud analysis and tablebases are off, and DaVinci's own opening book is used instead.

**Clocks:** `move_overhead: 1000` sets aside 1 s per move for network lag. Increase it if a bot ever loses on time, especially in bullet.

**Draws and resignation:** draws are offered or accepted in dead-equal endgames, and the bots never resign.

**Engine options** (`uci_options`): Threads, Hash and DaVinci's own options, such as `StyleMargin`, `OwnBook` and `StyleTemperature`, can all be set here.

## Against other bots

lichess-bot tells DaVinci who it's playing (the `UCI_Opponent` option). Against another bot, DaVinci keeps its style but stops giving away strength that isn't part of it:

| Setting | Against humans | Against bots |
|---|---|---|
| Style margin | 0.5% (`StyleMargin`) | **0%** (`BotStyleMargin`): your move only when its check scores at least as well as the engine's |
| Book margin | 5% (`BookMargin`) | **2%** (`BotBookMargin`): your openings, minus lines a strong engine punishes |
| Time per move | about 1/30 of the clock, capped at 15 s (2 s in the opening) | about **1/20** of the clock (`BotMovesLeft`), **no caps** |
| Book move check | at most 0.5 s | the full budget |
| Threads | `Threads` | `BotThreads` (all cores; there's at most one bot game at a time) |

Little DaVinci keeps its wide human-style margins against bots too (`BotStyleMargin` and `BotBookMargin` default to 10% for it).

## Endgame tablebases

With the 3-, 4- and 5-piece Syzygy tables, the engine plays those endgames perfectly. Download them once (about 1 GB, resumable):

```bash
tools/get_syzygy.sh
```

They go in `engines/syzygy/` (gitignored), which the configs already point at (`SyzygyPath`). Without them, the bots simply play without tables.

## Choosing the base engine

DaVinci can run on top of Patricia (the default) or Stockfish. Build Stockfish once (it downloads its networks):

```bash
tools/build_stockfish.sh
```

Then add this under `uci_options` in the bot's config, and restart the bot:

```yaml
    BaseEnginePath: ./engines/stockfish
```

The style model, opening book and every setting above work the same on either. See `DESIGN.md` section 18 for measured strength and style on each.

## Profile and sharing

`lichess/PROFILE.md` has ready-to-paste bios and links for both bots, plus direct challenge links and ideas for where to share them.
