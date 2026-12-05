# Overload

Personal adaptive strength-training app. Python (FastAPI) backend + Expo/React Native app.
See [DESIGN.md](DESIGN.md).

```
api/   FastAPI, SQLAlchemy, pure training engine in src/overload_api/engine
app/   Expo (React Native, TypeScript), Expo Router, typed client generated from the API's OpenAPI
```

## Run

    make install
    make api        # terminal 1: http://localhost:8000/docs
    make ios        # terminal 2: dev build on the iOS simulator (first build takes a while)

Browser instead of the simulator: `make web` (http://localhost:8082). For the deployed version, see [Home server](#home-server-tailscale).

## Import your PUSH history

Export your data from PUSH (JSON), put it anywhere (files named `PUSH_*` are gitignored), then:

    cd api && uv run overload-import-push ../PUSH_workout_data.json

Re-running is safe: workouts already imported are skipped. lbs are converted to kg; drop sets, unilateral sides and supersets are kept; exercises not in the catalog become custom exercises. Then open the app and go through onboarding: the generator picks lifts you already know and carries over your last weights.

## AI features (optional)

"Plan a workout" on Today and "Suggest swaps" on an exercise use Claude. Give the API credentials on the Mac that runs it, then restart `make api`:

    ant auth login        # or: export ANTHROPIC_API_KEY=...

Without credentials everything else works and those screens say how to connect. `make eval` runs the AI eval set against the real model (a few cents per run); results go to `api/evals/results/`.

## Your own plan and Claude (MCP)

Load a plan from a CSV (header row `Day, Exercise, Sets, Reps, Start (kg), Rest, Notes`; any lines above it become the plan's notes). It replaces the active program; history is kept:

    cd api && uv run overload-import-plan ~/Downloads/plan.csv --name "3 Upper / 1 Lower" --dry-run
    cd api && uv run overload-import-plan ~/Downloads/plan.csv --name "3 Upper / 1 Lower"

To let Claude read your training and edit the plan, register the MCP server. With the home server (below), it runs there over SSH against the live database:

    claude mcp add overload -- ssh -T user@your-server overload/app/mcp.sh                # Claude Code

For Claude Desktop, add to `~/Library/Application Support/Claude/claude_desktop_config.json`:

    {"mcpServers": {"overload": {"command": "ssh", "args": ["-T", "user@your-server", "overload/app/mcp.sh"]}}}

(Without the server: `claude mcp add overload -- uv --directory "$PWD/api" run overload-mcp` uses this Mac's database.)

Then ask things like "swap Thursday's incline bench for dumbbells" or "I've stalled on lateral raises, look at my history and adjust". The app picks up changes when you switch back to it. Claude on the web can't reach it: the server is only on your tailnet.

## Home server (Tailscale)

The API and the web app run on the home server, reachable only over Tailscale:

    https://your-server.your-tailnet.ts.net          # web app (Add to Home Screen on the iPhone)
    https://your-server.your-tailnet.ts.net/api      # API

`make deploy` builds the web app, syncs the code over SSH, installs into `~/overload/venv`, backs up the database, runs migrations and restarts the `overload` systemd service. Uvicorn listens on 127.0.0.1:8000 and `tailscale serve` puts HTTPS in front (one-time: `sudo tailscale serve --bg http://127.0.0.1:8000` on the server). The first deploy used `deploy/deploy.sh --seed-db` to copy this Mac's database; from then on the server's copy is the real one (`~/overload/data/overload.db`, backups in `~/overload/backups/`).

- Native app: `cp app/.env.example app/.env` (sets `EXPO_PUBLIC_API_URL` to the server) and restart `make app`.
- AI features on the server: `ANTHROPIC_API_KEY=...` in `~/overload/overload.env` (mode 600), or `ant auth login` as that user, then `sudo systemctl restart overload`.
- Logs: `ssh user@your-server journalctl -u overload -f`.
- Plan import on the server: `ssh user@your-server 'cd overload/app/api && OVERLOAD_DB_URL=sqlite:///$HOME/overload/data/overload.db ../../venv/bin/overload-import-plan /path/to/plan.csv --name "..."'` (or just ask Claude over MCP).

Other: `make check` (lint + typecheck + tests), `make gen-client` after any API change.
