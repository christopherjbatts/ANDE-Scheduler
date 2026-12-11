from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ..auth import require_auth, require_editor
from ..db import audit, now_iso
from ..deps import get_conn
from .technicians import cert_status

router = APIRouter(prefix="/api/certifications", tags=["certifications"])


class CertIn(BaseModel):
    technician_id: int
    cert_type: str = Field(min_length=1, max_length=80)
    level: str = Field(default="", max_length=40)
    cert_number: str = Field(default="", max_length=80)
    issuer: str = Field(default="", max_length=120)
    issue_date: date | None = None
    expiration_date: date | None = None
    training_status: str = Field(default="", max_length=60)
    notes: str = Field(default="", max_length=2000)


class TechFlagsIn(BaseModel):
    equipment_comm_sent: bool | None = None
    equipment_list_confirmed: bool | None = None
    ande_notes: str | None = None


def _get(conn, cid):
    r = conn.execute("""SELECT c.*, t.name AS technician_name FROM certifications c
                        JOIN technicians t ON t.id=c.technician_id WHERE c.id=?""", (cid,)).fetchone()
    if not r:
        raise HTTPException(404, "Certification not found.")
    d = dict(r)
    d["status"] = cert_status(d["expiration_date"])
    return d


def _vals(b: CertIn):
    return (b.technician_id, b.cert_type.strip(), b.level, b.cert_number, b.issuer,
            b.issue_date.isoformat() if b.issue_date else None,
            b.expiration_date.isoformat() if b.expiration_date else None, b.training_status, b.notes)


@router.get("")
def list_certs(technician_id: int | None = None, status: str | None = None, user=Depends(require_auth), conn=Depends(get_conn)):
    q = """SELECT c.*, t.name AS technician_name FROM certifications c JOIN technicians t ON t.id=c.technician_id
           WHERE t.active=1"""
    args = []
    if technician_id:
        q += " AND c.technician_id=?"; args.append(technician_id)
    q += " ORDER BY t.sort_order, c.cert_type"
    out = []
    for r in conn.execute(q, args):
        d = dict(r); d["status"] = cert_status(d["expiration_date"])
        if not status or d["status"] == status:
            out.append(d)
    return out


@router.post("", status_code=201)
def create_cert(body: CertIn, user=Depends(require_editor), conn=Depends(get_conn)):
    if not conn.execute("SELECT 1 FROM technicians WHERE id=?", (body.technician_id,)).fetchone():
        raise HTTPException(400, "Unknown technician.")
    ts = now_iso()
    cur = conn.execute(
        """INSERT INTO certifications (technician_id, cert_type, level, cert_number, issuer, issue_date, expiration_date,
               training_status, notes, source, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,'manual',?,?)""",
        (*_vals(body), ts, ts))
    audit(conn, user["username"], "create", "certification", cur.lastrowid, body.cert_type)
    return _get(conn, cur.lastrowid)


@router.put("/{cid}")
def update_cert(cid: int, body: CertIn, user=Depends(require_editor), conn=Depends(get_conn)):
    _get(conn, cid)
    conn.execute(
        """UPDATE certifications SET technician_id=?, cert_type=?, level=?, cert_number=?, issuer=?, issue_date=?,
               expiration_date=?, training_status=?, notes=?, updated_at=? WHERE id=?""",
        (*_vals(body), now_iso(), cid))
    audit(conn, user["username"], "update", "certification", cid, body.cert_type)
    return _get(conn, cid)


@router.delete("/{cid}")
def delete_cert(cid: int, user=Depends(require_editor), conn=Depends(get_conn)):
    c = _get(conn, cid)
    conn.execute("DELETE FROM certifications WHERE id=?", (cid,))
    audit(conn, user["username"], "delete", "certification", cid, f"{c['technician_name']}: {c['cert_type']}")
    return {"ok": True}


@router.patch("/technician/{tech_id}/flags")
def update_flags(tech_id: int, body: TechFlagsIn, user=Depends(require_editor), conn=Depends(get_conn)):
    """Update the ANDE-notes flags (equipment communication sent / list confirmed) for one tech."""
    if not conn.execute("SELECT 1 FROM technicians WHERE id=?", (tech_id,)).fetchone():
        raise HTTPException(404, "Technician not found.")
    sets, vals = [], []
    for k, v in body.model_dump(exclude_none=True).items():
        sets.append(f"{k}=?"); vals.append(int(v) if isinstance(v, bool) else v)
    if sets:
        conn.execute(f"UPDATE technicians SET {', '.join(sets)}, updated_at=? WHERE id=?", (*vals, now_iso(), tech_id))
        audit(conn, user["username"], "update-flags", "technician", tech_id, str(body.model_dump(exclude_none=True)))
    r = conn.execute("SELECT equipment_comm_sent, equipment_list_confirmed, ande_notes FROM technicians WHERE id=?", (tech_id,)).fetchone()
    return {"equipment_comm_sent": bool(r[0]), "equipment_list_confirmed": bool(r[1]), "ande_notes": r[2]}
