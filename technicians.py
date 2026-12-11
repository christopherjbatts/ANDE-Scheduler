import json
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ..auth import require_admin, require_auth, require_editor
from ..config import EXPIRING_SOON_DAYS
from ..db import audit, now_iso, row_to_dict
from ..deps import get_conn

router = APIRouter(prefix="/api/technicians", tags=["technicians"])


class TechIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    job_class: str = ""
    secondary_job_class: str = ""
    methods: list[str] = []
    offshore: bool = False
    ropes: bool = False
    equipment_comm_sent: bool = False
    equipment_list_confirmed: bool = False
    ande_notes: str = ""
    notes: str = ""
    sort_order: int | None = None
    active: bool = True


def cert_status(expiration: str | None, today: date | None = None) -> str:
    if not expiration:
        return "no-date"
    today = today or date.today()
    exp = date.fromisoformat(expiration)
    if exp < today:
        return "expired"
    if exp <= today + timedelta(days=EXPIRING_SOON_DAYS):
        return "expiring"
    return "valid"


def load_technicians(conn, include_inactive=False) -> list[dict]:
    q = "SELECT * FROM technicians" + ("" if include_inactive else " WHERE active=1") + " ORDER BY sort_order, name"
    techs = [row_to_dict(r) for r in conn.execute(q)]
    certs = {}
    for c in conn.execute("SELECT * FROM certifications ORDER BY cert_type"):
        d = dict(c)
        d["status"] = cert_status(d["expiration_date"])
        certs.setdefault(d["technician_id"], []).append(d)
    equip = {}
    for e in conn.execute("SELECT id, asset_id, name, category, technician_id FROM equipment WHERE technician_id IS NOT NULL"):
        equip.setdefault(e["technician_id"], []).append(dict(e))
    for t in techs:
        t["certifications"] = certs.get(t["id"], [])
        t["cert_types"] = sorted({c["cert_type"] for c in t["certifications"]})
        t["equipment"] = equip.get(t["id"], [])
        t["job_class_display"] = t["job_class"] + (f" / {t['secondary_job_class']}" if t["secondary_job_class"] else "")
        t["dual_class"] = bool(t["secondary_job_class"])
    return techs


@router.get("")
def list_techs(include_inactive: bool = False, user=Depends(require_auth), conn=Depends(get_conn)):
    return load_technicians(conn, include_inactive)


@router.get("/{tech_id}")
def get_tech(tech_id: int, user=Depends(require_auth), conn=Depends(get_conn)):
    for t in load_technicians(conn, include_inactive=True):
        if t["id"] == tech_id:
            return t
    raise HTTPException(404, "Technician not found.")


@router.post("", status_code=201)
def create_tech(body: TechIn, user=Depends(require_editor), conn=Depends(get_conn)):
    if conn.execute("SELECT 1 FROM technicians WHERE name=?", (body.name.strip(),)).fetchone():
        raise HTTPException(409, "A technician with that name already exists.")
    ts = now_iso()
    order = body.sort_order or (conn.execute("SELECT COALESCE(MAX(sort_order),0)+1 FROM technicians").fetchone()[0])
    cur = conn.execute(
        """INSERT INTO technicians (name, job_class, secondary_job_class, methods, offshore, ropes, equipment_comm_sent,
               equipment_list_confirmed, ande_notes, notes, sort_order, active, created_at, updated_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (body.name.strip(), body.job_class, body.secondary_job_class, json.dumps(body.methods), int(body.offshore),
         int(body.ropes), int(body.equipment_comm_sent), int(body.equipment_list_confirmed), body.ande_notes,
         body.notes, order, int(body.active), ts, ts))
    audit(conn, user["username"], "create", "technician", cur.lastrowid, body.name)
    return get_tech(cur.lastrowid, user, conn)


@router.put("/{tech_id}")
def update_tech(tech_id: int, body: TechIn, user=Depends(require_editor), conn=Depends(get_conn)):
    row = conn.execute("SELECT * FROM technicians WHERE id=?", (tech_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Technician not found.")
    dup = conn.execute("SELECT id FROM technicians WHERE name=? AND id<>?", (body.name.strip(), tech_id)).fetchone()
    if dup:
        raise HTTPException(409, "A technician with that name already exists.")
    conn.execute(
        """UPDATE technicians SET name=?, job_class=?, secondary_job_class=?, methods=?, offshore=?, ropes=?,
               equipment_comm_sent=?, equipment_list_confirmed=?, ande_notes=?, notes=?, sort_order=?, active=?,
               updated_at=? WHERE id=?""",
        (body.name.strip(), body.job_class, body.secondary_job_class, json.dumps(body.methods), int(body.offshore),
         int(body.ropes), int(body.equipment_comm_sent), int(body.equipment_list_confirmed), body.ande_notes,
         body.notes, body.sort_order if body.sort_order is not None else row["sort_order"], int(body.active),
         now_iso(), tech_id))
    audit(conn, user["username"], "update", "technician", tech_id, body.name)
    return get_tech(tech_id, user, conn)


@router.delete("/{tech_id}")
def delete_tech(tech_id: int, user=Depends(require_admin), conn=Depends(get_conn)):
    """Soft delete (deactivate) so history, certs and assignments are kept."""
    cur = conn.execute("UPDATE technicians SET active=0, updated_at=? WHERE id=?", (now_iso(), tech_id))
    if not cur.rowcount:
        raise HTTPException(404, "Technician not found.")
    conn.execute("UPDATE equipment SET technician_id=NULL, status='Available', checkout_date=NULL WHERE technician_id=?", (tech_id,))
    audit(conn, user["username"], "deactivate", "technician", tech_id)
    return {"ok": True}
