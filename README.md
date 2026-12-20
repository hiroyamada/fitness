# Overload

An adaptive strength-training app: it generates a program, lets you log workouts offline in the gym, and adjusts your next session from what you actually lifted. A FastAPI backend owns the training logic, an Expo / React Native app owns the experience, and Claude helps in two places (planning a one-off workout, swapping an exercise) and through an MCP server that can read your training and edit your plan.

It is a personal single-user project, built to ship a complete product slice end to end across Python and TypeScript.

## Features

- **Onboarding and program generation.** Goal, experience, days per week, session length and equipment produce a split (full body, upper/lower, PPL) filled by movement pattern from a seeded exercise catalog.
- **Double progression with explanations.** After each session the engine decides load, reps and sets per exercise, and returns a human-readable reason ("all sets hit 12 reps at RIR 1, +2.5 kg"). Misses back off after two in a row.
- **Mesocycle volume progression and deload.** Weekly sets per muscle ramp up when performance holds, with a deload week at the end of each block.
- **Readiness check-in.** Sleep, stress and soreness scale the day's volume and add reserve, never exceeding the plan.
- **Workout logger.** Pre-filled set rows, custom number pad, rest timer that survives backgrounding, warm-up and drop sets, supersets, replace an exercise mid-workout, pick any day left in the week.
- **Offline logging.** Sets are saved locally and synced through a persisted outbox with idempotent writes.
- **Progress.** Weekly sets per muscle and estimated 1RM trends per lift, drawn with hand-rolled SVG charts.
- **AI features (optional).** "Plan a workout" turns a free-text request into a validated session; "Suggest swaps" ranks alternatives against your reason.
- **Written plans and MCP.** Import a plan from CSV, or let Claude edit it through an MCP server.
- **History import.** Imports a JSON export from the PUSH app (idempotent; lbs converted to kg).
- **Web build and Vercel deploy.** The same app runs in a browser; the web build and the API deploy together to Vercel, with Postgres on Supabase and a single-user password login.

## Architecture

```mermaid
flowchart LR
    subgraph Client["app/ (Expo, React Native, TypeScript)"]
        UI[Screens + logger] --> Q[TanStack Query]
        UI --> OB[(Outbox in AsyncStorage)]
    end
    subgraph Server["api/ (FastAPI, Python)"]
        R[routers] --> S[services]
        S --> E[engine: pure functions]
        S --> AI[ai: planner + validators]
        S --> DB[(SQLite via SQLAlchemy)]
    end
    Q -- "typed client generated from OpenAPI" --> R
    OB -- "PUT /sessions/id/sets/uuid" --> R
    AI -- "structured outputs" --> Claude[Claude API]
    MCP[MCP server, stdio] --> S
    CC[Claude Code / Desktop] --> MCP
```

**Backend (`api/`).** Routers are HTTP only, services orchestrate transactions and queries, and `engine/` is a pure-Python core (generator, double progression, volume, readiness, e1RM) with no database or web imports. SQLAlchemy 2.0 with Alembic migrations; SQLite in WAL mode.

**App (`app/`).** Expo Router screens under `src/app`, a logger feature (`features/logger`) with a reducer for in-session state, TanStack Query for server state, and design tokens in `theme/tokens.ts`. The API client is generated from the FastAPI OpenAPI schema (`openapi-typescript` + `openapi-fetch`), so request and response types are checked across the language boundary.

**Offline logging.** During a workout the phone is the source of truth. Every set change is applied locally, then queued in `sync/outbox.ts`: persisted, coalesced per set, retried with backoff. The endpoint is `PUT /sessions/{id}/sets/{client_uuid}`, so replays are safe. Finishing a session drains the outbox first, so the summary never misses a set.

**AI features.** The model only sees candidates the code built (your equipment, same movement pattern for swaps). `ai/validate.py` rejects unknown or duplicate exercise ids, clamps numbers and trims to the time budget, with one retry that feeds back the issues. Loads always come from your history, not the model. The planner sits behind a protocol, so tests use a fake and never hit the network. `api/evals/` holds 8 workout and 3 swap cases graded by code, run against the real model with `make eval`.

**MCP server.** `overload-mcp` is a stdio MCP server exposing read tools (plan, exercise search, recent sessions, exercise history, training summary) and edit tools (update, add, remove, move exercise; rename day; plan info; replace plan), annotated read-only or destructive. It calls the same service layer and SQLite file as the API; service errors come back as readable tool errors.

## Key decisions and tradeoffs

- **Python owns domain logic, TypeScript owns UX.** The engine is pure and property-tested (hypothesis); the logger is the hard UI problem.
- **OpenAPI as the contract.** One schema, generated types, no hand-written API types in the app.
- **Explainable engine.** Every change carries a `reason` shown in the UI, which also makes tests readable.
- **The LLM proposes, code disposes.** Constrained candidates in, schema and rule validation out, deterministic engine untouched.
- **Offline-first with idempotent writes** instead of optimistic online-only calls, because gym signal is bad.
- **SQLite locally, Postgres in production, one password.** SQLite keeps development and tests dependency-free; production runs the same models on Supabase Postgres (the suite passes on both). Auth is a single password and a signed, httpOnly session cookie, which is all one user needs; real accounts would be the next step for multi-user.
- **Fewer dependencies.** Charts, number pad and tokens are hand-rolled instead of pulled in.
- **Local MCP against the production database** instead of a remote MCP endpoint, which would need its own auth.

