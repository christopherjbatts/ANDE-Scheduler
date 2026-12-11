"""Password hashing, signed session cookies and role-based access dependencies."""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import time
from collections import defaultdict, deque

from fastapi import Depends, HTTPException, Request
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from .config import EDITOR_ROLES

COOKIE_NAME = "ande_session"
CSRF_HEADER = "x-requested-with"
CSRF_VALUE = "ande-scheduler"


# ---------------------------------------------------------------- passwords
def hash_password(password: str, iterations: int = 310_000) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, iterations)
    return "pbkdf2_sha256${}${}${}".format(
        iterations, base64.b64encode(salt).decode(), base64.b64encode(dk).decode())


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, iters, salt_b64, hash_b64 = stored.split("$")
        if algo != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac("sha256", password.encode(), base64.b64decode(salt_b64), int(iters))
        return hmac.compare_digest(dk, base64.b64decode(hash_b64))
    except (ValueError, TypeError):
        return False


def validate_new_password(pw: str) -> None:
    if len(pw or "") < 10:
        raise HTTPException(400, "Password must be at least 10 characters.")


# ---------------------------------------------------------------- sessions
def _serializer(request: Request) -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(request.app.state.settings.secret_key, salt="ande-session-v1")


def issue_session_cookie(request: Request, response, user: dict) -> None:
    s = request.app.state.settings
    token = _serializer(request).dumps({"uid": user["id"], "sv": user["session_version"]})
    response.set_cookie(COOKIE_NAME, token, max_age=s.session_max_age, httponly=True,
                        secure=s.cookie_secure, samesite="lax", path="/")


def clear_session_cookie(response) -> None:
    response.delete_cookie(COOKIE_NAME, path="/")


def user_from_request(request: Request) -> dict | None:
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        return None
    s = request.app.state.settings
    try:
        data = _serializer(request).loads(token, max_age=s.session_max_age)
    except (BadSignature, SignatureExpired):
        return None
    from .db import connect
    conn = connect(s.db_path)
    try:
        row = conn.execute(
            "SELECT id, username, display_name, role, active, session_version FROM users WHERE id=?",
            (data.get("uid"),)).fetchone()
    finally:
        conn.close()
    if not row or not row["active"] or row["session_version"] != data.get("sv"):
        return None
    return dict(row)


# ---------------------------------------------------------------- dependencies
def require_auth(request: Request) -> dict:
    user = user_from_request(request)
    if not user:
        raise HTTPException(401, "Login required.")
    return user


def require_editor(user: dict = Depends(require_auth)) -> dict:
    if user["role"] not in EDITOR_ROLES:
        raise HTTPException(403, "Read-only account: editing requires a lead or admin login.")
    return user


def require_admin(user: dict = Depends(require_auth)) -> dict:
    if user["role"] != "admin":
        raise HTTPException(403, "Admin access required.")
    return user


# ---------------------------------------------------------------- login throttle
class LoginThrottle:
    """In-memory limiter: max `limit` failed attempts per key per `window` seconds."""

    def __init__(self, limit: int = 8, window: int = 900):
        self.limit, self.window = limit, window
        self._fails: dict[str, deque] = defaultdict(deque)

    def _prune(self, key):
        q, cutoff = self._fails[key], time.time() - self.window
        while q and q[0] < cutoff:
            q.popleft()
        return q

    def blocked(self, key: str) -> bool:
        return len(self._prune(key)) >= self.limit

    def fail(self, key: str) -> None:
        self._prune(key).append(time.time())

    def reset(self, key: str) -> None:
        self._fails.pop(key, None)
