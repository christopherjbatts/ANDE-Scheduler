"""Giang Nguyen's weekly FMC and Muller assignments, Dec 1, 2026 - Dec 31, 2027."""
import logging
import sqlite3
from datetime import date, timedelta

from .db import now_iso

log = logging.getLogger("ande.db")

SOURCE = "fmc-muller-giang-2026-12"
PERSON = "Giang Nguyen"
START = date(2026, 12, 1)
END = date(2027, 12, 31)
# (client, first weekday, last weekday, notes); Monday = 0. Weekends are off.
PATTERN = [
    ("FMC", 0, 3, "FMC: 4 days/week (Monday-Thursday)"),
    ("Muller", 4, 4, "Muller: 1 day/week (Friday)"),
]


def weekly_ranges() -> list[tuple[str, str, str, str]]:
    out = []
    monday = START - timedelta(days=START.weekday())
    while monday <= END:
        for client, first, last, notes in PATTERN:
            s = max(monday + timedelta(days=first), START)
            e = min(monday + timedelta(days=last), END)
            if s <= e:
                out.append((client, s.isoformat(), e.isoformat(), notes))
        monday += timedelta(days=7)
    return out


def apply_fmc_muller(conn: sqlite3.Connection) -> dict:
    """Add the weekly assignments once; restarts never duplicate or restore deleted ones."""
    conn.execute("CREATE TABLE IF NOT EXISTS data_loads (name TEXT PRIMARY KEY, applied_at TEXT NOT NULL)")
    if conn.execute("SELECT 1 FROM data_loads WHERE name=?", (SOURCE,)).fetchone():
        return {"added": 0, "already_applied": True}
    if not conn.execute("SELECT COUNT(*) FROM technicians").fetchone()[0]:
        return {"added": 0}
    ts = now_iso()
    conn.execute("INSERT INTO data_loads (name, applied_at) VALUES (?, ?)", (SOURCE, ts))
    row = conn.execute("SELECT id FROM technicians WHERE name=? COLLATE NOCASE AND active=1", (PERSON,)).fetchone()
    if row is None:
        log.warning("Migration 10: %s not on the roster; FMC and Muller skipped", PERSON)
        return {"added": 0}
    tid = row["id"]
    existing = conn.execute(
        """SELECT id, client, start_date, end_date FROM assignments
           WHERE technician_id=? AND start_date <= ? AND end_date >= ?""",
        (tid, END.isoformat(), START.isoformat())).fetchall()
    added = 0
    overlapped = {}
    for client, s, e, notes in weekly_ranges():
        if any(o["client"].lower() == client.lower() and o["start_date"] == s and o["end_date"] == e for o in existing):
            continue
        for o in existing:
            if o["start_date"] <= e and o["end_date"] >= s:
                overlapped[o["id"]] = o
        conn.execute(
            """INSERT INTO assignments (technician_id, client, location, start_date, end_date, shift, method, notes,
                   source, created_by, updated_by, created_at, updated_at)
               VALUES (?, ?, '', ?, ?, '', '', ?, ?, 'system', 'system', ?, ?)""",
            (tid, client, s, e, notes, SOURCE, ts, ts))
        added += 1
    for o in overlapped.values():
        log.warning("Migration 10: FMC/Muller for %s overlaps existing assignment %s (%s, %s to %s); both kept",
                    PERSON, o["id"], o["client"], o["start_date"], o["end_date"])
    log.info("Migration 10: added %d FMC and Muller assignments for %s, %s to %s", added, PERSON, START, END)
    return {"added": added}
