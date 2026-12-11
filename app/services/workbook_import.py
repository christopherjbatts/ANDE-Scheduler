"""
Importer for the legacy "2026 Houston Area Operations - Schedule Worksheet - Rev.0.xlsm".

The workbook layout is read heuristically so small layout changes don't break it:

ANDE NOTES tab
  * the sheet whose name contains "ANDE" and "NOTE"
  * a header row containing a NAME / TECH / EMPLOYEE column; other columns are
    mapped by keyword (CERT/QUAL/THIRD -> third-party certs, COMM -> equipment
    communication sent, LIST/CONFIRM -> equipment list confirmed, EQUIP ->
    equipment notes, NOTE/COMMENT -> notes ...). Without a header row, any row
    containing a roster name is captured as free-text notes.

Call-out grid (every other sheet)
  * the row (within the first 40) holding the most date cells is the date header
  * rows whose first few cells hold a roster name are technician rows
  * each non-empty, non "END OF WEEK" cell under a date is that tech's call-out
    text for that day/week; consecutive columns with identical text are merged
    into one assignment.  Client, shift, method and crew size are parsed from
    the text; the raw text is always kept in the assignment notes.

Always run with --dry-run first and review the preview.
"""
from __future__ import annotations

import io
import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from ..config import CERT_TYPES, CLIENTS, METHODS

TRUTHY = {"Y", "YES", "X", "TRUE", "SENT", "DONE", "CONFIRMED", "COMPLETE", "COMPLETED", "✓", "✔", "1"}
SKIP_TEXT = {"", "-", "--", "N/A", "NA", "END OF WEEK", "EOW", "OPEN", "AVAILABLE", "TBD?"}


def norm(s) -> str:
    return re.sub(r"[^A-Z0-9 ]", "", re.sub(r"\s+", " ", str(s or "").upper())).strip()


def name_keys(name: str) -> set[str]:
    n = norm(name)
    parts = n.split()
    keys = {n}
    if len(parts) >= 2:
        keys.add(f"{parts[-1]} {' '.join(parts[:-1])}")       # "SILVA FLAVIO" (from "Silva, Flavio")
    return keys


def match_tech(value, roster: dict[str, int]) -> int | None:
    v = norm(value)
    if not v:
        return None
    if v in roster:
        return roster[v]
    for key, tid in roster.items():          # tolerate extra text e.g. "FLAVIO SILVA (435)"
        if re.search(rf"\b{re.escape(key)}\b", v):
            return tid
    return None


def to_date(v) -> date | None:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    if isinstance(v, str):
        s = v.strip()
        for fmt in ("%m/%d/%Y", "%m/%d/%y", "%Y-%m-%d", "%d-%b-%Y", "%d-%b-%y"):
            try:
                return datetime.strptime(s, fmt).date()
            except ValueError:
                pass
    return None


def detect_client(text: str) -> str | None:
    t = f" {norm(text)} "
    for c in CLIENTS:
        for alias in c["aliases"]:
            if f" {alias} " in t:
                return c["name"]
    return None


def detect_shift(text: str) -> str:
    t = norm(text)
    night = bool(re.search(r"\b(NIGHT|NIGHTS|NS|N S)\b", t)) or "(N)" in str(text).upper()
    day = bool(re.search(r"\b(DAY|DAYS|DS)\b", t)) or "(D)" in str(text).upper()
    if night and day:
        return "Days/Nights"
    return "Nights" if night else ("Days" if day else "")


def detect_methods(text: str) -> str:
    t = f" {norm(text).replace('/', ' ')} "
    found = [m for m in METHODS if f" {m} " in t]
    return "/".join(found)


def detect_crew(text: str) -> int | None:
    m = re.search(r"(\d+)\s*(MAN|MEN|CREW|TECHS?|PERSON|PPL|HANDS)\b", str(text).upper())
    return int(m.group(1)) if m else None


def detect_location(text: str, client: str | None) -> str:
    parts = [p.strip() for p in re.split(r"\s+[-–@|]\s+|\n|,", str(text)) if p.strip()]
    for p in parts:
        if client and detect_client(p) == client:
            continue
        if detect_shift(p) and len(p) < 12:
            continue
        return p[:120]
    return ""


def truthy(v) -> bool:
    return str(v or "").strip().upper() in TRUTHY or v is True


@dataclass
class ImportResult:
    sheets: list[str] = field(default_factory=list)
    notes_sheet: str | None = None
    tech_notes: dict[int, dict] = field(default_factory=dict)
    certs: list[dict] = field(default_factory=list)
    assignments: list[dict] = field(default_factory=list)
    unmatched_names: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def summary(self, id_to_name: dict[int, str]) -> dict:
        return {
            "sheets": self.sheets,
            "notes_sheet": self.notes_sheet,
            "technicians_with_notes": [id_to_name.get(t, str(t)) for t in self.tech_notes],
            "certs_found": len(self.certs),
            "assignments_found": len(self.assignments),
            "assignments_preview": [
                {**a, "technician": id_to_name.get(a["technician_id"], "?")} for a in self.assignments[:200]
            ],
            "unmatched_names": sorted(set(self.unmatched_names))[:100],
            "warnings": self.warnings,
        }


