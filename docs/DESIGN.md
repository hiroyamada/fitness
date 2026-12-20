# Overload: design notes

A personal, non-distributed build inspired by the *category* of adaptive lifting apps. Own name,
own UI, own exercise data. The goal was to practice TypeScript and Python end to end, the way a
real product slice would ship.

Sections 1-10 are the original plan, kept with corrections where the build diverged (marked
"as built" or "planned"). Section 11 records what was actually built.

---

## 1. What the product does (scope)

Core loop: **onboard → generate a program → log a workout → engine adapts next session → see progress.**

| # | Feature | In MVP? |
|---|---------|---------|
| F1 | Onboarding: goal (hypertrophy/strength), experience, days/week, session length, equipment | ✅ |
| F2 | Program generation: split + exercises + sets/reps/rest per day | ✅ (rule-based) |
| F3 | Workout logger: weight, reps, RIR per set; rest timer; warm-up/drop sets; supersets | ✅ |
| F4 | Progression engine: next-session load/reps/sets from performance | ✅ |
| F5 | Readiness check-in (sleep, stress, soreness) scales the day's volume | ✅ |
| F6 | Progress: weekly sets per muscle, e1RM trend per lift | ✅ |
| F7 | Custom exercises, reorder, swap exercise | ✅ |
| F8 | LLM features: "generate a one-off 45-min workout", "swap for something knee-friendly" | ✅ (weekly summary not built) |
| F9 | Body measurements + photos | v3 |
| F10 | Lock-screen Live Activity (rest timer), widgets, Apple Watch | v3 |

Out of scope: payments, social, app-store distribution (run via Expo dev build on your own phone/simulator).

---

## 2. Architecture

```
┌──────────────────────────┐   sync (HTTPS/JSON)  ┌───────────────────────────┐
│ app/ (TypeScript)        │  ──────────────────▶ │ api/  (Python, FastAPI)   │
│ Expo / React Native      │  typed client gen'd  │ routers → services →      │
│ persisted outbox (offline)│  from OpenAPI        │ SQLAlchemy models         │
│ Reanimated, SVG, Haptics │ ◀──────────────────  │ engine/ (pure Python)     │
└──────────────────────────┘                      │ ai/ (Claude, validated)   │
                                                  └─────────────┬─────────────┘
                                                               │
                                                        SQLite (WAL)
```

**Why this split**
- **Python owns the domain logic** (program generation, progression, analytics). It's the "interesting" code, it's pure, and it's testable with pytest + hypothesis.
- **TypeScript owns UX and state** (the logger is the hardest UI: timers, offline logging, partial sessions, gestures).
- **OpenAPI is the contract.** FastAPI emits the schema; `openapi-typescript` + `openapi-fetch` generate the TS client. One source of truth for types across the language boundary — a good interview talking point.

**Stack**
- `api/`: Python 3.13, FastAPI, Pydantic v2, SQLAlchemy 2.0 + Alembic, `uv` for deps, pytest, ruff, mypy (strict).
- `app/`: Expo (latest SDK) + React Native, TypeScript strict, Expo Router, TanStack Query, AsyncStorage for the offline logger state and outbox (see §5), typed client generated from OpenAPI. Planned: Jest + React Native Testing Library, Maestro for e2e flows.
- UI/feel: Reanimated + Gesture Handler, `expo-haptics`, hand-rolled `react-native-svg` charts, a custom number-pad sheet, and plain `StyleSheet` with design tokens in `theme/tokens.ts`. See §6.1. (Fewer dependencies than first planned: each one was a thin win over ~50 lines of our own code.)
- Auth: single-user. One password (`OVERLOAD_PASSWORD`) and a signed httpOnly session cookie, or the same token as a bearer header from native. SQLite for local dev and tests, Postgres (Supabase) in production.

---

## 3. Domain model

```
User ─1:1─ Profile(goal, experience, days_per_week, session_minutes, equipment[], unit)
Exercise(id, name, primary_muscle, secondary_muscles[], equipment, pattern,
         load_increment_kg, is_compound, video_url?, user_id? /* custom */)

Program(id, user_id, split_type, status, created_at)
 └─ Mesocycle(id, program_id, index, weeks=5, deload_week=5)
     └─ PlannedWorkout(id, mesocycle_id, week, day_index, name)    // "Upper A"
         └─ PlannedExercise(id, workout_id, exercise_id, order,
                            superset_group?, rep_min, rep_max, target_rir,
                            rest_sec, sets, target_load_kg?)

WorkoutSession(id, user_id, planned_workout_id?, started_at, finished_at, readiness_id?)
 └─ LoggedSet(id, session_id, exercise_id, set_index, set_type /* warmup|working|drop */,
              load_kg, reps, rir?, completed_at)

ReadinessCheckin(id, user_id, date, sleep 1-5, stress 1-5, soreness{muscle: 1-5})
```

