from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, model_validator

from ..auth import require_auth, require_editor
from ..db import audit, now_iso
from ..deps import get_conn
from ..services.conflicts import all_conflicts, conflicts_for

router = APIRouter(prefix="/api", tags=["assignments"])


class AssignmentIn(BaseModel):
    technician_id: int
    client: str = Field(min_length=1, max_length=120)
    location: str = Field(default="", max_length=200)
    start_date: date
    end_date: date
    shift: str = Field(default="", max_length=40)
    crew_size: int | None = Field(default=None, ge=1, le=500)
    method: str = Field(default="", max_length=120)
    notes: str = Field(default="", max_length=5000)

    @model_validator(mode="after")
    def _dates(self):
        if self.end_date < self.start_date:
            raise ValueError("End date must be on or after the start date.")
        return self


class ConflictCheckIn(BaseModel):
    technician_id: int
    start_date: date
    end_date: date
    exclude_id: int | None = None


def _get(conn, aid):
    r = conn.execute("""SELECT a.*, t.name AS technician_name FROM assignments a
                        JOIN technicians t ON t.id=a.technician_id WHERE a.id=?""", (aid,)).fetchone()
    if not r:
        raise HTTPException(404, "Assignment not found.")
    return dict(r)


def _check_tech(conn, tid):
    if not conn.execute("SELECT 1 FROM technicians WHERE id=?", (tid,)).fetchone():
        raise HTTPException(400, "Unknown technician.")


def _save_conflicts(request, conn, body: AssignmentIn, exclude_id=None):
    found = conflicts_for(conn, body.technician_id, body.start_date.isoformat(), body.end_date.isoformat(), exclude_id)
    if found and request.app.state.settings.block_conflicts:
        raise HTTPException(409, {"message": "Technician is already booked for these dates.", "conflicts": found})
    return found


@router.get("/assignments")
def list_assignments(start: date | None = None, end: date | None = None, technician_id: int | None = None,
                     client: str | None = None, user=Depends(require_auth), conn=Depends(get_conn)):
    q = """SELECT a.*, t.name AS technician_name FROM assignments a JOIN technicians t ON t.id=a.technician_id WHERE 1=1"""
    args = []
    if start:
        q += " AND a.end_date >= ?"; args.append(start.isoformat())
    if end:
        q += " AND a.start_date <= ?"; args.append(end.isoformat())
    if technician_id:
        q += " AND a.technician_id = ?"; args.append(technician_id)
    if client:
        q += " AND a.client = ?"; args.append(client)
    q += " ORDER BY a.start_date, t.sort_order"
    return [dict(r) for r in conn.execute(q, args)]


@router.get("/assignments/{aid}")
def get_assignment(aid: int, user=Depends(require_auth), conn=Depends(get_conn)):
    return _get(conn, aid)


@router.post("/assignments", status_code=201)
def create_assignment(body: AssignmentIn, request: Request, user=Depends(require_editor), conn=Depends(get_conn)):
    _check_tech(conn, body.technician_id)
    found = _save_conflicts(request, conn, body)
    ts = now_iso()
    cur = conn.execute(
        """INSERT INTO assignments (technician_id, client, location, start_date, end_date, shift, crew_size, method,
               notes, source, created_by, updated_by, created_at, updated_at)
           VALUES (?,?,?,?,?,?,?,?,?,'manual',?,?,?,?)""",
        (body.technician_id, body.client.strip(), body.location.strip(), body.start_date.isoformat(),
         body.end_date.isoformat(), body.shift, body.crew_size, body.method, body.notes,
         user["username"], user["username"], ts, ts))
    audit(conn, user["username"], "create", "assignment", cur.lastrowid, f"{body.client} {body.start_date}..{body.end_date}")
    return {"assignment": _get(conn, cur.lastrowid), "conflicts": found}


@router.put("/assignments/{aid}")
def update_assignment(aid: int, body: AssignmentIn, request: Request, user=Depends(require_editor), conn=Depends(get_conn)):
    _get(conn, aid)
    _check_tech(conn, body.technician_id)
    found = _save_conflicts(request, conn, body, exclude_id=aid)
    conn.execute(
        """UPDATE assignments SET technician_id=?, client=?, location=?, start_date=?, end_date=?, shift=?, crew_size=?,
               method=?, notes=?, updated_by=?, updated_at=? WHERE id=?""",
        (body.technician_id, body.client.strip(), body.location.strip(), body.start_date.isoformat(),
         body.end_date.isoformat(), body.shift, body.crew_size, body.method, body.notes,
         user["username"], now_iso(), aid))
    audit(conn, user["username"], "update", "assignment", aid, f"{body.client} {body.start_date}..{body.end_date}")
    return {"assignment": _get(conn, aid), "conflicts": found}


@router.delete("/assignments/{aid}")
def delete_assignment(aid: int, user=Depends(require_editor), conn=Depends(get_conn)):
    a = _get(conn, aid)
    conn.execute("DELETE FROM assignments WHERE id=?", (aid,))
    audit(conn, user["username"], "delete", "assignment", aid, f"{a['technician_name']}: {a['client']} {a['start_date']}..{a['end_date']}")
    return {"ok": True}


