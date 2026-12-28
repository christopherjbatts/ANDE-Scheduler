"""Q1 2027 TAR season assignments from the "PAUT - 1st Quarter TAR Season" roster.

Applied once to fresh installs (after the roster is seeded) and once to an existing
database (data migration 4). Existing assignments are never changed or removed, and an
item that is already on the schedule (same technician, client, site and dates) is skipped.

Held back on purpose:
* OPEN, PAUT Asst 1; OPEN, PAUT Asst 2; OPEN, PAUT Tech: unfilled positions. Chris asked
  (Dec 27, 2026) that all three and their assignments be removed. Migration 6 does that.
* Garrett Fleming, James Logan Trent, Daniel Meadows and Hiedi Taylor: named on the TAR
  roster but supplied by other departments. Chris asked (Dec 27, 2026) that they stay off
  the ANDE roster. Migration 5 removes them from databases that already loaded them.
* Tye Walton (Valero TAR, 11-29 Jan 2027, Tentative): Chris does not want Ty on the list (he does not report to Chris).
* CITGO "PAUT Tech OPEN, Late Jan/Early Feb, 25 days" and "Dalton Chris Ennis, Late Jan/Early Feb, 20 days":
  Chris chose Jan 18, 2027 as the start; durations count Monday-Saturday with Sundays off
  (25 days -> Feb 15, 2027; 20 days -> Feb 9, 2027), as Daniel Meadows's 12 days = Jan 18-30.
"""
from __future__ import annotations

import json
import logging
import sqlite3

from .db import now_iso
from .services.names import same_person_key

log = logging.getLogger("ande.db")

SOURCE = "tar-q1-2027"

# People named on the TAR roster who are not yet on the ANDE roster.
# Blank job class and no certifications: neither was provided.
NEW_PEOPLE = ["Christopher Roy"]
# Certifications Chris supplied for TAR roster additions (exact order). Others were not provided.
NEW_PEOPLE_METHODS = {"Christopher Roy": ["UTSW", "AUTC", "PAUT"]}

# The three unfilled CITGO positions were removed at Chris's request (Dec 27, 2026).
# Migration 6 removes them from databases that already loaded them.
OPEN_POSITIONS: list[str] = []

# technician (stored roster name), client, location, start, end, shift, method, notes
TAR_ASSIGNMENTS = [
    ("Eric Hallberg", "Valero", "Port Arthur", "2026-12-14", "2026-12-18", "", "PAUT", "PAUT Tech; Pre-Down"),
    ("Eric Hallberg", "Valero", "Port Arthur", "2026-12-28", "2027-01-08", "", "PAUT", "PAUT Tech; Pre-Down"),
    ("Michael Walker", "Valero", "Port Arthur", "2027-01-11", "2027-01-29", "", "PAUT", "PAUT Tech; TAR"),
    ("Eric Hallberg", "Exxon/XOM", "Baytown", "2027-01-18", "2027-02-14", "Days", "PAUT", "ISQ or Exxon PAUT"),
    ("Raafat Ghattas", "Exxon/XOM", "Baytown", "2027-01-18", "2027-02-14", "Nights", "PAUT", "ISQ or Exxon PAUT"),
    ("Justin Cosio", "CITGO", "Lake Charles", "2027-01-18", "2027-03-06", "Days", "PAUT", "PAUT Tech"),
    # Chris confirmed the spelling "Kai Greenwood" (stored earlier as "Kia Greenwood")
    ("Kai Greenwood", "CITGO", "Lake Charles", "2027-01-18", "2027-03-06", "", "PAUT", "PAUT Asst"),
    ("Christopher Roy", "CITGO", "Lake Charles", "2027-01-18", "2027-03-06", "", "PAUT", "PAUT Tech"),
    # "Dalton Chris Ennis" on the TAR roster -> existing Christopher Ennis (name kept as is)
    ("Christopher Ennis", "CITGO", "Lake Charles", "2027-01-18", "2027-02-09", "", "PAUT",
     "PAUT Tech; Late Jan/Early Feb; 20 days"),
]


# Alternate spellings that refer to the same roster person.
ALIASES = {"Christopher Roy": ["Chris Roy", "Roy, Chris"]}


def _find(conn: sqlite3.Connection, name: str):
    keys = {same_person_key(n) for n in [name] + ALIASES.get(name, [])}
    for r in conn.execute("SELECT id, name FROM technicians"):
        if r["name"].strip().lower() == name.lower() or same_person_key(r["name"]) in keys:
            return r["id"]
    return None


