#!/usr/bin/env bash
# Set up or update the WhatsApp worker on an x86 Ubuntu or Amazon Linux server.
# Run as the normal login user. Stop every other worker first: two workers on
# the same database can interfere with each other.
set -euo pipefail

repo=https://github.com/darshan260802/wedding-inviter-whatsapp.git
code=/opt/inviter/code
data=/opt/inviter/data
settings=/opt/inviter/worker.env

[[ $(uname -m) == x86_64 ]] || { echo "Use an x86_64 server."; exit 1; }

if ! command -v docker >/dev/null || ! command -v git >/dev/null; then
  if command -v apt-get >/dev/null; then
    sudo apt-get update && sudo apt-get install -y docker.io docker-buildx git
  else
    sudo dnf install -y docker git
  fi
fi
sudo systemctl enable --now docker

sudo mkdir -p "$data"
sudo chown 10001 "$data"
sudo chmod 700 "$data"
if [[ -d $code/.git ]]; then
  sudo git -C "$code" pull --ff-only
else
  sudo git clone "$repo" "$code"
fi

if ! sudo test -f "$settings"; then
  echo "Enter the same values the website uses. Typing stays hidden."
  lines=""
  for name in SUPABASE_URL SUPABASE_KEY INVITER_SECRET INVITER_STORE_FUNCTION; do
    value=""
    while [[ -z $value ]]; do read -rsp "$name: " value </dev/tty; echo; done
    lines+="$name=$value"$'\n'
  done
  printf %s "$lines" | sudo install -m 600 /dev/stdin "$settings"
fi

sudo docker build -t inviter "$code"

echo "Checking the settings against the database…"
if ! sudo docker run --rm --env-file "$settings" inviter \
  python -c 'import storage; storage.get("worker/alive")'; then
  echo "The settings did not work. Delete them with: sudo rm $settings"
  echo "Then run this script again."
  exit 1
fi

sudo docker rm -f inviter >/dev/null 2>&1 || true
# The data folder keeps WhatsApp logins across updates and restarts.
sudo docker run -d --name inviter --hostname inviter --init \
  --restart unless-stopped --shm-size 1g --env-file "$settings" \
  -e INVITER_HOME=/data -v "$data":/data \
  --log-opt max-size=10m --log-opt max-file=3 inviter >/dev/null
sudo docker image prune -f >/dev/null
sleep 5
sudo docker ps --filter name=inviter
echo "Worker started. Logs: sudo docker logs -f inviter"
