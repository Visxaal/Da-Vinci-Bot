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
- **To try one,** challenge it from your own account. Pick **casual blitz or rapid**, since that's all they accept for now.
- **Game records** are saved in `lichess-bot/game_records/`.

## What the configs do

- **Challenges:** casual only, blitz and rapid, base time 1 to 30 minutes, increment up to 20 s, one game at a time. To allow rated games, add `- rated` under `modes`. Keep Little DaVinci casual, since it plays weaker moves on purpose.
- **Moves come only from the engine.** Online books, cloud analysis and tablebases are off, and DaVinci's own opening book is used instead.
- **Clocks:** `move_overhead: 1000` sets aside 1 s per move for network lag. Increase it if a bot ever loses on time.
- **Draws and resignation:** draws are offered or accepted in dead-equal endgames, and the bots never resign.
- **Engine options** (`uci_options`): Threads, Hash and DaVinci's own options, such as `StyleMargin`, `OwnBook` and `StyleTemperature`, can all be set here.

## Profile

Lichess has no profile pictures, but you can describe each bot in its profile (Preferences, then Edit profile) and link to its image in the repo: `assets/davinci.png` or `assets/little-davinci.png`.