Notes
- Store everything in **kg**; convert at the edge.
- `LoggedSet` is append-only-ish — it's the source of truth; plans are derived.
- `PlannedExercise` for week N+1 is **materialised after** week N's session is logged (so you can show "why did this change?").

---

## 4. The progression engine (the heart of it)

Pure functions in `api/engine/`, no DB access. Inputs are dataclasses, outputs are dataclasses.

### 4.1 Load/rep progression — double progression with RIR
For each exercise, after a session:
```
working = [s for s in sets if s.type == "working"]
if all(s.reps >= rep_max and s.rir <= target_rir + 1 for s in working):
    next_load = load + increment          # 2.5 kg upper / 5 kg lower, or exercise.load_increment
    next_reps = rep_min
elif any(s.reps < rep_min for s in working) or avg_rir < target_rir - 1:
    failures += 1
    next_load = load if failures < 2 else round_to_plate(load * 0.9)   # back off after 2 misses
else:
    next_load = load                      # chase reps
```
Also compute **e1RM** per set (Epley: `w * (1 + reps/30)`, adjusted by RIR → `reps + rir`) for analytics and for picking loads on swapped exercises.

### 4.2 Volume progression per muscle (mesocycle)
- Start each muscle at a conservative weekly set count (e.g. 8–10 sets/week, lower for beginners).
- Each week, per muscle: if performance held/improved **and** soreness ≤ 3 → +1–2 sets; if performance dropped → hold; if dropped two weeks running → trigger early deload.
- Week 5 = **deload**: ~50% sets, same loads, RIR +2.

### 4.3 Readiness modifier (per session)
`score = f(sleep, stress, soreness_for_today's_muscles)` → multiplier on sets (e.g. 0.7–1.0) and +1 RIR when low. Never auto-increases above plan.

### 4.4 Program generation (rule-based first)
`(days_per_week, experience, equipment, session_minutes) → split` (full body ≤3 days, upper/lower 4, PPL 5–6) → fill slots by movement pattern (squat, hinge, h-push, v-push, h-pull, v-pull, isolation) from the exercise library filtered by equipment → sets from a time budget.

**Make the engine explainable**: every change returns a `reason` string ("All sets hit 12 reps at RIR 1 → +2.5 kg"). Show it in the UI. Huge UX win, and great for testing.

---

## 5. API (FastAPI)

```
POST /onboarding                    → Profile + generated Program
GET  /program/current               → mesocycle, weeks, workouts
GET  /workouts/next                 → today's PlannedWorkout (readiness-adjusted)
POST /readiness                     → ReadinessCheckin
POST /sessions                      → start session
POST /sessions/{id}/sets            → log a set (idempotency key from client)
PATCH /sessions/{id}/sets/{set_id}
POST /sessions/{id}/finish          → runs engine, returns diff for next session
GET  /exercises?muscle=&equipment=
POST /exercises                     → custom exercise (v2)
GET  /analytics/volume?weeks=8      → sets per muscle per week
GET  /analytics/e1rm/{exercise_id}
POST /ai/workout                    → v2: LLM one-off workout (validated against schema)
```

Layering: `routers/` (HTTP only) → `services/` (orchestration, transactions, SQLAlchemy queries) and `engine/` (pure). The engine stays import-free of FastAPI/SQLAlchemy. (As built there is no separate repositories layer; services query the session directly.)

---

## 6. Mobile app (Expo / React Native)

Why Expo: TypeScript all the way, file-based routing, real native modules (haptics, blur, SQLite, Live Activities later), and you run it on your own iPhone with a dev build — no App Store needed.

Screens (Expo Router, tab bar: Today · Program · Progress · Profile)
1. **Onboarding** — full-screen paged wizard, big tap targets, animated progress bar.
2. **Today** — readiness check-in (three sliders with haptic ticks) → hero card for the next workout → "Start".
3. **Logger** (modal stack, the core screen):
   - Exercise cards; set rows pre-filled with targets; **tap the checkmark to complete** (haptic + row animates to done state).
   - Swipe a set row left to delete, right to duplicate; long-press to mark drop set.
   - Weight/reps entry via a custom **number-pad sheet** with ± plate steps — never the system keyboard.
   - Rest timer pinned at the bottom; stored as `rest_ends_at` so it survives backgrounding; local notification when done; (v3) Live Activity / Dynamic Island.
   - Supersets shown as a joined group with a coloured rail.
