"""SQLite schema, migrations and seed loader.

Migrations are an ordered list of SQL scripts. To change the schema, APPEND a new
entry to MIGRATIONS (never edit an old one); it runs automatically on next start.
"""
from __future__ import annotations

import json
import logging
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from .seed_data import ROSTER

log = logging.getLogger("ande.db")

MIGRATIONS: list[str] = [
    # 1 - initial schema
    """
    CREATE TABLE users (
        id INTEGER PRIMARY KEY,
        username TEXT NOT NULL UNIQUE COLLATE NOCASE,
        display_name TEXT NOT NULL DEFAULT '',
        password_hash TEXT NOT NULL,
        role TEXT NOT NULL CHECK (role IN ('admin','lead','viewer')),
        active INTEGER NOT NULL DEFAULT 1,
        session_version INTEGER NOT NULL DEFAULT 1,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    );
    CREATE TABLE technicians (
        id INTEGER PRIMARY KEY,
        name TEXT NOT NULL UNIQUE COLLATE NOCASE,
        job_class TEXT NOT NULL DEFAULT '',
        secondary_job_class TEXT NOT NULL DEFAULT '',
        methods TEXT NOT NULL DEFAULT '[]',          -- JSON list
        offshore INTEGER NOT NULL DEFAULT 0,
        ropes INTEGER NOT NULL DEFAULT 0,
        equipment_comm_sent INTEGER NOT NULL DEFAULT 0,
        equipment_list_confirmed INTEGER NOT NULL DEFAULT 0,
        ande_notes TEXT NOT NULL DEFAULT '',
        notes TEXT NOT NULL DEFAULT '',
        sort_order INTEGER NOT NULL DEFAULT 0,
        active INTEGER NOT NULL DEFAULT 1,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    );
    CREATE TABLE assignments (
        id INTEGER PRIMARY KEY,
        technician_id INTEGER NOT NULL REFERENCES technicians(id) ON DELETE CASCADE,
        client TEXT NOT NULL,
        location TEXT NOT NULL DEFAULT '',
        start_date TEXT NOT NULL,
        end_date TEXT NOT NULL,
        shift TEXT NOT NULL DEFAULT '',
        crew_size INTEGER,
        method TEXT NOT NULL DEFAULT '',
        notes TEXT NOT NULL DEFAULT '',
        source TEXT NOT NULL DEFAULT 'manual',       -- manual | workbook | restore
        created_by TEXT NOT NULL DEFAULT '',
        updated_by TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        CHECK (end_date >= start_date)
    );
    CREATE INDEX ix_assign_tech_dates ON assignments(technician_id, start_date, end_date);
    CREATE TABLE certifications (
        id INTEGER PRIMARY KEY,
        technician_id INTEGER NOT NULL REFERENCES technicians(id) ON DELETE CASCADE,
        cert_type TEXT NOT NULL,
        level TEXT NOT NULL DEFAULT '',
        cert_number TEXT NOT NULL DEFAULT '',
        issuer TEXT NOT NULL DEFAULT '',
        issue_date TEXT,
        expiration_date TEXT,
        training_status TEXT NOT NULL DEFAULT '',
        notes TEXT NOT NULL DEFAULT '',
        source TEXT NOT NULL DEFAULT 'manual',
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    );
    CREATE INDEX ix_cert_tech ON certifications(technician_id);
    CREATE TABLE equipment (
        id INTEGER PRIMARY KEY,
        asset_id TEXT NOT NULL UNIQUE COLLATE NOCASE,
        name TEXT NOT NULL,
        category TEXT NOT NULL DEFAULT 'Other',
        serial_number TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT 'Available',
        technician_id INTEGER REFERENCES technicians(id) ON DELETE SET NULL,
        checkout_date TEXT,
        calibration_due TEXT,
        notes TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    );
    CREATE TABLE equipment_events (
        id INTEGER PRIMARY KEY,
        equipment_id INTEGER NOT NULL REFERENCES equipment(id) ON DELETE CASCADE,
        action TEXT NOT NULL,
        technician_id INTEGER REFERENCES technicians(id) ON DELETE SET NULL,
        technician_name TEXT NOT NULL DEFAULT '',
        detail TEXT NOT NULL DEFAULT '',
        username TEXT NOT NULL DEFAULT '',
        at TEXT NOT NULL
    );
    CREATE TABLE audit_log (
        id INTEGER PRIMARY KEY,
        at TEXT NOT NULL,
        username TEXT NOT NULL,
        action TEXT NOT NULL,
        entity TEXT NOT NULL,
        entity_id INTEGER,
        detail TEXT NOT NULL DEFAULT ''
    );
    """,
    # 2 - daily assignments. Assignments already store exact start/end dates, so a
    # single-day task is simply start_date == end_date and nothing needs rewriting.
    # This migration only adds a lookup index used by the daily view / day queries.
    # Existing (weekly) assignments are left exactly as they are.
    """
    CREATE INDEX IF NOT EXISTS ix_assign_dates ON assignments(start_date, end_date);
    """,
]

