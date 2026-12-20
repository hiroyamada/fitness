"""Single-user login.

Set OVERLOAD_PASSWORD to require it. Signing in returns a signed token, set as an httpOnly
cookie for the web app and also returned in the body for native clients, which send it as a
bearer token. With no password set the API stays open (local development, tests), except on
Vercel, where it fails closed so a deploy without a password is never public.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import os
import time
from collections.abc import Awaitable, Callable

from fastapi import APIRouter, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel

COOKIE = "overload_session"
MAX_AGE = 365 * 24 * 3600
OPEN_PATHS = {"/health", "/auth/status", "/auth/login", "/auth/logout"}


def _password() -> str | None:
    return os.environ.get("OVERLOAD_PASSWORD") or None


def required() -> bool:
    return _password() is not None or os.environ.get("VERCEL") == "1"


def _key() -> bytes:
    # A separate OVERLOAD_SECRET lets you sign everyone out without changing the password.
    seed = os.environ.get("OVERLOAD_SECRET") or _password() or ""
    return hashlib.sha256(f"overload-session:{seed}".encode()).digest()


def _sign(issued: int) -> str:
    sig = hmac.new(_key(), str(issued).encode(), hashlib.sha256).hexdigest()
    return f"{issued}.{sig}"


def make_token() -> str:
    return _sign(int(time.time()))


def valid(token: str | None) -> bool:
    if not token or _password() is None:
        return False
    issued, _, _ = token.partition(".")
    if not issued.isdigit() or time.time() - int(issued) > MAX_AGE:
        return False
    return hmac.compare_digest(token, _sign(int(issued)))


def _token(request: Request) -> str | None:
    header = request.headers.get("authorization", "")
    if header.lower().startswith("bearer "):
        return header[7:].strip()
    return request.cookies.get(COOKIE)


def _path(request: Request) -> str:
    """The path inside this app, whether it's mounted under /api or not."""
    path: str = request.scope["path"]
    root: str = request.scope.get("root_path", "")
    return path[len(root) :] if root and path.startswith(root) else path


async def middleware(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    if (
        not required()
        or request.method == "OPTIONS"
        or _path(request) in OPEN_PATHS
        or valid(_token(request))
    ):
        return await call_next(request)
    return JSONResponse({"detail": "Sign in required"}, status_code=status.HTTP_401_UNAUTHORIZED)


router = APIRouter(prefix="/auth", tags=["auth"])


class AuthStatus(BaseModel):
    required: bool
    signed_in: bool
    configured: bool


class LoginIn(BaseModel):
    password: str


class LoginOut(BaseModel):
    token: str


@router.get("/status", response_model=AuthStatus)
def auth_status(request: Request) -> AuthStatus:
    return AuthStatus(
        required=required(),
        signed_in=not required() or valid(_token(request)),
        configured=_password() is not None,
    )


@router.post("/login", response_model=LoginOut)
async def login(body: LoginIn, request: Request, response: Response) -> LoginOut:
    expected = _password()
    if expected is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "No password is set")
    if not hmac.compare_digest(body.password.encode(), expected.encode()):
        await asyncio.sleep(1)  # slow down guessing
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong password")
    token = make_token()
    response.set_cookie(
        COOKIE,
        token,
        max_age=MAX_AGE,
        httponly=True,
        secure=request.url.scheme == "https" or os.environ.get("VERCEL") == "1",
        samesite="lax",
        path="/",
    )
    return LoginOut(token=token)


@router.post("/logout", status_code=204, response_class=Response)
def logout() -> Response:
    response = Response(status_code=204)
    response.delete_cookie(COOKIE, path="/")
    return response
