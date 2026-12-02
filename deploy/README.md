# Running the bot 24/7 on Oracle Cloud (free)

Oracle Cloud's "Always Free" tier includes an ARM server (Ampere A1) that's enough for VitruvianBot. `setup-server.sh` installs everything on it, and a systemd service keeps the bot running: it starts at boot, and restarts if it ever crashes. The whole setup was tested on Ubuntu 24.04.

**Only run the bot in one place at a time.** Before starting it on the server, stop it on your Mac (`Ctrl-C`).

## 1. Create the Oracle account

1. Sign up at https://www.oracle.com/cloud/free/ (it asks for a card to verify you; Always Free resources aren't charged).
2. **Choose your home region carefully: it can't be changed later.** Lichess's servers are in Europe, so a European region (Frankfurt, Paris, Amsterdam, London...) keeps network lag low.

## 2. Make an SSH key on your Mac

```bash
ssh-keygen -t ed25519 -f ~/.ssh/oracle_davinci
```

```bash
cat ~/.ssh/oracle_davinci.pub
```

Copy that public key; you'll paste it into Oracle in the next step. (The file without `.pub` is your private key: never share it.)

## 3. Create the server

In the Oracle console: **Compute → Instances → Create instance**.

- **Image:** Canonical **Ubuntu 24.04** (it needs Python 3.11+, which 24.04 has).
- **Shape:** Ampere **VM.Standard.A1.Flex**, **2 OCPUs, 12 GB memory**. Look for the "Always Free-eligible" label: Oracle's free allowance changed in 2026, and sources disagree on whether it's 2 or 4 OCPUs, so stay within what the console marks as free.
- **Networking:** the defaults are fine (a new virtual network with a public IPv4 address). The bot only makes outgoing connections, so no ports need opening.
- **SSH keys:** "Paste public keys", then paste the key from step 2.

If it says **"Out of capacity"**, free ARM servers are temporarily taken in that availability domain. Try another availability domain, or try again later. It can take a few attempts.

Note the server's **public IP address** when it's running.

## 4. Log in

```bash
ssh -i ~/.ssh/oracle_davinci ubuntu@<public-ip>
```

## 5. Run the setup script

**If the GitHub repo is public:**

```bash
curl -fsSL https://raw.githubusercontent.com/Visxaal/Da-Vinci-Bot/claude/deploy/setup-server.sh -o setup-server.sh
```

```bash
bash setup-server.sh
```

**If the repo is private,** see "Private repo" below first.

It takes 10 to 20 minutes on the free server. It installs packages, clones the repo (`claude` branch) into `~/Da-Vinci-Bot`, and sets up Python. It builds Patricia for ARM with the NEON patch, then Stockfish (the optional stronger base engine), checking each one's bench fingerprint. It downloads the endgame tablebases (about 1 GB), installs lichess-bot, checks that DaVinci answers as an engine, validates the bot config, and installs the service. At the end it prints the next steps. `SKIP_STOCKFISH=1` or `SKIP_SYZYGY=1` in front of the command skips those parts.

## 6. Save the token and start the bot

Use a **fresh** Lichess token for VitruvianBot: https://lichess.org/account/oauth/token/create?scopes[]=bot:play&description=lichess-bot (logged in as the bot). On the server:

```bash
mkdir -p ~/.config/davinci-bot
```

```bash
read -rs TOKEN && printf '%s' "$TOKEN" > ~/.config/davinci-bot/davinci.token && unset TOKEN
```

(paste the token, press Enter; nothing is shown)

```bash
chmod 600 ~/.config/davinci-bot/davinci.token
```

```bash
sudo systemctl start davinci-bot@davinci-server
```

## 7. Check it's running

```bash
sudo systemctl status davinci-bot@davinci-server
```

```bash
journalctl -u davinci-bot@davinci-server -f
```

(`Ctrl-C` stops watching the log, not the bot.) VitruvianBot should now show as online on Lichess, and you can log out of the server: it keeps running.

## Everyday commands

| What | Command |
|---|---|
| Stop the bot | `sudo systemctl stop davinci-bot@davinci-server` |
| Start it again | `sudo systemctl start davinci-bot@davinci-server` |
| Update to the latest code | `cd ~/Da-Vinci-Bot && git pull && sudo systemctl restart davinci-bot@davinci-server` |
| Full update (also rebuilds Patricia, updates lichess-bot) | `bash ~/Da-Vinci-Bot/deploy/setup-server.sh` |
| Don't start at boot | `sudo systemctl disable davinci-bot@davinci-server` |

The server uses `lichess/config.davinci-server.yml`: identical to your Mac's `config.davinci.yml`, except 1 thread per game, since the free server has 2 cores. Edit it in the repo, push, then pull and restart on the server.

## Private repo

If the repo is private, the server needs read access to it. Use a **deploy key** (read-only, for this one repo):

1. On the server, make a key:

```bash
ssh-keygen -t ed25519 -f ~/.ssh/github_deploy -N ""
```

```bash
cat ~/.ssh/github_deploy.pub
```

2. On GitHub: the repo's **Settings → Deploy keys → Add deploy key**, paste it, and leave "Allow write access" **off**.
3. Tell git on the server to use it:

```bash
printf 'Host github.com\n  IdentityFile ~/.ssh/github_deploy\n' >> ~/.ssh/config
```

4. Copy the setup script over from your Mac (run this **on your Mac**, from the repo):

```bash
scp -i ~/.ssh/oracle_davinci deploy/setup-server.sh ubuntu@<public-ip>:
```

5. Back on the server, run it with the SSH URL:

```bash
REPO_URL=git@github.com:Visxaal/Da-Vinci-Bot.git bash setup-server.sh
```

## Keeping the free server

- **Idle reclamation:** Oracle may reclaim Always Free instances that look idle: under 20% CPU, network and memory use (95th percentile) over 7 days. The bot's matchmaking keeps it playing, which should keep CPU use up, but check the instance's **Metrics** page in the console after the first week. Some people report that upgrading the account to "Pay As You Go" (still free within the Always Free limits) avoids reclamation. I couldn't confirm that from Oracle's own pages, so check before relying on it.
- **Don't leave the account unused:** log in to the console now and then.
- **Updates:** Ubuntu cloud images install security updates automatically. Run `sudo apt upgrade` occasionally anyway, and reboot if it asks. The bot starts again by itself.
- **Back up nothing:** everything on the server can be rebuilt from the repo and a new token in a few minutes.

## Little DaVinci too?

Make `lichess/config.little-server.yml` the same way (copy `config.little.yml`), save `~/.config/davinci-bot/little.token` on the server, then:

```bash
sudo systemctl enable --now davinci-bot@little-server
```

Two bots on two cores is fine. SfumatoBot needs little CPU.
