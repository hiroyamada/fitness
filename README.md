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

Browser instead of the simulator: `make web` (http://localhost:8082).

## Import your PUSH history

Export your data from PUSH (JSON), put it anywhere (files named `PUSH_*` are gitignored), then:

    cd api && uv run overload-import-push ../PUSH_workout_data.json

Re-running is safe: workouts already imported are skipped. lbs are converted to kg; drop sets, unilateral sides and supersets are kept; exercises not in the catalog become custom exercises. Then open the app and go through onboarding: the generator picks lifts you already know and carries over your last weights.

## AI features (optional)

"Plan a workout" on Today and "Suggest swaps" on an exercise use Claude. Give the API credentials on the Mac that runs it, then restart `make api`:

    ant auth login        # or: export ANTHROPIC_API_KEY=...

Without credentials everything else works and those screens say how to connect. `make eval` runs the AI eval set against the real model (a few cents per run); results go to `api/evals/results/`.

Other: `make check` (lint + typecheck + tests), `make gen-client` after any API change.