def _parse_notes_sheet(ws, roster, result: ImportResult):
    rows = list(ws.iter_rows(values_only=True))
    header_idx, colmap = None, {}
    for i, row in enumerate(rows[:20]):
        cells = [norm(c) for c in row]
        if any(c in ("NAME", "TECH", "TECHNICIAN", "EMPLOYEE", "EMPLOYEE NAME", "TECH NAME") for c in cells):
            header_idx = i
            for j, c in enumerate(cells):
                if not c:
                    continue
                if c in ("NAME", "TECH", "TECHNICIAN", "EMPLOYEE", "EMPLOYEE NAME", "TECH NAME"):
                    colmap.setdefault("name", j)
                elif "COMM" in c:
                    colmap.setdefault("equipment_comm_sent", j)
                elif "CONFIRM" in c or ("LIST" in c and "EQUIP" in c):
                    colmap.setdefault("equipment_list_confirmed", j)
                elif "THIRD" in c or "CERT" in c or "QUAL" in c:
                    colmap.setdefault("certs", j)
                elif "LEVEL III" in c or "LIII" in c or "L3" in c:
                    colmap.setdefault("level3", j)
                elif "EQUIP" in c or "KIT" in c:
                    colmap.setdefault("equipment_notes", j)
                elif "METHOD" in c or "DISCIPLINE" in c:
                    colmap.setdefault("methods", j)
                elif "CLASS" in c:
                    colmap.setdefault("job_class", j)
                else:
                    colmap.setdefault(f"col:{c.title()}", j)
            break

    data_rows = rows[header_idx + 1:] if header_idx is not None else rows
    for row in data_rows:
        tid = None
        if "name" in colmap and colmap["name"] < len(row):
            tid = match_tech(row[colmap["name"]], roster)
            if tid is None and row[colmap["name"]] and str(row[colmap["name"]]).strip():
                result.unmatched_names.append(str(row[colmap["name"]]).strip())
        if tid is None:
            for c in row:
                tid = match_tech(c, roster)
                if tid:
                    break
        if tid is None:
            continue
        entry = result.tech_notes.setdefault(tid, {"lines": []})
        if colmap:
            for key, j in colmap.items():
                if key == "name" or j >= len(row) or row[j] in (None, ""):
                    continue
                val = row[j]
                if key in ("equipment_comm_sent", "equipment_list_confirmed"):
                    entry[key] = truthy(val)
                    entry["lines"].append(f"{key.replace('_', ' ').title()}: {val}")
                elif key in ("certs", "level3"):
                    text = str(val)
                    entry["lines"].append(f"Certs: {text}")
                    for ct in CERT_TYPES:
                        if re.search(rf"\b{re.escape(ct.upper())}\b", text.upper()):
                            result.certs.append({"technician_id": tid, "cert_type": ct, "notes": f"Imported from ANDE NOTES: {text}"[:500]})
                    if key == "level3" and truthy(val):
                        result.certs.append({"technician_id": tid, "cert_type": "ANDE Level III", "notes": "Imported from ANDE NOTES"})
                else:
                    label = key[4:] if key.startswith("col:") else key.replace("_", " ").title()
                    entry["lines"].append(f"{label}: {val}")
        else:
            text = " | ".join(str(c) for c in row if c not in (None, "") and match_tech(c, roster) is None)
            if text:
                entry["lines"].append(text)


def _parse_grid_sheet(ws, roster, result: ImportResult):
    rows = list(ws.iter_rows(values_only=True))
    best_idx, best_cols = None, {}
    for i, row in enumerate(rows[:40]):
        cols = {j: d for j, c in enumerate(row) if (d := to_date(c))}
        if len(cols) > len(best_cols):
            best_idx, best_cols = i, cols
    if best_idx is None or len(best_cols) < 5:
        return False
    date_cols = sorted(best_cols.items())
    # span each column covers: until the next column's date - 1 (weekly or daily grids)
    spans = {}
    for k, (j, d) in enumerate(date_cols):
        if k + 1 < len(date_cols):
            gap = (date_cols[k + 1][1] - d).days
        else:
            gap = (d - date_cols[k - 1][1]).days if k else 1
        gap = gap if 1 <= gap <= 7 else 1
        spans[j] = (d, d + timedelta(days=gap - 1))

    found = 0
    for r_i, row in enumerate(rows[best_idx + 1:], start=best_idx + 2):
        tid = None
        for c in row[:6]:
            tid = match_tech(c, roster)
            if tid:
                break
        if not tid:
            first = next((str(c).strip() for c in row[:3] if isinstance(c, str) and c.strip()), "")
            if first and len(first.split()) in (2, 3) and first.replace(" ", "").isalpha() and first.isupper():
                result.unmatched_names.append(first)
            continue
        current = None
        for j, _d in date_cols:
            raw = row[j] if j < len(row) else None
            text = re.sub(r"\s+", " ", str(raw)).strip() if raw is not None else ""
            if norm(text) in SKIP_TEXT or isinstance(raw, (datetime, date)):
                text = ""
            s, e = spans[j]
            if current and text == current["raw"] and s <= current["_end"] + timedelta(days=1):
                current["_end"] = e
                continue
            if current:
                result.assignments.append(current); found += 1
                current = None
            if text:
                current = {"technician_id": tid, "raw": text, "_start": s, "_end": e,
                           "sheet": ws.title, "row": r_i}
        if current:
            result.assignments.append(current); found += 1
    return True


