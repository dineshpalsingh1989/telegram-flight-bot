#!/usr/bin/env bash
# Runs the bot 24/7 on a Raspberry Pi (Raspberry Pi OS 64-bit) or a small Linux server (Ubuntu/Debian).
# On the Pi:  git clone https://github.com/dineshpalsingh1989/telegram-flight-bot.git && cd telegram-flight-bot
#             bash deploy/setup.sh      (or: DASHBOARD_LAN=<pi address> bash deploy/setup.sh  to open the dashboard at home)
# Then copy your private files from your PC (they are not in git), from the bot folder in PowerShell:
#   scp -r settings.json homes.json ai_usage.json brain users logs <user>@<pi>.local:~/telegram-flight-bot/
# and on the Pi:  sudo systemctl restart flightbot
# Stop the bot on your PC first: two copies fight over Telegram messages.
set -euo pipefail
cd "$(dirname "$0")/.."
if [ "$(uname -m)" = "armv7l" ] || [ "$(uname -m)" = "armv6l" ]; then
  echo "Warning: 32-bit system. Some packages may need building from source (slow). Raspberry Pi OS 64-bit is easier."
fi
sudo apt-get update -qq
sudo apt-get install -y -qq python3 python3-venv
python3 -m venv .venv
.venv/bin/pip install -q -r requirements.txt
sudo tee /etc/systemd/system/flightbot.service >/dev/null <<EOF
[Unit]
Description=Telegram flight bot
After=network-online.target
Wants=network-online.target

[Service]
User=$USER
WorkingDirectory=$PWD
Environment=PYTHONIOENCODING=utf-8
Environment=TZ=Asia/Kuala_Lumpur
Environment=DASHBOARD_LAN=${DASHBOARD_LAN:-}
ExecStart=$PWD/.venv/bin/python app.py
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
EOF
# the watchdog: every 2 minutes checks the bot answers, restarts it if frozen, tells you on Telegram
sudo tee /etc/systemd/system/flightbot-watchdog.service >/dev/null <<EOF
[Unit]
Description=Flight bot watchdog

[Service]
Type=oneshot
User=$USER
WorkingDirectory=$PWD
Environment=PYTHONIOENCODING=utf-8
Environment=TZ=Asia/Kuala_Lumpur
ExecStart=/usr/bin/python3 $PWD/deploy/watchdog.py
EOF
sudo tee /etc/systemd/system/flightbot-watchdog.timer >/dev/null <<EOF
[Unit]
Description=Run the flight bot watchdog every 2 minutes

[Timer]
OnBootSec=3min
OnUnitActiveSec=2min

[Install]
WantedBy=timers.target
EOF
sudo systemctl daemon-reload
sudo systemctl enable --now flightbot
sudo systemctl enable --now flightbot-watchdog.timer
echo "Running. Logs: journalctl -u flightbot -f"
echo "Dashboard (stays private): from your PC run  ssh -L 8000:127.0.0.1:8000 $USER@$(hostname).local  then open http://127.0.0.1:8000"