def _ensure_person(conn: sqlite3.Connection, name: str, notes: str, ts: str) -> int:
    tid = _find(conn, name)
    if tid is not None:
        return tid
    order = conn.execute("SELECT COALESCE(MAX(sort_order), 0) + 1 FROM technicians").fetchone()[0]
    cur = conn.execute(
        """INSERT INTO technicians (name, job_class, secondary_job_class, methods, offshore, ropes,
               notes, sort_order, active, created_at, updated_at) VALUES (?, '', '', '[]', 0, 0, ?, ?, 1, ?, ?)""",
        (name, notes, order, ts, ts),
    )
    log.info("TAR schedule: added technician %s", name)
    return cur.lastrowid


def rename_kia_to_kai(conn: sqlite3.Connection, ts: str) -> None:
    """Rename 'Kia Greenwood' to 'Kai Greenwood' on existing databases, keeping id, certs and assignments.

    If 'Kai Greenwood' already exists as a separate row, nothing is renamed (no merge).
    """
    kia = conn.execute("SELECT id FROM technicians WHERE name = 'Kia Greenwood' COLLATE NOCASE").fetchone()
    if not kia:
        return
    if conn.execute("SELECT 1 FROM technicians WHERE name = 'Kai Greenwood' COLLATE NOCASE").fetchone():
        log.warning("TAR schedule: both Kia and Kai Greenwood exist; leaving names unchanged")
        return
    conn.execute("UPDATE technicians SET name='Kai Greenwood', updated_at=? WHERE id=?", (ts, kia["id"]))
    log.info("TAR schedule: renamed Kia Greenwood to Kai Greenwood")


def rename_chris_roy(conn: sqlite3.Connection, ts: str) -> None:
    """If the roster already has 'Chris Roy', rename that one entry to 'Christopher Roy'.

    Skipped if a separate 'Christopher Roy' entry already exists, so nobody is merged or duplicated.
    """
    if conn.execute("SELECT 1 FROM technicians WHERE name = 'Christopher Roy' COLLATE NOCASE").fetchone():
        return
    keys = {same_person_key(n) for n in ALIASES["Christopher Roy"]}
    rows = [r for r in conn.execute("SELECT id, name FROM technicians") if same_person_key(r["name"]) in keys]
    if len(rows) == 1:
        conn.execute("UPDATE technicians SET name='Christopher Roy', updated_at=? WHERE id=?", (ts, rows[0]["id"]))
        log.info("TAR schedule: renamed %s to Christopher Roy", rows[0]["name"])


def set_methods(conn: sqlite3.Connection, tid: int, methods: list[str], ts: str) -> None:
    """Set the methods shown under the name, and add matching seeded certification rows (same as the roster seed)."""
    conn.execute("UPDATE technicians SET methods=?, updated_at=? WHERE id=?", (json.dumps(methods), ts, tid))
    existing = {(r[0] or "").strip().upper() for r in conn.execute(
        "SELECT cert_type FROM certifications WHERE technician_id=?", (tid,))}
    for m in methods:
        if m.upper() not in existing:
            conn.execute(
                """INSERT INTO certifications (technician_id, cert_type, training_status, notes, source,
                       created_at, updated_at) VALUES (?,?,?,?,?,?,?)""",
                (tid, m, "On File - Verify Dates",
                 "Seeded from roster - add cert number, issue and expiration dates.", "seed", ts, ts),
            )
            existing.add(m.upper())


