"""CSV / XLSX / JSON exports."""
from __future__ import annotations

import csv
import io
from datetime import date

from ..config import CLIENTS, DEFAULT_CLIENT_COLOR
from .names import display_name, name_sort_key
from .weeks import build_weeks

ASSIGNMENT_COLS = ["id", "technician", "job_class", "client", "location", "start_date", "end_date",
                   "shift", "crew_size", "method", "notes", "source", "updated_by", "updated_at"]

BACKUP_TABLES = ["technicians", "assignments", "certifications", "equipment", "equipment_events"]


def fetch_assignments(conn) -> list[dict]:
    rows = conn.execute(
        """SELECT a.*, t.name AS technician, t.job_class AS job_class FROM assignments a
           JOIN technicians t ON t.id = a.technician_id""").fetchall()
    out = [dict(r) for r in rows]
    out.sort(key=lambda a: (name_sort_key(a["technician"]), a["start_date"]))
    for a in out:
        a["technician"] = display_name(a["technician"])
    return out


def assignments_csv(conn) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=ASSIGNMENT_COLS, extrasaction="ignore")
    w.writeheader()
    for a in fetch_assignments(conn):
        w.writerow(a)
    return buf.getvalue()


def _color(client: str) -> dict:
    for c in CLIENTS:
        if c["name"].lower() == (client or "").lower():
            return c
    return DEFAULT_CLIENT_COLOR


