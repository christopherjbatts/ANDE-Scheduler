from datetime import date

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
