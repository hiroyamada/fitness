.PHONY: install api app web ios test lint typecheck gen-client check eval web-build deploy

install:            ## install Python and JS deps
	cd api && uv sync
	cd app && npm install

api:                ## run FastAPI on :8000 with reload (0.0.0.0 so a phone on the LAN can reach it)
	cd api && uv run uvicorn overload_api.main:app --reload --host 0.0.0.0 --port 8000

app:                ## start Metro / Expo dev server
	cd app && npx expo start

web:                ## preview in a browser (no simulator needed; no haptics/native tabs)
	cd app && npx expo start --web --port 8082

web-build:          ## static web build in app/dist (the API serves it at / via overload_api.serve)
	cd app && rm -rf dist && npx expo export -p web

deploy:             ## build and ship API + web to the home server (see deploy/deploy.sh)
	deploy/deploy.sh

ios:                ## build and run a dev build on the iOS simulator
	cd app && npx expo run:ios

test:
	cd api && uv run pytest -q

lint:
	cd api && uv run ruff check . && uv run ruff format --check .
	cd app && npx expo lint

typecheck:
	cd api && uv run mypy src tests evals
	cd app && npx tsc --noEmit

gen-client:         ## regenerate TS types from the FastAPI schema (no server needed)
	cd api && uv run python -c "import json; from overload_api.main import app; print(json.dumps(app.openapi(), indent=2))" > ../app/src/api/openapi.json
	cd app && npm run gen:api

# Real model calls (costs a few cents). Needs `ant auth login` or ANTHROPIC_API_KEY.
eval:
	cd api && uv run python -m evals.run

check: lint typecheck test