More detail in [docs/DESIGN.md](docs/DESIGN.md).

## Tech stack

- Backend: Python 3.13, FastAPI, Pydantic v2, SQLAlchemy 2.0, Alembic, `uv`, pytest, hypothesis, ruff, mypy (strict), Anthropic SDK, MCP SDK.
- App: Expo SDK 58, React Native, React 19, TypeScript, Expo Router, TanStack Query, Reanimated, Gesture Handler, react-native-svg, expo-haptics.

## Setup

Requirements: [uv](https://docs.astral.sh/uv/), Node 20+, and Xcode for the iOS simulator (or use the web build).

    make install          # uv sync + npm install
    make api              # API on http://localhost:8000 (docs at /docs)
    make ios              # in another terminal: dev build on the iOS simulator
    make web              # or: browser at http://localhost:8082

The app finds the API on localhost by default; set `EXPO_PUBLIC_API_URL` (see `app/.env.example`) to point it elsewhere.

### Tests and checks

    make test             # pytest (93 tests)
    make lint             # ruff + expo lint
    make typecheck        # mypy + tsc
    make check            # all of the above
    make gen-client       # regenerate TS types after changing the API

### Optional: AI features

Give the API credentials and restart it. Without them everything else works and those screens explain how to connect.

    export ANTHROPIC_API_KEY=...      # or: ant auth login
    make eval                         # real-model evals, costs a few cents

### Optional: import data

    cd api && uv run overload-import-push ../PUSH_workout_data.json     # PUSH export; files named PUSH_* are gitignored
    cd api && uv run overload-import-plan plan.csv --name "My plan" --dry-run

The plan CSV has the header `Day, Exercise, Sets, Reps, Start (kg), Rest, Notes`; lines above it become the plan notes. Importing replaces the active program and keeps history.

### Optional: edit your plan with Claude (MCP)

    claude mcp add overload -- uv --directory "$PWD/api" run overload-mcp

Then ask things like "swap Thursday's incline bench for dumbbells". For Claude Desktop, add the same command to its `claude_desktop_config.json` under `mcpServers`. To edit the deployed plan, pass the production database with `-e OVERLOAD_DB_URL=...` (see Deployment).

## Deployment

Production is one Vercel project (`vercel.json`, using Vercel Services, in beta) with two services: the Expo web export from `app/` and the FastAPI app from `api/` as a Python function, routed under `/api`. Data lives in Supabase Postgres in a private `overload` schema, reached through the transaction pooler by a dedicated role. Functions run in Tokyo (`hnd1`) next to the database.

Pushing to `main` deploys. Environment variables on the Vercel project:

| Variable | Purpose |
| --- | --- |
| `OVERLOAD_DB_URL` | `postgresql+psycopg://<role>.<project-ref>:<password>@<pooler-host>:6543/postgres?sslmode=require` |
| `OVERLOAD_PASSWORD` | the login password; without it the deployed API refuses every request |
| `OVERLOAD_SECRET` | signs session tokens; change it to sign every device out |
| `ANTHROPIC_API_KEY` | optional, enables the AI features |

Migrations run from your machine: `OVERLOAD_DB_URL=... uv run alembic upgrade head` (in `api/`). `uv run overload-copy-db <source-url> <target-url>` copies all rows between databases, e.g. a SQLite file into a fresh, migrated Postgres. To run the test suite on Postgres, set `OVERLOAD_TEST_DB_URL` to a throwaway schema.

`deploy/` still holds the earlier self-hosted setup (systemd unit, rsync deploy, Tailscale Serve), which runs `overload_api.serve` on any Linux box.

## Project layout

    api/
      src/overload_api/   routers/, services/, engine/, ai/, importers/, seed/, mcp_server.py, serve.py
      alembic/            migrations
      evals/              AI eval cases and runner
      tests/              pytest + hypothesis
    app/
      src/app/            Expo Router screens
      src/features/       logger, profile, auth
      src/sync/           offline outbox
      src/api/            generated OpenAPI client
    deploy/               self-hosted alternative: deploy script, systemd unit
    vercel.json           production deploy (web + API services)
    docs/DESIGN.md        design notes and as-built log

## Status and limitations

Working end to end for one user. Not built: multi-user accounts, remote (HTTP) MCP, the weekly AI summary, body measurements, Live Activities, and app-level tests (the app is covered by typecheck and lint only; the API has 93 tests). Distribution is via a local dev build or the web app, not the App Store.

## License

MIT, see [LICENSE](LICENSE).
