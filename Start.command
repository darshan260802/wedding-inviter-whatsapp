#!/bin/zsh
set -eu
cd "$(dirname "$0")"
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
export PLAYWRIGHT_BROWSERS_PATH="$PWD/.inviter/browsers"
export UV_CACHE_DIR="$PWD/.uv-cache"
umask 077
if [[ ! -x .venv/bin/uvicorn || ! -f dist/index.html || ! -d .inviter/browsers/chromium-1260 ]]; then
  uv sync --locked
  npm ci --cache .npm-cache
  npm run build
  .venv/bin/playwright install chromium --no-shell
fi
echo "Open http://127.0.0.1:8765 in your browser. Keep this window open during delivery."
exec caffeinate -i .venv/bin/uvicorn main:app --host 127.0.0.1 --port 8765 --no-access-log