4. **Session summary** — engine's diff ("Bench +2.5 kg next time — all sets hit 10 @ RIR 1"), PRs with a small celebration animation.
5. **Program** — horizontally paged weeks, day cards.
6. **Progress** — muscle-volume bars and e1RM lines (SVG), muscle heat-map body figure (SVG) for the week.

### 6.1 Sleekness budget (what "polished" means here)
- **Design tokens first**: one file for colour (dark-first), spacing (4-pt grid), radius, type scale (one font family), motion durations. Every component reads tokens — that's most of looking sleek.
- **Motion**: Reanimated layout animations for list insert/remove, spring press-scale (0.97) on buttons, nothing longer than ~300 ms.
- **Haptics**: light on set complete, medium on PR, selection ticks on sliders/number pad.
- **Native feel**: bottom sheets over modals, blur on tab bar/header, safe areas correct, 60 fps logger (FlashList, memoised rows).
- **Empty/loading states** designed, not defaulted (skeletons, not spinners).
- Not worth it early: custom illustrations, theming, Android-specific polish.

### 6.2 Data & offline
- The phone is the **source of truth during a workout**. Sets are written to local state immediately (client-generated UUIDs; as built, AsyncStorage rather than SQLite); a persisted outbox pushes them to the API with idempotency keys. Gyms have bad signal — this is the right call and a good interview story.
- Program/plans are pulled from the API and cached locally; the engine runs server-side on `finish`, and the next session's plan syncs down.
- TanStack Query for server state; a reducer (`features/logger/state.ts`) for active-session UI state (as built, no Zustand).

## 7. LLM layer

Use the LLM only where rules are clumsy, and **always behind a schema**:
- One-off workout: prompt with profile + recent volume + available equipment + exercise library IDs → structured output → Pydantic-validate → reject/repair if it references unknown exercise IDs.
- "Swap this exercise because X" → choose from a pre-filtered candidate list (LLM ranks, code decides).
- (Not built) weekly summary in plain language from analytics JSON.

The engine stays deterministic; the LLM proposes, code disposes. Add a small eval set (`api/evals/`) of profiles → assert constraints (equipment respected, time budget, no unknown IDs).

---

## 8. Repo layout (as built)

```
api/
  pyproject.toml, alembic/, evals/
  src/overload_api/{main.py, serve.py, mcp_server.py, db.py, models.py, schemas.py,
                    routers/, services/, engine/, ai/, importers/, seed/exercises.json}
  tests/{engine/, ...}
app/
  package.json, app.json
  src/app/            Expo Router screens: (tabs)/, onboarding, session/, summary/, ...
  src/{components/, theme/tokens.ts, features/logger/, sync/outbox.ts, api/ (generated)}
deploy/               deploy.sh, overload.service, mcp.sh
docs/DESIGN.md
Makefile
```

---

## 9. Milestones

| M | Deliverable | Practice focus |
|---|-------------|----------------|
| 0 | Repo, tooling, `make dev`, Expo dev build on simulator + your phone, seed ~60 exercises | uv, ruff, mypy, tsconfig strict, dev client |
| 1 | `engine/` with full pytest + hypothesis coverage (no DB, no web) | Python typing, pure design, property tests |
| 2 | FastAPI + DB: onboarding, program, sessions, sets | API design, SQLAlchemy, Alembic, transactions |
| 3 | Expo app: tokens + UI kit, onboarding, logger with local SQLite + sync queue | TS, RN, offline-first |
| 4 | Finish-session → engine diff → summary screen; analytics charts | end-to-end feature slice |
| 5 | LLM one-off workouts + evals | structured outputs, validation, evals |
| 6 | Polish pass (motion, haptics, empty states), Maestro e2e, Live Activity rest timer | native feel |

M1 first is deliberate: the engine is the riskiest, most interview-relevant logic and needs nothing else to exist.

---

## 10. Interview talking points this project gives you
- Contract-first across languages (OpenAPI → TS types).
- Pure domain core vs. I/O shell; why the engine is easy to test.
- Offline-first mobile: local source of truth, persisted outbox, idempotent writes.
- Explainability as a product feature (`reason` on every change).
- LLM integration done safely: constrained choices, schema validation, evals.
- Tradeoffs you chose not to make (Expo over Swift, single-user auth, rule-based v1, engine server-side not on-device).

