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

Other: `make check` (lint + typecheck + tests), `make gen-client` after any API change.
