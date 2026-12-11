from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ..auth import require_auth, require_editor
from ..config import EQUIPMENT_STATUSES
from ..db import audit, now_iso
from ..deps import get_conn

router = APIRouter(prefix="/api/equipment", tags=["equipment"])


class EquipmentIn(BaseModel):
    asset_id: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=1, max_length=160)
    category: str = Field(default="Other", max_length=80)
    serial_number: str = Field(default="", max_length=120)
    status: str = "Available"
    technician_id: int | None = None
    checkout_date: date | None = None
    calibration_due: date | None = None
    notes: str = Field(default="", max_length=3000)


class AssignIn(BaseModel):
    technician_id: int
    checkout_date: date | None = None
    note: str = ""


class UnassignIn(BaseModel):
    status: str = "Available"
    note: str = ""


def _get(conn, eid):
    r = conn.execute("""SELECT e.*, t.name AS technician_name FROM equipment e
                        LEFT JOIN technicians t ON t.id=e.technician_id WHERE e.id=?""", (eid,)).fetchone()
    if not r:
        raise HTTPException(404, "Equipment not found.")
    d = dict(r)
    d["history"] = [dict(h) for h in conn.execute(
        "SELECT * FROM equipment_events WHERE equipment_id=? ORDER BY id DESC LIMIT 50", (eid,))]
    return d


def _tech_name(conn, tid):
    if tid is None:
        return ""
    r = conn.execute("SELECT name FROM technicians WHERE id=?", (tid,)).fetchone()
    if not r:
        raise HTTPException(400, "Unknown technician.")
    return r["name"]


def _event(conn, eid, action, tid, user, detail=""):
    conn.execute("""INSERT INTO equipment_events (equipment_id, action, technician_id, technician_name, detail, username, at)
                    VALUES (?,?,?,?,?,?,?)""", (eid, action, tid, _tech_name(conn, tid), detail, user["username"], now_iso()))


def _normalise(body: EquipmentIn):
    if body.status not in EQUIPMENT_STATUSES:
        raise HTTPException(400, f"Status must be one of {EQUIPMENT_STATUSES}.")
    if body.technician_id and body.status == "Available":
        body.status = "Assigned"
    if body.status == "Assigned" and not body.technician_id:
        raise HTTPException(400, "Pick a technician for assigned equipment.")
    if body.technician_id and not body.checkout_date:
        body.checkout_date = date.today()
    return body


@router.get("")
def list_equipment(status: str | None = None, category: str | None = None, technician_id: int | None = None,
                   q: str | None = None, user=Depends(require_auth), conn=Depends(get_conn)):
    sql = """SELECT e.*, t.name AS technician_name FROM equipment e LEFT JOIN technicians t ON t.id=e.technician_id WHERE 1=1"""
    args = []
    if status:
        sql += " AND e.status=?"; args.append(status)
    if category:
        sql += " AND e.category=?"; args.append(category)
    if technician_id:
        sql += " AND e.technician_id=?"; args.append(technician_id)
    if q:
        like = f"%{q}%"
        sql += " AND (e.asset_id LIKE ? OR e.name LIKE ? OR e.serial_number LIKE ? OR e.notes LIKE ? OR t.name LIKE ?)"
        args += [like] * 5
    sql += " ORDER BY e.category, e.asset_id"
    return [dict(r) for r in conn.execute(sql, args)]


@router.get("/{eid}")
def get_equipment(eid: int, user=Depends(require_auth), conn=Depends(get_conn)):
    return _get(conn, eid)