def schedule_xlsx(conn) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    navy = "012B5D"
    thin = Side(style="thin", color="B8C2CC")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    hdr_font = Font(bold=True, color="FFFFFF")
    hdr_fill = PatternFill("solid", fgColor=navy)
    eow_fill = PatternFill("solid", fgColor="1B1B1B")
    wrap = Alignment(wrap_text=True, vertical="top")

    techs = [dict(r) for r in conn.execute("SELECT * FROM technicians WHERE active=1")]
    techs.sort(key=lambda t: (name_sort_key(t["name"]), t["id"]))
    assigns = fetch_assignments(conn)
    weeks = build_weeks()
    wb = Workbook()

    # --- Sheet 1: call-out grid (daily columns + END OF WEEK marker after each Sunday)
    ws = wb.active
    ws.title = "Call-Out Schedule"
    ws["A1"] = "ACUREN - ANDE Equipment Services - Houston Area Operations - Call-Out Schedule"
    ws["A1"].font = Font(bold=True, size=14, color=navy)
    ws["A2"] = f"Generated {date.today().isoformat()}  |  {weeks[0]['start']} to {weeks[-1]['end']}"
    ws.cell(row=4, column=1, value="Technician")
    ws.cell(row=4, column=2, value="Job Class")
    col = 3
    day_cols = {}
    for wk in weeks:
        ws.cell(row=3, column=col, value=f"Week {wk['number']}: {wk['label']}")
        for d in wk["days"]:
            dd = date.fromisoformat(d)
            ws.cell(row=4, column=col, value=f"{dd:%a} {dd.month}/{dd.day}")
            day_cols[d] = col
            ws.column_dimensions[get_column_letter(col)].width = 14
            col += 1
        c = ws.cell(row=4, column=col, value="END OF WEEK")
        c.fill = eow_fill
        ws.column_dimensions[get_column_letter(col)].width = 6
        for r in range(3, 5 + len(techs)):
            ws.cell(row=r, column=col).fill = eow_fill
        col += 1
    for c in ws[4]:
        if c.value:
            c.font = hdr_font
            if c.value != "END OF WEEK":
                c.fill = hdr_fill
            c.alignment = Alignment(horizontal="center", wrap_text=True)
    for c in ws[3]:
        if c.value:
            c.font = Font(bold=True, color=navy)
    ws.column_dimensions["A"].width = 22
    ws.column_dimensions["B"].width = 10
    row_of = {}
    for i, t in enumerate(techs):
        r = 5 + i
        row_of[t["id"]] = r
        ws.cell(row=r, column=1, value=display_name(t["name"])).font = Font(bold=True)
        jc = " / ".join(x for x in (t["job_class"], t["secondary_job_class"]) if x)
        ws.cell(row=r, column=2, value=jc)
    for a in assigns:
        r = row_of.get(a["technician_id"])
        if not r:
            continue
        pal = _color(a["client"])
        text = " | ".join(x for x in [a["client"], a["location"], a["shift"], a["method"]] if x)
        for d, cidx in day_cols.items():
            if a["start_date"] <= d <= a["end_date"]:
                cell = ws.cell(row=r, column=cidx)
                cell.value = f"{cell.value}\n{text}" if cell.value else text
                cell.fill = PatternFill("solid", fgColor=pal["color"].lstrip("#"))
                cell.font = Font(color=pal["text"].lstrip("#"), size=9)
                cell.alignment = wrap
    for row in ws.iter_rows(min_row=4, max_row=4 + len(techs), min_col=1, max_col=col - 1):
        for c in row:
            c.border = border
    ws.freeze_panes = "C5"

    # --- Sheet 2: flat assignment list
    ws2 = wb.create_sheet("Assignments")
    ws2.append(ASSIGNMENT_COLS)
    for a in assigns:
        ws2.append([a.get(k) for k in ASSIGNMENT_COLS])

    # --- Sheet 3: roster + certs, Sheet 4: equipment
    ws3 = wb.create_sheet("Certifications")
    ws3.append(["technician", "job_class", "cert_type", "level", "cert_number", "issuer", "issue_date",
                "expiration_date", "training_status", "notes"])
    cert_rows = [dict(r) for r in conn.execute("""SELECT t.name, t.job_class, t.secondary_job_class, c.* FROM certifications c
                             JOIN technicians t ON t.id=c.technician_id""")]
    cert_rows.sort(key=lambda r: (name_sort_key(r["name"]), r["cert_type"] or ""))
    for r in cert_rows:
        jc = "/".join(x for x in (r["job_class"], r["secondary_job_class"]) if x)
        ws3.append([display_name(r["name"]), jc, r["cert_type"], r["level"], r["cert_number"], r["issuer"], r["issue_date"],
                    r["expiration_date"], r["training_status"], r["notes"]])
    ws4 = wb.create_sheet("Equipment")
    ws4.append(["asset_id", "name", "category", "serial_number", "status", "assigned_to", "checkout_date",
                "calibration_due", "notes"])
    for r in conn.execute("""SELECT e.*, t.name AS tech FROM equipment e LEFT JOIN technicians t
                             ON t.id=e.technician_id ORDER BY e.category, e.asset_id"""):
        ws4.append([r["asset_id"], r["name"], r["category"], r["serial_number"], r["status"], display_name(r["tech"]) if r["tech"] else r["tech"],
                    r["checkout_date"], r["calibration_due"], r["notes"]])
    for sheet in (ws2, ws3, ws4):
        for c in sheet[1]:
            c.font, c.fill = hdr_font, hdr_fill
        sheet.freeze_panes = "A2"

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def backup(conn) -> dict:
    from .. import __version__
    data = {"app": "ande-scheduler", "version": __version__, "exported_at": date.today().isoformat(), "tables": {}}
    for t in BACKUP_TABLES:
        data["tables"][t] = [dict(r) for r in conn.execute(f"SELECT * FROM {t} ORDER BY id")]
    data["tables"]["users"] = [dict(r) for r in conn.execute(
        "SELECT id, username, display_name, role, active, created_at FROM users ORDER BY id")]
    return data


def restore(conn, data: dict) -> dict:
    """Replace schedule data (not user accounts) with the contents of a backup file."""
    tables = data.get("tables") or {}
    if not isinstance(tables, dict) or "technicians" not in tables:
        raise ValueError("Not an ANDE scheduler backup file.")
    counts = {}
    for t in reversed(BACKUP_TABLES):
        conn.execute(f"DELETE FROM {t}")
    for t in BACKUP_TABLES:
        rows = tables.get(t) or []
        cols = [r[1] for r in conn.execute(f"PRAGMA table_info({t})")]
        for row in rows:
            keys = [k for k in row if k in cols]
            conn.execute(f"INSERT INTO {t} ({', '.join(keys)}) VALUES ({', '.join('?' * len(keys))})",
                         [row[k] for k in keys])
        counts[t] = len(rows)
    return counts
