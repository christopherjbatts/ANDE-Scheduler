import json
from datetime import date

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import Response

from ..auth import require_admin, require_auth
from ..db import audit
from ..deps import get_conn
from ..services import exporter
from ..services.workbook_import import apply_import, parse_workbook

router = APIRouter(prefix="/api", tags=["export"])
MAX_UPLOAD = 25 * 1024 * 1024


def _stamp():
    return date.today().isoformat()


@router.get("/export/assignments.csv")
def export_csv(user=Depends(require_auth), conn=Depends(get_conn)):
    return Response(exporter.assignments_csv(conn), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="ande_assignments_{_stamp()}.csv"'})


@router.get("/export/schedule.xlsx")
def export_xlsx(user=Depends(require_auth), conn=Depends(get_conn)):
    return Response(exporter.schedule_xlsx(conn),
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="ande_callout_schedule_{_stamp()}.xlsx"'})


@router.get("/export/backup.json")
def export_backup(user=Depends(require_auth), conn=Depends(get_conn)):
    return Response(json.dumps(exporter.backup(conn), indent=2, default=str), media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="ande_backup_{_stamp()}.json"'})


@router.post("/admin/restore")
async def restore_backup(file: UploadFile = File(...), user=Depends(require_admin), conn=Depends(get_conn)):
    raw = await file.read(MAX_UPLOAD + 1)
    if len(raw) > MAX_UPLOAD:
        raise HTTPException(413, "File too large.")
    try:
        counts = exporter.restore(conn, json.loads(raw))
    except (ValueError, KeyError) as e:
        raise HTTPException(400, f"Restore failed: {e}")
    audit(conn, user["username"], "restore", "backup", None, json.dumps(counts))
    return {"ok": True, "restored": counts}


@router.post("/admin/import-workbook")
async def import_workbook(file: UploadFile = File(...), dry_run: bool = Query(True), replace: bool = Query(True),
                          user=Depends(require_admin), conn=Depends(get_conn)):
    if not (file.filename or "").lower().endswith((".xlsm", ".xlsx")):
        raise HTTPException(400, "Upload the .xlsm (or .xlsx) schedule workbook.")
    raw = await file.read(MAX_UPLOAD + 1)
    if len(raw) > MAX_UPLOAD:
        raise HTTPException(413, "File too large.")
    techs = {r["name"]: r["id"] for r in conn.execute("SELECT id, name FROM technicians WHERE active=1")}
    try:
        result = parse_workbook(raw, techs)
    except Exception as e:  # openpyxl raises many types for bad files
        raise HTTPException(400, f"Could not read workbook: {e}")
    summary = result.summary({v: k for k, v in techs.items()})
    if dry_run:
        return {"dry_run": True, **summary}
    applied = apply_import(conn, result, user["username"], replace=replace)
    return {"dry_run": False, **summary, **applied}