@router.get("/conflicts")
def get_conflicts(user=Depends(require_auth), conn=Depends(get_conn)):
    return all_conflicts(conn)


@router.post("/conflicts/check")
def check_conflicts(body: ConflictCheckIn, user=Depends(require_auth), conn=Depends(get_conn)):
    if body.end_date < body.start_date:
        return []
    return conflicts_for(conn, body.technician_id, body.start_date.isoformat(), body.end_date.isoformat(), body.exclude_id)


# ------------------------------------------------------------------ daily edits
# A weekly (multi-day) assignment can be changed for ONE day without touching the
# other days: the assignment is split around that day and the day becomes its own
# assignment (or is cleared). Everything happens in one transaction.

class DayEditIn(BaseModel):
    day: date
    action: str = Field(default="replace", pattern="^(replace|clear)$")
    assignment: AssignmentIn | None = None

    @model_validator(mode="after")
    def _needs_body(self):
        if self.action == "replace" and self.assignment is None:
            raise ValueError("assignment is required when action is 'replace'.")
        return self


def _shift(iso: str, days: int) -> str:
    return (date.fromisoformat(iso) + timedelta(days=days)).isoformat()


def _copy_row(conn, src: dict, start: str, end: str, username: str) -> int:
    ts = now_iso()
    cur = conn.execute(
        """INSERT INTO assignments (technician_id, client, location, start_date, end_date, shift, crew_size, method,
               notes, source, created_by, updated_by, created_at, updated_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (src["technician_id"], src["client"], src["location"], start, end, src["shift"], src["crew_size"],
         src["method"], src["notes"], src["source"], src["created_by"], username, src["created_at"], ts))
    return cur.lastrowid


def _carve_day(conn, a: dict, day: str, username: str) -> list[int]:
    """Remove `day` from assignment `a`, keeping the days on either side. Returns ids of kept pieces."""
    s, e = a["start_date"], a["end_date"]
    if s == e:  # single-day assignment: nothing left
        conn.execute("DELETE FROM assignments WHERE id=?", (a["id"],))
        return []
    if day == s:
        conn.execute("UPDATE assignments SET start_date=?, updated_by=?, updated_at=? WHERE id=?",
                     (_shift(day, 1), username, now_iso(), a["id"]))
        return [a["id"]]
    if day == e:
        conn.execute("UPDATE assignments SET end_date=?, updated_by=?, updated_at=? WHERE id=?",
                     (_shift(day, -1), username, now_iso(), a["id"]))
        return [a["id"]]
    conn.execute("UPDATE assignments SET end_date=?, updated_by=?, updated_at=? WHERE id=?",
                 (_shift(day, -1), username, now_iso(), a["id"]))
    tail = _copy_row(conn, a, _shift(day, 1), e, username)
    return [a["id"], tail]


@router.post("/assignments/{aid}/day")
def edit_assignment_day(aid: int, body: DayEditIn, request: Request, user=Depends(require_editor),
                        conn=Depends(get_conn)):
    """Change or clear a single day of an assignment, leaving its other days unchanged."""
    a = _get(conn, aid)
    day = body.day.isoformat()
    if not (a["start_date"] <= day <= a["end_date"]):
        raise HTTPException(400, "That day is outside the assignment's dates.")
    username = user["username"]
    found: list[dict] = []
    new_id = None

    if body.action == "replace":
        rep = body.assignment
        _check_tech(conn, rep.technician_id)
        single = a["start_date"] == a["end_date"]
        # The original occupies this day but is being replaced/carved, so ignore it.
        exclude = aid
        found = conflicts_for(conn, rep.technician_id, day, day, exclude)
        if found and request.app.state.settings.block_conflicts:
            raise HTTPException(409, {"message": "Technician is already booked for these dates.", "conflicts": found})
        ts = now_iso()
        vals = (rep.technician_id, rep.client.strip(), rep.location.strip(), rep.shift, rep.crew_size,
                rep.method, rep.notes)
        if single:
            conn.execute(
                """UPDATE assignments SET technician_id=?, client=?, location=?, shift=?, crew_size=?, method=?, notes=?,
                       updated_by=?, updated_at=? WHERE id=?""", (*vals, username, ts, aid))
            new_id = aid
        else:
            _carve_day(conn, a, day, username)
            cur = conn.execute(
                """INSERT INTO assignments (technician_id, client, location, start_date, end_date, shift, crew_size,
                       method, notes, source, created_by, updated_by, created_at, updated_at)
                   VALUES (?,?,?,?,?,?,?,?,?,'manual',?,?,?,?)""",
                (vals[0], vals[1], vals[2], day, day, vals[3], vals[4], vals[5], vals[6], username, username, ts, ts))
            new_id = cur.lastrowid
        audit(conn, username, "update-day", "assignment", aid,
              f"{day}: {a['client']} -> {rep.client} ({a['start_date']}..{a['end_date']})")
    else:
        _carve_day(conn, a, day, username)
        audit(conn, username, "clear-day", "assignment", aid,
              f"{day}: {a['technician_name']} {a['client']} ({a['start_date']}..{a['end_date']})")

    return {"ok": True, "assignment": _get(conn, new_id) if new_id else None, "conflicts": found}