# 3 - certification lists corrected by Chris (Dec 27, 2026) for three technicians.
# Data-only and targeted by name: sets technicians.methods (shown under the name on the
# schedule) and makes the seeded certification rows match. See apply_cert_corrections().
CERT_CORRECTIONS: dict[str, list[str]] = {
    "Flavio Silva": ["UTSW", "AUTC", "PAUT", "TOFD", "TFM", "FractureM"],
    "Marko Alekszity": ["UTSW", "AUTC", "PAUT", "HT-PAUT", "TOFD", "TFM"],
    "Rodrigo Silva": ["UTSW", "AUTC", "PAUT", "TOFD"],
    "Eric Scanlin": ["UTSW", "AUTC", "PAUT", "Mskip"],
    "Michael Walker": ["UTSW", "AUTC", "PAUT", "TOFD", "Mskip", "FractureM"],
    "Nabil Ward": ["UTSW", "AUTC"],
    "Randy Tankersly": ["UTSW", "AUTC", "PAUT"],
    "Yong Ton": ["UTSW", "AUTC", "PAUT", "Mskip"],
    "Eric Hallberg": ["UTSW", "AUTC", "PAUT", "GUL"],
    "Raafat Ghattas": ["UTSW", "AUTC", "PAUT", "TOFD", "Mskip", "FractureM"],
    "Justin Cosio": ["UTSW", "AUTC", "PAUT", "HT-PAUT", "TOFD", "TFM", "Mskip", "FractureM"],
    "Amine Brittain": ["UTSW", "AUTC", "PAUT", "Mskip"],
    "Giang Nguyen": ["UTSW", "PAUT"],
    "Marco Rojas": ["UTSW", "PAUT"],
}
# Technicians added to an existing roster (Dec 27, 2026). Job class was not provided, so it is left blank.
NEW_TECHNICIANS: list[dict] = [
    dict(name="Christopher Ennis", methods=["UTSW", "AUTC", "PAUT"]),
    dict(name="Kai Greenwood", methods=["AUTC Asst."]),
]
# Old roster methods that were seeded as certification rows for these technicians.
_OLD_SEEDED_METHODS = ["PAUT", "TOFD", "UT", "AUT", "GUL"]


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def connect(db_path: Path | str) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path), timeout=15, detect_types=0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 15000")
    return conn


