from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel

from ..auth import (LoginThrottle, clear_session_cookie, hash_password, issue_session_cookie, require_auth,
                    validate_new_password, verify_password)
from ..db import audit, now_iso
from ..deps import get_conn

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginIn(BaseModel):
    username: str
    password: str


class ChangePasswordIn(BaseModel):
    current_password: str
    new_password: str


@router.post("/login")
def login(body: LoginIn, request: Request, response: Response, conn=Depends(get_conn)):
    ip = request.client.host if request.client else "?"
    key = f"{ip}|{body.username.lower()}"
    throttle: LoginThrottle = request.app.state.login_throttle
    if throttle.blocked(key):
        raise HTTPException(429, "Too many failed attempts. Try again in 15 minutes.")
    row = conn.execute("SELECT * FROM users WHERE username = ?", (body.username.strip(),)).fetchone()
    if not row or not row["active"] or not verify_password(body.password, row["password_hash"]):
        throttle.fail(key)
        raise HTTPException(401, "Invalid username or password.")
    throttle.reset(key)
    user = dict(row)
    issue_session_cookie(request, response, user)
    audit(conn, user["username"], "login", "user", user["id"])
    return {"id": user["id"], "username": user["username"], "display_name": user["display_name"], "role": user["role"]}


@router.post("/logout")
def logout(response: Response):
    clear_session_cookie(response)
    return {"ok": True}


@router.get("/me")
def me(user=Depends(require_auth)):
    return {k: user[k] for k in ("id", "username", "display_name", "role")}


@router.post("/change-password")
def change_password(body: ChangePasswordIn, request: Request, response: Response,
                    user=Depends(require_auth), conn=Depends(get_conn)):
    row = conn.execute("SELECT * FROM users WHERE id=?", (user["id"],)).fetchone()
    if not verify_password(body.current_password, row["password_hash"]):
        raise HTTPException(400, "Current password is incorrect.")
    validate_new_password(body.new_password)
    s = request.app.state.settings
    conn.execute("UPDATE users SET password_hash=?, session_version=session_version+1, updated_at=? WHERE id=?",
                 (hash_password(body.new_password, s.pbkdf2_iterations), now_iso(), user["id"]))
    audit(conn, user["username"], "change-password", "user", user["id"])
    fresh = dict(conn.execute("SELECT * FROM users WHERE id=?", (user["id"],)).fetchone())
    issue_session_cookie(request, response, fresh)
    return {"ok": True}
