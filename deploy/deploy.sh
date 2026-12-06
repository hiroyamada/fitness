#!/usr/bin/env bash
# Deploy the API and the web app to the home server over SSH.
#
#   OVERLOAD_HOST=user@my-server deploy/deploy.sh             # build, sync, migrate, restart
#   OVERLOAD_HOST=user@my-server deploy/deploy.sh --seed-db   # first time only: copy the local database up
#
# OVERLOAD_HOST can also live in deploy/deploy.env (gitignored; see deploy/deploy.env.example).
#
# Server layout (~/overload):  app/ (code, replaced on every deploy)  venv/  data/overload.db
#                              backups/ (DB copy before every migration)  overload.env (optional)
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
# shellcheck disable=SC1091
[[ -f "$ROOT/deploy/deploy.env" ]] && source "$ROOT/deploy/deploy.env"
HOST="${OVERLOAD_HOST:?Set OVERLOAD_HOST (user@host) or create deploy/deploy.env, see deploy/deploy.env.example}"
SEED_DB=0
[[ "${1:-}" == "--seed-db" ]] && SEED_DB=1

# Fail fast instead of hanging if the tailnet connection stalls (it happens on flaky Wi-Fi).
SSH_OPTS=(-o ConnectTimeout=15 -o ServerAliveInterval=10 -o ServerAliveCountMax=3)
ssh() { command ssh "${SSH_OPTS[@]}" "$@"; }
export RSYNC_RSH="ssh ${SSH_OPTS[*]}"

cd "$ROOT"
echo "==> Building the web app"
(cd app && rm -rf dist && npx expo export -p web >/dev/null)

echo "==> Locking Python dependencies"
(cd api && uv export --frozen --no-dev --no-emit-project --quiet -o "$ROOT/deploy/.requirements.txt")

echo "==> Syncing code to $HOST"
ssh "$HOST" 'mkdir -p ~/overload/app/api ~/overload/app/app ~/overload/data ~/overload/backups'
EXCLUDES=(--exclude .venv --exclude data/ --exclude '__pycache__' --exclude '.*_cache' --exclude '*.db' --exclude 'PUSH_*' --exclude .env)
rsync -az --delete "${EXCLUDES[@]}" api/ "$HOST:overload/app/api/"
rsync -az --delete app/dist/ "$HOST:overload/app/app/dist/"
rsync -az deploy/.requirements.txt deploy/overload.service deploy/mcp.sh "$HOST:overload/app/"
rm -f deploy/.requirements.txt

if [[ $SEED_DB == 1 ]]; then
  if ssh "$HOST" 'test -e ~/overload/data/overload.db'; then
    echo "The server already has a database; refusing to overwrite it." >&2
    exit 1
  fi
  echo "==> Copying the local database to the server"
  TMP="$(mktemp -d)"
  sqlite3 api/data/overload.db ".backup '$TMP/overload.db'"
  rsync -a "$TMP/overload.db" "$HOST:overload/data/overload.db"
  rm -rf "$TMP"
fi

echo "==> Installing, migrating and restarting on the server"
ssh "$HOST" bash -s <<'REMOTE'
set -euo pipefail
cd ~/overload
[[ -x venv/bin/python ]] || python3 -m venv venv
venv/bin/pip install -q --upgrade pip
venv/bin/pip install -q -r app/.requirements.txt
venv/bin/pip install -q --no-deps -e app/api

export OVERLOAD_DB_URL="sqlite:///$HOME/overload/data/overload.db"
if [[ -e data/overload.db ]]; then
  sqlite3 data/overload.db ".backup 'backups/overload-$(date +%Y%m%d-%H%M%S).db'"
  ls -1t backups/overload-*.db | tail -n +21 | xargs -r rm --   # keep the newest 20
fi
(cd app/api && ../../venv/bin/alembic upgrade head)

sed -e "s|__USER__|$USER|g" -e "s|__HOME__|$HOME|g" app/overload.service \
  | sudo tee /etc/systemd/system/overload.service >/dev/null
sudo systemctl daemon-reload
sudo systemctl enable --quiet overload
sudo systemctl restart overload
for _ in $(seq 20); do curl -fs localhost:8000/health && echo && exit 0; sleep 0.5; done
echo "The service didn't come up:" >&2
sudo journalctl -u overload -n 30 --no-pager >&2
exit 1
REMOTE
echo "==> Done"