@contextmanager
def session(db_path):
    conn = connect(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def migrate(conn: sqlite3.Connection) -> int:
    conn.execute("CREATE TABLE IF NOT EXISTS schema_version (version INTEGER NOT NULL)")
    row = conn.execute("SELECT version FROM schema_version").fetchone()
    current = row["version"] if row else 0
    if not row:
        conn.execute("INSERT INTO schema_version (version) VALUES (0)")
    target = len(MIGRATIONS) + len(DATA_MIGRATIONS)
    for i in range(current + 1, target + 1):
        log.info("Applying migration %s", i)
        if i <= len(MIGRATIONS):
            script = MIGRATIONS[i - 1]
            conn.executescript("BEGIN;" + script + "; UPDATE schema_version SET version = %d; COMMIT;" % i)
        else:
            conn.execute("BEGIN")
            try:
                DATA_MIGRATIONS[i - len(MIGRATIONS) - 1](conn)
                conn.execute("UPDATE schema_version SET version = ?", (i,))
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise
    return target


def apply_cert_corrections(conn: sqlite3.Connection) -> None:
    """Migration 3: update the three technicians' method lists and their certification rows.

    * technicians.methods is replaced with the corrected list (order preserved).
    * Certification rows that were seeded from the old roster methods (source 'seed',
      type UT/AUT/...) and are no longer in the corrected list are removed. Seeded rows
      that stay keep any cert number / dates entered since.
    * Corrected types that have no certification row yet are added as seeded rows.
    * Certification rows added manually or imported (source != 'seed') are never touched.
    * No other technician, assignment, user or password is affected.
    """
    ts = now_iso()
    for name, methods in CERT_CORRECTIONS.items():
        row = conn.execute("SELECT id, methods FROM technicians WHERE name = ? COLLATE NOCASE", (name,)).fetchone()
        if not row:
            continue
        tid = row["id"]
        conn.execute("UPDATE technicians SET methods = ?, updated_at = ? WHERE id = ?", (json.dumps(methods), ts, tid))
        old = {m.upper() for m in _OLD_SEEDED_METHODS}
        wanted = {m.upper() for m in methods}
        for c in conn.execute("SELECT id, cert_type FROM certifications WHERE technician_id = ? AND source = 'seed'",
                              (tid,)).fetchall():
            ct = (c["cert_type"] or "").strip().upper()
            if ct in old and ct not in wanted:
                conn.execute("DELETE FROM certifications WHERE id = ?", (c["id"],))
        existing = {(r[0] or "").strip().upper()
                    for r in conn.execute("SELECT cert_type FROM certifications WHERE technician_id = ?", (tid,))}
        for m in methods:
            if m.upper() not in existing:
                conn.execute(
                    """INSERT INTO certifications (technician_id, cert_type, training_status, notes, source,
                           created_at, updated_at) VALUES (?,?,?,?,?,?,?)""",
                    (tid, m, "On File - Verify Dates",
                     "Seeded from roster - add cert number, issue and expiration dates.", "seed", ts, ts),
                )
                existing.add(m.upper())
        log.info("Migration 3: updated certifications for %s", name)
    add_new_technicians(conn)


def add_new_technicians(conn: sqlite3.Connection) -> None:
    """Append NEW_TECHNICIANS to the end of an existing roster, once.

    Does nothing on an empty database (seed_roster loads the full roster, which already
    includes them) and skips anyone already present, active or not, so no duplicates.
    """
    if not conn.execute("SELECT COUNT(*) FROM technicians").fetchone()[0]:
        return
    ts = now_iso()
    for t in NEW_TECHNICIANS:
        names = [t["name"]] + (["Kia Greenwood"] if t["name"] == "Kai Greenwood" else [])
        if any(conn.execute("SELECT 1 FROM technicians WHERE name = ? COLLATE NOCASE", (n,)).fetchone() for n in names):
            continue
        order = conn.execute("SELECT COALESCE(MAX(sort_order), 0) + 1 FROM technicians").fetchone()[0]
        cur = conn.execute(
            """INSERT INTO technicians (name, job_class, secondary_job_class, methods, offshore, ropes,
                   notes, sort_order, created_at, updated_at) VALUES (?, '', '', ?, 0, 0, '', ?, ?, ?)""",
            (t["name"], json.dumps(t["methods"]), order, ts, ts),
        )
        for m in t["methods"]:
            conn.execute(
                """INSERT INTO certifications (technician_id, cert_type, training_status, notes, source,
                       created_at, updated_at) VALUES (?,?,?,?,?,?,?)""",
                (cur.lastrowid, m, "On File - Verify Dates",
                 "Seeded from roster - add cert number, issue and expiration dates.", "seed", ts, ts),
            )
        log.info("Migration 3: added technician %s", t["name"])


# Python data migrations run after the SQL migrations, numbered consecutively.
def apply_tar_migration(conn: sqlite3.Connection) -> None:
    """Migration 4: Q1 2027 TAR season roster and assignments (see app/tar_schedule.py).

    Does nothing on an empty database; init_db applies the TAR schedule after the roster is seeded.
    """
    from .tar_schedule import apply_tar_schedule
    apply_tar_schedule(conn)


def remove_other_department_migration(conn: sqlite3.Connection) -> None:
    """Migration 5: remove TAR personnel supplied by other departments (see app/tar_schedule.py).

    Runs once. Fresh installs never add these people, so this finds nothing there.
    """
    from .tar_schedule import remove_other_department_people
    remove_other_department_people(conn)


def remove_open_positions_migration(conn: sqlite3.Connection) -> None:
    """Migration 6: remove the three OPEN positions and their imported assignments.

    Runs once. Fresh installs never add these rows, so this finds nothing there.
    """
    from .tar_schedule import remove_open_positions
    remove_open_positions(conn)


def beaumont_tar_migration(conn: sqlite3.Connection) -> None:
    """Migration 7: tentative Exxon Beaumont TAR assignments (see app/tar_schedule.py).

    Does nothing on an empty database; init_db applies it after the roster is seeded.
    """
    from .tar_schedule import apply_beaumont_tar
    apply_beaumont_tar(conn)


def bp_rotation_migration(conn: sqlite3.Connection) -> None:
    """Migration 8: BP offshore 2-on / 2-off rotation for Q1 2027 (see app/tar_schedule.py).

    Does nothing on an empty database; init_db applies it after the roster is seeded.
    """
    from .tar_schedule import apply_bp_rotation
    apply_bp_rotation(conn)


def remove_off_ropes_migration(conn: sqlite3.Connection) -> None:
    """Migration 9: remove OFF and ROPES from Eric Scanlin, Yong Ton and Randy Tankersly.

    Chris asked (Dec 28, 2026) to remove OFF and ROPES from the three technicians who have them.
    * Clears the offshore and ropes flags, which show as OFF and ROPES under the name.
    * Removes their Offshore/BOSIET and Ropes/SPRAT certification rows.
    * Method lists, other certifications, assignments, other technicians, users and passwords
      are not changed. Runs once, so a later manual change is kept.
    """
    names = ("Eric Scanlin", "Yong Ton", "Randy Tankersly")
    for name in names:
        row = conn.execute("SELECT id, offshore, ropes FROM technicians WHERE name = ? COLLATE NOCASE", (name,)).fetchone()
        if row is None:
            continue
        conn.execute("UPDATE technicians SET offshore=0, ropes=0, updated_at=? WHERE id=?", (now_iso(), row["id"]))
        n = conn.execute(
            "DELETE FROM certifications WHERE technician_id=? AND cert_type IN ('Offshore/BOSIET', 'Ropes/SPRAT')",
            (row["id"],),
        ).rowcount
        log.info("Migration 9: removed OFF and ROPES from %s (%d certification row(s))", name, n)


def capital_project_migration(conn: sqlite3.Connection) -> None:
    """Migration 10: add Capital Project, and Giang Nguyen's FMC and Muller weeks, once."""
    from .capital_project import apply_capital_project
    from .fmc_muller import apply_fmc_muller
    apply_capital_project(conn)
    apply_fmc_muller(conn)


def vertex_ta_migration(conn: sqlite3.Connection) -> None:
    """Migration 11: add Raafat Ghattas's Vertex TA once."""
    from .vertex_ta import apply_vertex_ta
    apply_vertex_ta(conn)


DATA_MIGRATIONS = [
    apply_cert_corrections,
    apply_tar_migration,
    remove_other_department_migration,
    remove_open_positions_migration,
    beaumont_tar_migration,
    bp_rotation_migration,
    remove_off_ropes_migration,
    capital_project_migration,
    vertex_ta_migration,
]


def row_to_dict(row: sqlite3.Row | None) -> dict | None:
    if row is None:
        return None
    d = dict(row)
    if "methods" in d and isinstance(d["methods"], str):
        try:
            d["methods"] = json.loads(d["methods"])
        except ValueError:
            d["methods"] = [m for m in d["methods"].split("/") if m]
    for k in ("offshore", "ropes", "equipment_comm_sent", "equipment_list_confirmed", "active"):
        if k in d and d[k] is not None:
            d[k] = bool(d[k])
    return d


def audit(conn, username: str, action: str, entity: str, entity_id=None, detail: str = ""):
    conn.execute(
        "INSERT INTO audit_log (at, username, action, entity, entity_id, detail) VALUES (?,?,?,?,?,?)",
        (now_iso(), username or "", action, entity, entity_id, detail[:2000]),
    )


def seed_roster(conn: sqlite3.Connection) -> int:
    if conn.execute("SELECT COUNT(*) FROM technicians").fetchone()[0]:
        return 0
    ts = now_iso()
    for order, t in enumerate(ROSTER, start=1):
        cur = conn.execute(
            """INSERT INTO technicians (name, job_class, secondary_job_class, methods, offshore, ropes,
                   notes, sort_order, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (t["name"], t["job_class"], t["secondary_job_class"], json.dumps(t["methods"]),
             int(t["offshore"]), int(t["ropes"]), t.get("notes", ""), order, ts, ts),
        )
        tech_id = cur.lastrowid
        for ctype in list(t["methods"]) + list(t["certs"]):
            conn.execute(
                """INSERT INTO certifications (technician_id, cert_type, training_status, notes, source,
                       created_at, updated_at) VALUES (?,?,?,?,?,?,?)""",
                (tech_id, ctype, "On File - Verify Dates",
                 "Seeded from roster - add cert number, issue and expiration dates.", "seed", ts, ts),
            )
    log.info("Seeded %d technicians", len(ROSTER))
    return len(ROSTER)


def _upsert_seed_user(conn, settings, username, password, role):
    from .auth import hash_password  # local import avoids a cycle
    existing = conn.execute("SELECT id FROM users WHERE username = ?", (username,)).fetchone()
    ts = now_iso()
    if existing:
        if settings.reset_seed_passwords:
            conn.execute(
                "UPDATE users SET password_hash=?, role=?, active=1, session_version=session_version+1, updated_at=? WHERE id=?",
                (hash_password(password, settings.pbkdf2_iterations), role, ts, existing["id"]),
            )
            log.warning("RESET_SEED_PASSWORDS: password for %r reset from environment.", username)
        return
    conn.execute(
        "INSERT INTO users (username, display_name, password_hash, role, created_at, updated_at) VALUES (?,?,?,?,?,?)",
        (username, username, hash_password(password, settings.pbkdf2_iterations), role, ts, ts),
    )
    log.info("Created %s account %r from environment.", role, username)


def seed_users(conn: sqlite3.Connection, settings) -> None:
    if settings.admin_username and settings.admin_password:
        _upsert_seed_user(conn, settings, settings.admin_username, settings.admin_password, "admin")
    if settings.viewer_username and settings.viewer_password:
        _upsert_seed_user(conn, settings, settings.viewer_username, settings.viewer_password, "viewer")

    has_admin = conn.execute("SELECT COUNT(*) FROM users WHERE role='admin' AND active=1").fetchone()[0]
    if has_admin:
        return
    if settings.is_dev:
        _upsert_seed_user(conn, settings, "admin", "admin-dev-password", "admin")
        log.warning("DEV MODE: created admin / admin-dev-password. Never use this in production.")
    else:
        pw = secrets.token_urlsafe(14)
        _upsert_seed_user(conn, settings, settings.admin_username or "admin", pw, "admin")
        log.warning("=" * 70)
        log.warning("No ADMIN_USERNAME/ADMIN_PASSWORD set. Generated a one-time admin login:")
        log.warning("  username: %s   password: %s", settings.admin_username or "admin", pw)
        log.warning("Log in, then change it (or set ADMIN_PASSWORD + RESET_SEED_PASSWORDS=1).")
        log.warning("=" * 70)


def init_db(settings) -> None:
    Path(settings.db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = connect(settings.db_path)
    try:
        conn.execute("PRAGMA journal_mode = WAL")
        migrate(conn)
        seed_roster(conn)
        from .tar_schedule import apply_tar_schedule
        apply_tar_schedule(conn)  # idempotent; covers fresh installs where migration 4 saw an empty DB
        from .tar_schedule import apply_beaumont_tar
        apply_beaumont_tar(conn)  # idempotent; covers fresh installs where migration 7 saw an empty DB
        from .tar_schedule import apply_bp_rotation
        apply_bp_rotation(conn)  # idempotent; covers fresh installs where migration 8 saw an empty DB
        from .capital_project import apply_capital_project
        apply_capital_project(conn)  # idempotent; covers fresh installs where migration 10 saw an empty DB
        from .fmc_muller import apply_fmc_muller
        apply_fmc_muller(conn)  # idempotent; covers fresh installs where migration 10 saw an empty DB
        from .vertex_ta import apply_vertex_ta
        apply_vertex_ta(conn)  # idempotent; covers fresh installs where migration 11 saw an empty DB
        seed_users(conn, settings)
        conn.commit()
    finally:
        conn.close()