## 11. As built (Dec 2026)

- Done: everything in v1 (F1–F7). Program generation, double progression with deload, readiness check-in, mesocycle/volume progression, offline logger with outbox sync, progress analytics, PUSH history import.
- Logger sync: per-set idempotent `PUT /sessions/{id}/sets/{client_uuid}`; the outbox lives in AsyncStorage, coalesces edits per set and retries with backoff. Finish drains it first, so a summary never misses a set.
- AI (F8), built Dec 2026 on Claude (`claude-opus-5-5`, structured outputs, server-side refusal fallbacks):
  - **Plan a workout**: free-text request ("upper body, sore knee, 45 min") → `POST /ai/workout` returns a proposal; `POST /sessions/custom` starts it. Custom sessions record history and PRs but never touch program targets.
  - **Swap with a reason**: `POST /program/exercises/{id}/swap-suggestions` ranks same-pattern alternatives against why you want to swap; picking one goes through the existing PATCH.
  - Guardrails, all in code: the model only sees candidates the code built (your equipment, same pattern for swaps); `ai/validate.py` rejects unknown or duplicate ids, clamps every number, and trims to the time budget; one retry with the issues; loads always come from history. The planner is a protocol, so tests use a fake and never touch the network.
  - Evals: `api/evals/` (8 workout + 3 swap cases) graded by code: equipment, injuries, focus, fatigue, time budget, first-try validity. `make eval` runs them against the real model.
- Written plans (Dec 2026): a plan you wrote yourself (spreadsheet, coach, or Claude) can replace the generated program.
  - `services/plan.py` owns every plan edit: `replace_program`, add/remove/move a slot, update a slot, rename a day, plan name and notes. Exercises resolve by catalog id or exact name, and everything is resolved before anything is written, so a bad name changes nothing.
  - A written plan has `adaptive_volume = false`: sets stay as written, no week-to-week set changes and no deload week. Per-exercise double progression still runs after every session. Days still run in order, so a missed day comes up next.
  - Plan and exercise notes are stored and shown on Today, the Program tab and in the logger.
  - CSV import: `overload-import-plan plan.csv --name ... [--dry-run]` (free-text lines above the header become the plan notes; handles BOMs, "6–10", "2–3 min", "BW", "≈26").
- MCP server (`overload_api/mcp_server.py`, `overload-mcp`): stdio server for Claude Code or Claude Desktop on the same Mac. Read tools (`get_plan`, `search_exercises`, `recent_sessions`, `exercise_history`, `training_summary`) and edit tools (`update_exercise`, `add_exercise`, `remove_exercise`, `move_exercise`, `rename_day`, `update_plan_info`, `replace_plan`), annotated read-only / destructive so the client can ask before risky calls. It calls the service layer directly against the same SQLite file as the API (WAL), so the app shows changes on the next refresh. Errors from the service come back as tool errors Claude can read and fix. Remote use (claude.ai, the phone app) would need the server deployed over Streamable HTTP with auth; not done.
- Web + home server (Dec 2026): the Expo app also builds as a static single-page web app (`web.output: single`, `app/public/index.html` adds Home Screen meta). `overload_api.serve` is the production entry point: the API mounted at `/api` (its `/program` and `/profile` clash with the app's pages) and the web build at `/` with an index.html fallback. Same origin, so no CORS. It runs on a home Ubuntu box under systemd, bound to localhost, with `tailscale serve` for HTTPS on the tailnet; there is no public exposure and no auth beyond Tailscale. `deploy/deploy.sh` rsyncs the working tree, installs from `uv export` into a plain venv (no uv on the server), backs up SQLite and runs Alembic before restarting. The MCP server runs there too, over `ssh -T`, so Claude edits the live database.
- Vercel + Supabase (Dec 2026): Tailscale on the phone drained the battery, so production moved off the tailnet. One Vercel project with Services (beta): the Expo web export and the FastAPI app as a Python function, `/api` rewritten to the API with the prefix stripped, both in `hnd1`. Supabase Postgres in Tokyo holds the data in a private `overload` schema (not exposed through Supabase's REST API) owned by a dedicated login role, connected through the transaction pooler, so psycopg prepared statements are off and the client pool is small. The models needed no changes; one migration's boolean default did (`sa.true()`), and the whole suite passes against Postgres. Going public required auth: a single password checked in middleware that fails closed on Vercel when no password is set. `overload-copy-db` moved the data from the home server's SQLite. The `deploy/` self-hosted path still works.
