from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from ..auth import hash_password, require_admin, validate_new_password
from ..config import ROLES
from ..db import audit, now_iso
from ..deps import get_conn

router = APIRouter(prefix="/api/users", tags=["users"])
FIELDS = "id, username, display_name, role, active, created_at, updated_at"


class UserIn(BaseModel):
    username: str = Field(min_length=3, max_length=60, pattern=r"^[A-Za-z0-9_.@-]+$")
    display_name: str = Field(default="", max_length=120)
    role: str
    password: str


class UserUpdate(BaseModel):
    display_name: str | None = None
    role: str | None = None
    active: bool | None = None
    password: str | None = None


def _out(r):
    d = dict(r); d["active"] = bool(d["active"]); return d


def _admins_left(conn, excluding: int) -> int:
    return conn.execute("SELECT COUNT(*) FROM users WHERE role='admin' AND active=1 AND id<>?", (excluding,)).fetchone()[0]


@router.get("")
def list_users(user=Depends(require_admin), conn=Depends(get_conn)):
    return [_out(r) for r in conn.execute(f"SELECT {FIELDS} FROM users ORDER BY username")]


@router.post("", status_code=201)
def create_user(body: UserIn, request: Request, user=Depends(require_admin), conn=Depends(get_conn)):
    if body.role not in ROLES:
        raise HTTPException(400, f"Role must be one of {ROLES}.")
    validate_new_password(body.password)
    if conn.execute("SELECT 1 FROM users WHERE username=?", (body.username,)).fetchone():
        raise HTTPException(409, "Username already exists.")
    ts = now_iso()
    cur = conn.execute(
        "INSERT INTO users (username, display_name, password_hash, role, created_at, updated_at) VALUES (?,?,?,?,?,?)",
        (body.username, body.display_name or body.username,
         hash_password(body.password, request.app.state.settings.pbkdf2_iterations), body.role, ts, ts))
    audit(conn, user["username"], "create", "user", cur.lastrowid, f"{body.username} ({body.role})")
    return _out(conn.execute(f"SELECT {FIELDS} FROM users WHERE id=?", (cur.lastrowid,)).fetchone())


@router.put("/{uid}")
def update_user(uid: int, body: UserUpdate, request: Request, user=Depends(require_admin), conn=Depends(get_conn)):
    row = conn.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    if not row:
        raise HTTPException(404, "User not found.")
    sets, vals = [], []
    if body.display_name is not None:
        sets.append("display_name=?"); vals.append(body.display_name)
    demoting = (body.role is not None and body.role != "admin") or body.active is False
    if row["role"] == "admin" and demoting and _admins_left(conn, uid) == 0:
        raise HTTPException(400, "At least one active admin account must remain.")
    if body.role is not None:
        if body.role not in ROLES:
            raise HTTPException(400, f"Role must be one of {ROLES}.")
        sets.append("role=?"); vals.append(body.role)
    if body.active is not None:
        sets.append("active=?"); vals.append(int(body.active))
    if body.password:
        validate_new_password(body.password)
        sets.append("password_hash=?"); vals.append(hash_password(body.password, request.app.state.settings.pbkdf2_iterations))
    if body.password or body.active is False or body.role is not None:
        sets.append("session_version=session_version+1")   # force re-login
    if sets:
        conn.execute(f"UPDATE users SET {', '.join(sets)}, updated_at=? WHERE id=?", (*vals, now_iso(), uid))
        audit(conn, user["username"], "update", "user", uid,
              ", ".join(k for k, v in body.model_dump().items() if v is not None and k != "password")
              + (", password reset" if body.password else ""))
    return _out(conn.execute(f"SELECT {FIELDS} FROM users WHERE id=?", (uid,)).fetchone())


@router.get("/audit/log")
def audit_log(limit: int = 200, user=Depends(require_admin), conn=Depends(get_conn)):
    return [dict(r) for r in conn.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (min(limit, 1000),))]