@router.post("", status_code=201)
def create_equipment(body: EquipmentIn, user=Depends(require_editor), conn=Depends(get_conn)):
    body = _normalise(body)
    if conn.execute("SELECT 1 FROM equipment WHERE asset_id=?", (body.asset_id.strip(),)).fetchone():
        raise HTTPException(409, "That asset ID already exists.")
    _tech_name(conn, body.technician_id)
    ts = now_iso()
    cur = conn.execute(
        """INSERT INTO equipment (asset_id, name, category, serial_number, status, technician_id, checkout_date,
               calibration_due, notes, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
        (body.asset_id.strip(), body.name.strip(), body.category, body.serial_number, body.status, body.technician_id,
         body.checkout_date.isoformat() if body.checkout_date else None,
         body.calibration_due.isoformat() if body.calibration_due else None, body.notes, ts, ts))
    _event(conn, cur.lastrowid, "created", body.technician_id, user, body.status)
    audit(conn, user["username"], "create", "equipment", cur.lastrowid, body.asset_id)
    return _get(conn, cur.lastrowid)


@router.put("/{eid}")
def update_equipment(eid: int, body: EquipmentIn, user=Depends(require_editor), conn=Depends(get_conn)):
    old = _get(conn, eid)
    body = _normalise(body)
    if conn.execute("SELECT 1 FROM equipment WHERE asset_id=? AND id<>?", (body.asset_id.strip(), eid)).fetchone():
        raise HTTPException(409, "That asset ID already exists.")
    if body.status in ("Calibration", "Repair") and body.technician_id:
        body.technician_id = None
    if not body.technician_id:
        body.checkout_date = None
    _tech_name(conn, body.technician_id)
    conn.execute(
        """UPDATE equipment SET asset_id=?, name=?, category=?, serial_number=?, status=?, technician_id=?, checkout_date=?,
               calibration_due=?, notes=?, updated_at=? WHERE id=?""",
        (body.asset_id.strip(), body.name.strip(), body.category, body.serial_number, body.status, body.technician_id,
         body.checkout_date.isoformat() if body.checkout_date else None,
         body.calibration_due.isoformat() if body.calibration_due else None, body.notes, now_iso(), eid))
    if old["technician_id"] != body.technician_id:
        _event(conn, eid, "assigned" if body.technician_id else "unassigned", body.technician_id or old["technician_id"], user)
    if old["status"] != body.status:
        _event(conn, eid, "status", body.technician_id, user, f"{old['status']} -> {body.status}")
    audit(conn, user["username"], "update", "equipment", eid, body.asset_id)
    return _get(conn, eid)


@router.post("/{eid}/assign")
def assign_equipment(eid: int, body: AssignIn, user=Depends(require_editor), conn=Depends(get_conn)):
    old = _get(conn, eid)
    if old["status"] in ("Calibration", "Repair"):
        raise HTTPException(409, f"Equipment is in {old['status']} - set it Available first.")
    name = _tech_name(conn, body.technician_id)
    checkout = (body.checkout_date or date.today()).isoformat()
    conn.execute("UPDATE equipment SET technician_id=?, status='Assigned', checkout_date=?, updated_at=? WHERE id=?",
                 (body.technician_id, checkout, now_iso(), eid))
    _event(conn, eid, "assigned", body.technician_id, user, body.note)
    audit(conn, user["username"], "assign", "equipment", eid, f"{old['asset_id']} -> {name}")
    return _get(conn, eid)


@router.post("/{eid}/unassign")
def unassign_equipment(eid: int, body: UnassignIn | None = None, user=Depends(require_editor), conn=Depends(get_conn)):
    body = body or UnassignIn()
    if body.status not in EQUIPMENT_STATUSES or body.status == "Assigned":
        raise HTTPException(400, "Status after return must be Available, Calibration or Repair.")
    old = _get(conn, eid)
    conn.execute("UPDATE equipment SET technician_id=NULL, status=?, checkout_date=NULL, updated_at=? WHERE id=?",
                 (body.status, now_iso(), eid))
    _event(conn, eid, "unassigned", old["technician_id"], user, body.note or f"returned -> {body.status}")
    audit(conn, user["username"], "unassign", "equipment", eid, old["asset_id"])
    return _get(conn, eid)


@router.delete("/{eid}")
def delete_equipment(eid: int, user=Depends(require_editor), conn=Depends(get_conn)):
    old = _get(conn, eid)
    conn.execute("DELETE FROM equipment WHERE id=?", (eid,))
    audit(conn, user["username"], "delete", "equipment", eid, old["asset_id"])
    return {"ok": True}
