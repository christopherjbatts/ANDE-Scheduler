"""Vertex TA for Raafat Ghattas, Feb 22 - Mar 14, 2027."""
import logging
import sqlite3

from .db import now_iso

log = logging.getLogger("ande.db")

SOURCE = "vertex-ta-raafat-2027"
PERSON = "Raafat Ghattas"
CLIENT = "Vertex"
START = "2027-02-22"
END = "2027-03-14"
NOTES = "TA; requested by Christopher Freeman (Vertex Site Manager)"


def apply_vertex_ta(conn: sqlite3.Connection) -> dict:
    """Add the Vertex TA once; restarts never duplicate it or restore it after deletion."""
    conn.execute("CREATE TABLE IF NOT EXISTS data_loads (name TEXT PRIMARY KEY, applied_at TEXT NOT NULL)")
    if conn.execute("SELECT 1 FROM data_loads WHERE name=?", (SOURCE,)).fetchone():
        return {"added": 0, "already_applied": True}
    if not conn.execute("SELECT COUNT(*) FROM technicians").fetchone()[0]:
        return {"added": 0}
    ts = now_iso()
    conn.execute("INSERT INTO data_loads (name, applied_at) VALUES (?, ?)", (SOURCE, ts))
    row = conn.execute("SELECT id FROM technicians WHERE name=? COLLATE NOCASE AND active=1", (PERSON,)).fetchone()
    if row is None:
        log.warning("Migration 11: %s not on the roster; Vertex TA skipped", PERSON)
        return {"added": 0}
    tid = row["id"]
    if conn.execute(
        "SELECT 1 FROM assignments WHERE technician_id=? AND lower(client)=lower(?) AND start_date=? AND end_date=?",
        (tid, CLIENT, START, END),
    ).fetchone():
        log.info("Migration 11: %s already has the Vertex TA; skipped", PERSON)
        return {"added": 0}
    for o in conn.execute(
        """SELECT id, client, start_date, end_date FROM assignments
           WHERE technician_id=? AND start_date <= ? AND end_date >= ?""", (tid, END, START)).fetchall():
        log.warning("Migration 11: Vertex TA for %s overlaps existing assignment %s (%s, %s to %s); both kept",
                    PERSON, o["id"], o["client"], o["start_date"], o["end_date"])
    conn.execute(
        """INSERT INTO assignments (technician_id, client, location, start_date, end_date, shift, method, notes,
               source, created_by, updated_by, created_at, updated_at)
           VALUES (?, ?, '', ?, ?, '', '', ?, ?, 'system', 'system', ?, ?)""",
        (tid, CLIENT, START, END, NOTES, SOURCE, ts, ts),
    )
    log.info("Migration 11: added Vertex TA for %s, %s to %s", PERSON, START, END)
    return {"added": 1}