def parse_workbook(source, roster_names: dict[str, int]) -> ImportResult:
    """`source` is a path or bytes. `roster_names` maps technician name -> id."""
    from openpyxl import load_workbook

    if isinstance(source, (bytes, bytearray)):
        source = io.BytesIO(source)
    wb = load_workbook(source, data_only=True, read_only=False, keep_vba=False)
    roster = {}
    for name, tid in roster_names.items():
        for k in name_keys(name):
            roster[k] = tid

    result = ImportResult(sheets=wb.sheetnames)
    for ws in wb.worksheets:
        n = norm(ws.title)
        if "ANDE" in n and "NOTE" in n:
            result.notes_sheet = ws.title
            _parse_notes_sheet(ws, roster, result)
    if not result.notes_sheet:
        result.warnings.append("No 'ANDE NOTES' sheet found.")
    grid_sheets = 0
    for ws in wb.worksheets:
        if ws.title == result.notes_sheet:
            continue
        if _parse_grid_sheet(ws, roster, result):
            grid_sheets += 1
    if not grid_sheets:
        result.warnings.append("No call-out grid (row of dates + technician rows) was recognised.")

    for a in result.assignments:
        raw = a.pop("raw")
        client = detect_client(raw)
        a.update({
            "client": client or raw[:60],
            "location": detect_location(raw, client),
            "shift": detect_shift(raw),
            "method": detect_methods(raw),
            "crew_size": detect_crew(raw),
            "start_date": a.pop("_start").isoformat(),
            "end_date": a.pop("_end").isoformat(),
            "notes": f"{raw}\n[Imported from workbook: sheet '{a.pop('sheet')}', row {a.pop('row')}]",
        })
    return result


def apply_import(conn, result: ImportResult, username: str, replace: bool = True) -> dict:
    from ..db import audit, now_iso
    ts = now_iso()
    removed = 0
    if replace:
        removed = conn.execute("DELETE FROM assignments WHERE source='workbook'").rowcount
        conn.execute("DELETE FROM certifications WHERE source='workbook'")
    for a in result.assignments:
        conn.execute(
            """INSERT INTO assignments (technician_id, client, location, start_date, end_date, shift, crew_size,
                   method, notes, source, created_by, updated_by, created_at, updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,'workbook',?,?,?,?)""",
            (a["technician_id"], a["client"], a["location"], a["start_date"], a["end_date"], a["shift"],
             a["crew_size"], a["method"], a["notes"], username, username, ts, ts))
    seen = set()
    for c in result.certs:
        key = (c["technician_id"], c["cert_type"])
        exists = conn.execute("SELECT 1 FROM certifications WHERE technician_id=? AND cert_type=?", key).fetchone()
        if key in seen or exists:
            continue
        seen.add(key)
        conn.execute(
            """INSERT INTO certifications (technician_id, cert_type, training_status, notes, source, created_at, updated_at)
               VALUES (?,?,?,?, 'workbook', ?, ?)""",
            (c["technician_id"], c["cert_type"], "On File - Verify Dates", c["notes"], ts, ts))
    for tid, info in result.tech_notes.items():
        sets, vals = ["ande_notes = ?", "updated_at = ?"], ["\n".join(info["lines"])[:5000], ts]
        for flag in ("equipment_comm_sent", "equipment_list_confirmed"):
            if flag in info:
                sets.append(f"{flag} = ?"); vals.append(int(info[flag]))
        conn.execute(f"UPDATE technicians SET {', '.join(sets)} WHERE id = ?", (*vals, tid))
    audit(conn, username, "import", "workbook", None,
          json.dumps({"assignments": len(result.assignments), "certs": len(seen), "notes": len(result.tech_notes),
                      "replaced": removed}))
    return {"assignments_imported": len(result.assignments), "assignments_replaced": removed,
            "certs_imported": len(seen), "technicians_updated": len(result.tech_notes)}
