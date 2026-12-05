"""LLM features. The model only proposes; `validate` decides what is allowed.

- `drafts`: the structured shapes the model must return.
- `validate`: pure checks that turn a draft into something safe to run (or a list of issues).
- `planner`: the Claude-backed implementation, behind a small protocol so tests use a fake.
"""
