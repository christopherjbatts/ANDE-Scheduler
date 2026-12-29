"""Capital Project for Marco Rojas and Randy Tankersly, Dec 1, 2026 - Dec 31, 2027."""
import logging
import sqlite3

from .db import now_iso

log = logging.getLogger("ande.db")

SOURCE = "capital-project-2026-12"
PEOPLE = ["Marco Rojas", "Randy Tankersly"]
CLIENT = "Capital Project"
START = "2026-12-01"
END = "2027-12-31"
NOTES = "6x12 (6 days/week, 12-hr shifts)"


def apply_capital_project(conn: sqlite3.Connection) -> dict:
    """Add the Capital Project assignments once; restarts never duplicate or restore deleted ones."""
    conn.execute("CREATE TABLE IF NOT EXISTS data_loads (name TEXT PRIMARY KEY, applied_at TEXT NOT NULL)")
    if conn.execute("SELECT 1 FROM data_loads WHERE name=?", (SOURCE,)).fetchone():
        return {"added": 0, "already_applied": True}
    if not conn.execute("SELECT COUNT(*) FROM technicians").fetchone()[0]:
        return {"added": 0}
    ts = now_iso()
    conn.execute("INSERT INTO data_loads (name, applied_at) VALUES (?, ?)", (SOURCE, ts))
    added = 0
    for name in PEOPLE:
        row = conn.execute("SELECT id FROM technicians WHERE name=? COLLATE NOCASE AND active=1", (name,)).fetchone()
        if row is None:
            log.warning("Migration 10: %s not on the roster; Capital Project skipped", name)
            continue
        tid = row["id"]
        if conn.execute(
            "SELECT 1 FROM assignments WHERE technician_id=? AND lower(client)=lower(?) AND start_date=? AND end_date=?",
            (tid, CLIENT, START, END),
        ).fetchone():
            log.info("Migration 10: %s already has Capital Project; skipped", name)
            continue
        for o in conn.execute(
            """SELECT id, client, start_date, end_date FROM assignments
               WHERE technician_id=? AND start_date <= ? AND end_date >= ?""", (tid, END, START)).fetchall():
            log.warning("Migration 10: Capital Project for %s overlaps existing assignment %s (%s, %s to %s); both kept",
                        name, o["id"], o["client"], o["start_date"], o["end_date"])
        conn.execute(
            """INSERT INTO assignments (technician_id, client, location, start_date, end_date, shift, method, notes,
                   source, created_by, updated_by, created_at, updated_at)
               VALUES (?, ?, '', ?, ?, '', '', ?, ?, 'system', 'system', ?, ?)""",
            (tid, CLIENT, START, END, NOTES, SOURCE, ts, ts),
        )
        added += 1
        log.info("Migration 10: added Capital Project for %s, %s to %s", name, START, END)
    log.info("Migration 10: Capital Project added %d assignments", added)
    return {"added": added}