def apply_tar_schedule(conn: sqlite3.Connection) -> dict:
    """Add the TAR roster people and assignments. Safe to call more than once."""
    conn.execute("CREATE TABLE IF NOT EXISTS data_loads (name TEXT PRIMARY KEY, applied_at TEXT NOT NULL)")
    if conn.execute("SELECT 1 FROM data_loads WHERE name=?", (SOURCE,)).fetchone():
        return {"added_assignments": 0, "skipped": 0, "already_applied": True}
    if not conn.execute("SELECT COUNT(*) FROM technicians").fetchone()[0]:
        return {"added_assignments": 0, "skipped": 0}
    ts = now_iso()
    conn.execute("INSERT INTO data_loads (name, applied_at) VALUES (?, ?)", (SOURCE, ts))
    rename_kia_to_kai(conn, ts)
    rename_chris_roy(conn, ts)
    for name in NEW_PEOPLE:
        tid = _ensure_person(conn, name, "Added from the Q1 2027 TAR roster.", ts)
        if name in NEW_PEOPLE_METHODS:
            set_methods(conn, tid, NEW_PEOPLE_METHODS[name], ts)
    for name in OPEN_POSITIONS:
        _ensure_person(conn, name, "Unfilled position from the Q1 2027 TAR roster (CITGO Lake Charles, PAUT Asst).", ts)
    added = skipped = 0
    for tech, client, location, start, end, shift, method, notes in TAR_ASSIGNMENTS:
        tid = _find(conn, tech)
        if tid is None:
            log.warning("TAR schedule: technician %s not found; assignment skipped", tech)
            skipped += 1
            continue
        exists = conn.execute(
            """SELECT 1 FROM assignments WHERE technician_id=? AND lower(client)=lower(?) AND lower(location)=lower(?)
               AND start_date=? AND end_date=?""",
            (tid, client, location, start, end),
        ).fetchone()
        if exists:
            skipped += 1
            continue
        conn.execute(
            """INSERT INTO assignments (technician_id, client, location, start_date, end_date, shift, method, notes,
                   source, created_by, updated_by, created_at, updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (tid, client, location, start, end, shift, method, notes, SOURCE, "system", "system", ts, ts),
        )
        added += 1
    log.info("TAR schedule: added %d assignments, skipped %d", added, skipped)
    return {"added_assignments": added, "skipped": skipped}


# Named on the Q1 2027 TAR roster but supplied by other departments. Chris asked that they
# stay off the ANDE roster, together with the assignments imported for them.
OTHER_DEPARTMENT_PEOPLE = ["Garrett Fleming", "James Logan Trent", "Daniel Meadows", "Hiedi Taylor"]
_TAR_ADDED_NOTE = "Added from the Q1 2027 TAR roster."


def _other_data(conn: sqlite3.Connection, row: sqlite3.Row) -> list[str]:
    """Data on this technician that did not come from the TAR import."""
    tid = row["id"]
    found = []
    if conn.execute("SELECT 1 FROM assignments WHERE technician_id=? LIMIT 1", (tid,)).fetchone():
        found.append("assignments")
    if conn.execute("SELECT 1 FROM certifications WHERE technician_id=? LIMIT 1", (tid,)).fetchone():
        found.append("certifications")
    if conn.execute("SELECT 1 FROM equipment WHERE technician_id=? LIMIT 1", (tid,)).fetchone():
        found.append("equipment")
    if conn.execute("SELECT 1 FROM equipment_events WHERE technician_id=? LIMIT 1", (tid,)).fetchone():
        found.append("equipment history")
    notes = (row["notes"] or "").strip()
    if notes and notes != _TAR_ADDED_NOTE:
        found.append("notes")
    if (row["ande_notes"] or "").strip():
        found.append("ANDE notes")
    if (row["job_class"] or "").strip() or (row["secondary_job_class"] or "").strip():
        found.append("job class")
    methods = (row["methods"] or "").strip()
    if methods not in ("", "[]"):
        found.append("methods")
    if row["offshore"] or row["ropes"] or row["equipment_comm_sent"] or row["equipment_list_confirmed"]:
        found.append("roster flags")
    return found


def remove_other_department_people(conn: sqlite3.Connection) -> dict:
    """Migration 5: take the other-department TAR personnel off the roster, once.

    * Deletes only their assignments imported from the TAR roster (source 'tar-q1-2027'),
      including pieces split off by a per-day edit, which keep that source.
    * If nothing else is attached to the person, the roster row is deleted.
    * If they have any other data (another assignment, certifications, equipment,
      equipment history, or details entered on the roster row), that data is kept and
      the person is deactivated instead, which is how the app removes someone from the
      roster while keeping their history. They no longer appear on the schedule.
    * Nobody else, and no user account or password, is changed.
    """
    removed, deactivated, assignments_removed = [], [], 0
    ts = now_iso()
    for name in OTHER_DEPARTMENT_PEOPLE:
        row = conn.execute("SELECT * FROM technicians WHERE name = ? COLLATE NOCASE", (name,)).fetchone()
        if row is None:
            continue
        tid = row["id"]
        n = conn.execute(
            "DELETE FROM assignments WHERE technician_id=? AND source=?", (tid, SOURCE)
        ).rowcount
        assignments_removed += n
        extra = _other_data(conn, row)
        if extra:
            conn.execute("UPDATE technicians SET active=0, updated_at=? WHERE id=?", (ts, tid))
            deactivated.append(name)
            log.info("Migration 5: removed %d TAR assignment(s) for %s and deactivated them; kept other data: %s",
                     n, name, ", ".join(extra))
        else:
            conn.execute("DELETE FROM technicians WHERE id=?", (tid,))
            removed.append(name)
            log.info("Migration 5: removed %s and %d TAR assignment(s)", name, n)
    return {"removed": removed, "deactivated": deactivated, "assignments_removed": assignments_removed}


# Unfilled CITGO Lake Charles positions Chris asked to remove, with their imported assignments.
REMOVED_OPEN_POSITIONS = ["OPEN, PAUT Asst 1", "OPEN, PAUT Asst 2", "OPEN, PAUT Tech"]
_OPEN_ADDED_NOTE = "Unfilled position from the Q1 2027 TAR roster (CITGO Lake Charles, PAUT Asst)."


def remove_open_positions(conn: sqlite3.Connection) -> dict:
    """Migration 6: remove the three OPEN placeholder rows and their imported assignments, once.

    * Deletes only assignments imported from the TAR roster (source 'tar-q1-2027') that are
      still on one of these rows, including pieces split off by a per-day edit.
    * If nothing else is attached, the placeholder row is deleted.
    * If the row has other data (another assignment, certifications, equipment, equipment
      history, or details entered on the row), that data is kept and the row is deactivated
      so it stays off the schedule.
    * Nobody else, and no user account or password, is changed.
    """
    removed, deactivated, assignments_removed = [], [], 0
    ts = now_iso()
    for name in REMOVED_OPEN_POSITIONS:
        row = conn.execute("SELECT * FROM technicians WHERE name = ? COLLATE NOCASE", (name,)).fetchone()
        if row is None:
            continue
        tid = row["id"]
        n = conn.execute(
            "DELETE FROM assignments WHERE technician_id=? AND source=?", (tid, SOURCE)
        ).rowcount
        assignments_removed += n
        extra = _other_data(conn, row)
        notes = (row["notes"] or "").strip()
        if notes == _OPEN_ADDED_NOTE and "notes" in extra:
            extra.remove("notes")
        if extra:
            conn.execute("UPDATE technicians SET active=0, updated_at=? WHERE id=?", (ts, tid))
            deactivated.append(name)
            log.info("Migration 6: removed %d TAR assignment(s) for %s and deactivated it; kept other data: %s",
                     n, name, ", ".join(extra))
        else:
            conn.execute("DELETE FROM technicians WHERE id=?", (tid,))
            removed.append(name)
            log.info("Migration 6: removed %s and %d TAR assignment(s)", name, n)
    return {"removed": removed, "deactivated": deactivated, "assignments_removed": assignments_removed}


# Tentative Exxon Beaumont TAR (Michelle D. Hoke, added Dec 28, 2026), Mar 27 - May 19, 2027.
# Only the seven people on Chris's ANDE roster. Heidi Taylor (other department) and the eight
# OPEN rows on that roster are left off at Chris's request. The app has no status field,
# so "Tentative" goes at the start of the notes.
BEAUMONT_SOURCE = "tar-exxon-beaumont-2027"
BEAUMONT_ASSIGNMENTS = [
    ("Eric Hallberg", "Days", "PAUT Tech"),
    ("Justin Cosio", "Days", "PAUT Tech"),
    ("Raafat Ghattas", "Days", "PAUT Tech"),
    ("Michael Walker", "Nights", "PAUT Tech"),
    ("Christopher Ennis", "Nights", "PAUT Tech"),
    ("Christopher Roy", "Nights", "PAUT Tech"),
    ("Kai Greenwood", "Days", "PAUT Asst"),
]
BEAUMONT_CLIENT, BEAUMONT_LOCATION = "Exxon/XOM", "Beaumont"
BEAUMONT_START, BEAUMONT_END = "2027-03-27", "2027-05-19"


def apply_beaumont_tar(conn: sqlite3.Connection) -> dict:
    """Add the tentative Exxon Beaumont TAR assignments, once.

    Recorded in data_loads, so restarts never duplicate them or restore deleted ones. Adds no
    technicians: anyone not on the roster is skipped. An identical existing item is skipped.
    """
    conn.execute("CREATE TABLE IF NOT EXISTS data_loads (name TEXT PRIMARY KEY, applied_at TEXT NOT NULL)")
    if conn.execute("SELECT 1 FROM data_loads WHERE name=?", (BEAUMONT_SOURCE,)).fetchone():
        return {"added": 0, "skipped": 0, "already_applied": True}
    if not conn.execute("SELECT COUNT(*) FROM technicians").fetchone()[0]:
        return {"added": 0, "skipped": 0}
    ts = now_iso()
    conn.execute("INSERT INTO data_loads (name, applied_at) VALUES (?, ?)", (BEAUMONT_SOURCE, ts))
    added = skipped = 0
    for tech, shift, role in BEAUMONT_ASSIGNMENTS:
        row = conn.execute("SELECT id FROM technicians WHERE name=? COLLATE NOCASE AND active=1", (tech,)).fetchone()
        if row is None:
            log.warning("Migration 7: %s not on the roster; Beaumont assignment skipped", tech)
            skipped += 1
            continue
        exists = conn.execute(
            """SELECT 1 FROM assignments WHERE technician_id=? AND lower(client)=lower(?) AND lower(location)=lower(?)
               AND start_date=? AND end_date=?""",
            (row["id"], BEAUMONT_CLIENT, BEAUMONT_LOCATION, BEAUMONT_START, BEAUMONT_END),
        ).fetchone()
        if exists:
            skipped += 1
            continue
        conn.execute(
            """INSERT INTO assignments (technician_id, client, location, start_date, end_date, shift, method, notes,
                   source, created_by, updated_by, created_at, updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (row["id"], BEAUMONT_CLIENT, BEAUMONT_LOCATION, BEAUMONT_START, BEAUMONT_END, shift, "PAUT",
             f"Tentative; {role}; Exxon Beaumont TAR", BEAUMONT_SOURCE, "system", "system", ts, ts),
        )
        added += 1
        log.info("Migration 7: added tentative Exxon Beaumont TAR for %s (%s, %s)", tech, shift, role)
    log.info("Migration 7: Exxon Beaumont TAR added %d assignments, skipped %d", added, skipped)
    return {"added": added, "skipped": skipped}


# BP offshore rotation, 2 weeks on / 2 weeks off, Q1 2027 (Chris, Dec 28, 2026).
# Hitch A: Eric Scanlin and Yong Ton. Hitch B: Amine Brittain (opposite hitch).
BP_SOURCE = "bp-offshore-rotation-q1-2027"
BP_HITCH_A = [("2027-01-04", "2027-01-17"), ("2027-02-01", "2027-02-14"), ("2027-03-01", "2027-03-14")]
BP_HITCH_B = [("2027-01-18", "2027-01-31"), ("2027-02-15", "2027-02-28"), ("2027-03-15", "2027-03-28")]
BP_ROTATION = (
    [("Eric Scanlin", s, e, "A") for s, e in BP_HITCH_A]
    + [("Yong Ton", s, e, "A") for s, e in BP_HITCH_A]
    + [("Amine Brittain", s, e, "B") for s, e in BP_HITCH_B]
)


def apply_bp_rotation(conn: sqlite3.Connection) -> dict:
    """Add the BP offshore rotation assignments, once.

    Recorded in data_loads, so restarts never duplicate them or restore deleted ones. Adds no
    technicians: anyone not on the roster is skipped. An identical existing item is skipped.
    Shift and method are left blank because neither was specified.
    """
    conn.execute("CREATE TABLE IF NOT EXISTS data_loads (name TEXT PRIMARY KEY, applied_at TEXT NOT NULL)")
    if conn.execute("SELECT 1 FROM data_loads WHERE name=?", (BP_SOURCE,)).fetchone():
        return {"added": 0, "skipped": 0, "already_applied": True}
    if not conn.execute("SELECT COUNT(*) FROM technicians").fetchone()[0]:
        return {"added": 0, "skipped": 0}
    ts = now_iso()
    conn.execute("INSERT INTO data_loads (name, applied_at) VALUES (?, ?)", (BP_SOURCE, ts))
    added = skipped = 0
    for tech, start, end, hitch in BP_ROTATION:
        row = conn.execute("SELECT id FROM technicians WHERE name=? COLLATE NOCASE AND active=1", (tech,)).fetchone()
        if row is None:
            log.warning("Migration 8: %s not on the roster; BP rotation assignment skipped", tech)
            skipped += 1
            continue
        exists = conn.execute(
            """SELECT 1 FROM assignments WHERE technician_id=? AND lower(client)='bp' AND lower(location)='offshore'
               AND start_date=? AND end_date=?""",
            (row["id"], start, end),
        ).fetchone()
        if exists:
            skipped += 1
            continue
        conn.execute(
            """INSERT INTO assignments (technician_id, client, location, start_date, end_date, shift, method, notes,
                   source, created_by, updated_by, created_at, updated_at)
               VALUES (?, 'BP', 'Offshore', ?, ?, '', '', ?, ?, 'system', 'system', ?, ?)""",
            (row["id"], start, end, f"2-on / 2-off rotation (Hitch {hitch})", BP_SOURCE, ts, ts),
        )
        added += 1
        log.info("Migration 8: added BP offshore rotation for %s, %s to %s (Hitch %s)", tech, start, end, hitch)
    log.info("Migration 8: BP offshore rotation added %d assignments, skipped %d", added, skipped)
    return {"added": added, "skipped": skipped}
