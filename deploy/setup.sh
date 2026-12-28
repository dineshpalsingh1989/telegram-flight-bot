#!/usr/bin/env bash
# Runs the bot 24/7 on a small Linux server (Ubuntu/Debian, e.g. Google Cloud's free e2-micro).
# On the server:  git clone https://github.com/dineshpalsingh1989/telegram-flight-bot.git && cd telegram-flight-bot
#                 bash deploy/setup.sh
# Then copy your private files from your PC (they are not in git):
#   settings.json homes.json brain/ users/   ->  this folder, and:  sudo systemctl restart flightbot
# Stop the bot on your PC first: two copies fight over Telegram messages.
set -euo pipefail
cd "$(dirname "$0")/.."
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
ExecStart=$PWD/.venv/bin/python app.py
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
EOF
sudo systemctl daemon-reload
sudo systemctl enable --now flightbot
echo "Running. Logs: journalctl -u flightbot -f"
echo "Dashboard (stays private): from your PC run  ssh -L 8000:127.0.0.1:8000 <server>  then open http://127.0.0.1:8000"
