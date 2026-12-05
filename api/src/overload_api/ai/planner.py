"""Claude-backed planner. Pure in, structured out: no database access here.

The `Planner` protocol is what the service depends on; tests and evals swap in other
implementations. `ClaudePlanner` uses structured outputs (`messages.parse` with a Pydantic
model), so the response is schema-valid JSON; `validate` then checks what the schema can't.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Literal, Protocol, TypeVar

import anthropic
from anthropic.types.beta import BetaOutputConfigParam
from pydantic import BaseModel

from overload_api.ai.drafts import Candidate, SwapContext, SwapDraft, WorkoutContext, WorkoutDraft

MODEL = os.environ.get("OVERLOAD_AI_MODEL", "claude-opus-5-5")
FALLBACK_BETA = "server-side-fallback-2026-07-01"

T = TypeVar("T", bound=BaseModel)
Effort = Literal["low", "medium", "high", "xhigh", "max"]


class AIUnavailable(Exception):
    """Not connected, rate limited or unreachable: worth retrying later, not a bug."""


class AIFailed(Exception):
    """The model answered but not with something we can use (refusal, empty, invalid)."""


class Planner(Protocol):
    def workout(self, ctx: WorkoutContext, feedback: list[str] | None = None) -> WorkoutDraft: ...

    def swap(self, ctx: SwapContext, feedback: list[str] | None = None) -> SwapDraft: ...


def configured() -> bool:
    """Best-effort: is there a credential the SDK would pick up? (key, token or `ant` profile)"""
    if os.environ.get("OVERLOAD_AI", "").lower() == "off":
        return False
    if os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"):
        return True
    return (Path.home() / ".config" / "anthropic").exists()


WORKOUT_SYSTEM = """\
You plan single strength-training sessions for one lifter inside a training app.

You will get the lifter's request, a time budget, their goal and experience, and a candidate \
list of exercises they have equipment for. Each candidate shows how often they have done it \
recently; prefer exercises they know unless the request asks for something new.

Rules:
- Use only exercise ids from the candidate list, each at most once.
- Order: big compound movements first, isolation and core last.
- Respect every constraint in the request (injuries, equipment, body parts, things to avoid). \
If a body part hurts, leave out movements that load it rather than guessing at a lighter version.
- Fit the time budget. Roughly: each set takes its rest plus 45 seconds, plus about 1.5 \
minutes per exercise to set up. The app trims from the end if the plan runs long, so put the \
least important exercise last.
- Targets: compounds about 3-4 sets of 5-10 reps with 2-3 minutes rest; isolation 2-3 sets of \
10-15 with 60-90 seconds; timed holds use seconds in the rep fields. target_rir is reps in \
reserve, usually 1-2 (3 for beginners or when the lifter says they are tired or sore).
- Do not choose weights; the app sets them from the lifter's history.
- The rationale is for the lifter: one or two plain sentences, no lists."""

SWAP_SYSTEM = """\
You help a lifter replace one exercise in their training program.

You get the current exercise, the lifter's reason for swapping, and candidates that train the \
same movement pattern with equipment they have. Pick up to three candidates that best address \
the reason, best first. Prefer exercises the lifter already knows when they fit equally well. \
Use only ids from the candidate list. Each reason is one short sentence that refers to what \
the lifter said."""


def _candidate_lines(cands: tuple[Candidate, ...]) -> str:
    rows = ["id | name | pattern | main muscle | equipment | type | done recently"]
    for c in cands:
        kind = "timed" if c.is_timed else "compound" if c.is_compound else "isolation"
        done = f"{c.recent_sessions} sessions" if c.recent_sessions else "never"
        cols = (c.id, c.name, c.pattern, c.primary_muscle, c.equipment, kind, done)
        rows.append(" | ".join(cols))
    return "\n".join(rows)


def _feedback_block(feedback: list[str] | None) -> str:
    if not feedback:
        return ""
    lines = "\n".join(f"- {f}" for f in feedback)
    return f"\n\nYour previous answer was rejected for these reasons; fix them:\n{lines}"


class ClaudePlanner:
    def __init__(self, client: anthropic.Anthropic | None = None, model: str = MODEL) -> None:
        self._client = client or anthropic.Anthropic()
        self._model = model

    def workout(self, ctx: WorkoutContext, feedback: list[str] | None = None) -> WorkoutDraft:
        user = (
            f"Request: {ctx.request.strip() or 'A balanced session.'}\n"
            f"Time budget: {ctx.minutes} minutes\n"
            f"Goal: {ctx.goal}. Experience: {ctx.experience}.\n\n"
            f"Candidates:\n{_candidate_lines(ctx.candidates)}"
            f"{_feedback_block(feedback)}"
        )
        return self._parse(WORKOUT_SYSTEM, user, WorkoutDraft, effort="medium")

    def swap(self, ctx: SwapContext, feedback: list[str] | None = None) -> SwapDraft:
        c = ctx.current
        user = (
            f"Current exercise: {c.name} ({c.id}), {c.pattern}, {c.equipment}.\n"
            f"Reason for swapping: {ctx.reason.strip() or 'wants some variety'}\n\n"
            f"Candidates:\n{_candidate_lines(ctx.candidates)}"
            f"{_feedback_block(feedback)}"
        )
        return self._parse(SWAP_SYSTEM, user, SwapDraft, effort="low")

    def _parse(self, system: str, user: str, schema: type[T], effort: Effort) -> T:
        try:
            # Server-side fallbacks: if a safety classifier declines on this model, the API
            # re-runs the request on a fallback model in the same call.
            response = self._client.beta.messages.parse(
                model=self._model,
                max_tokens=16000,
                system=system,
                messages=[{"role": "user", "content": user}],
                output_format=schema,
                output_config=BetaOutputConfigParam(effort=effort),
                betas=[FALLBACK_BETA],
                fallbacks="default",
            )
        except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as e:
            raise AIUnavailable(
                "Claude isn't connected. Run `ant auth login` or set ANTHROPIC_API_KEY, "
                "then restart the API."
            ) from e
        except TypeError as e:
            # With no credential at all the SDK raises a plain TypeError when building headers.
            if "authentication" not in str(e):
                raise
            raise AIUnavailable(
                "No Claude credentials found. Run `ant auth login` or set ANTHROPIC_API_KEY, "
                "then restart the API."
            ) from e
        except anthropic.CredentialsError as e:
            raise AIUnavailable(
                "No Claude credentials found. Run `ant auth login` or set ANTHROPIC_API_KEY, "
                "then restart the API."
            ) from e
        except anthropic.RateLimitError as e:
            raise AIUnavailable("Claude is busy right now. Try again in a minute.") from e
        except (anthropic.APIConnectionError, anthropic.APITimeoutError) as e:
            raise AIUnavailable("Couldn't reach Claude. Check your connection.") from e
        except anthropic.APIStatusError as e:
            raise AIFailed(f"Claude API error {e.status_code} (request {e.request_id})") from e

        if response.stop_reason == "refusal":
            raise AIFailed("Claude declined this request. Try rephrasing it.")
        if response.stop_reason == "max_tokens":
            raise AIFailed("Claude's answer was cut off. Try a simpler request.")
        parsed = response.parsed_output
        if parsed is None:
            raise AIFailed("Claude didn't return a usable plan.")
        return parsed
