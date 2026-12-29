"""Migration 6 removes the three OPEN positions and their imported assignments, once."""
from app import db
from tests.test_cert_corrections import snapshot

OPEN = {
    "OPEN, PAUT Asst 1": ("2027-01-18", "2027-02-20", "PAUT Asst; OPEN position"),
    "OPEN, PAUT Asst 2": ("2027-01-18", "2027-02-20", "PAUT Asst; OPEN position"),
    "OPEN, PAUT Tech": ("2027-01-18", "2027-02-15", "PAUT Tech; OPEN position; Late Jan/Early Feb; 25 days"),
}
NOTE = "Unfilled position from the Q1 2027 TAR roster (CITGO Lake Charles, PAUT Asst)."


def _version_5_live_db(path):
    """A database as the live f715428 release left it: schema version 5, OPEN rows present."""
    from app.main import create_app
    from app.config import Settings
    settings = Settings(env="test", db_path=path, secret_key="test-secret-key",
                        admin_username="chief", admin_password="admin-password-123",
                        viewer_username="field", viewer_password="viewer-password-123",
                        cookie_secure=False, pbkdf2_iterations=1000)
    create_app(settings)
    conn = db.connect(path)
    ts = "2026-12-28T04:19:18+00:00"
    for name, (start, end, notes) in OPEN.items():
        order = conn.execute("SELECT COALESCE(MAX(sort_order), 0) + 1 FROM technicians").fetchone()[0]
        cur = conn.execute(
            """INSERT INTO technicians (name, job_class, secondary_job_class, methods, offshore, ropes,
                   notes, sort_order, active, created_at, updated_at)
               VALUES (?, '', '', '[]', 0, 0, ?, ?, 1, ?, ?)""",
            (name, NOTE, order, ts, ts),
        )
        conn.execute(
            """INSERT INTO assignments (technician_id, client, location, start_date, end_date, shift, method, notes,
                   source, created_by, updated_by, created_at, updated_at)
               VALUES (?, 'CITGO', 'Lake Charles', ?, ?, '', 'PAUT', ?, 'tar-q1-2027', 'system', 'system', ?, ?)""",
            (cur.lastrowid, start, end, notes, ts, ts),
        )
    conn.execute("UPDATE schema_version SET version = 5")
    conn.commit()
    conn.close()
    return settings


def test_fresh_install_has_no_open_positions(admin):
    names = [t["name"] for t in admin.get("/api/technicians?include_inactive=true").json()]
    assert len(names) == 17
    assert not any(n.startswith("OPEN") for n in names)
    assert "Christopher Roy" in names and "Christopher Ennis" in names and "Kai Greenwood" in names
    assert not any("walton" in n.lower() for n in names)


def test_live_version_5_database_loses_open_positions_once(settings):
    path = settings.db_path
    _version_5_live_db(path)
    before = snapshot(path)
    assert before["version"] == 5
    open_ids = {before["techs"][n]["id"] for n in OPEN}
    kept = [a for a in before["assignments"] if a["technician_id"] not in open_ids]
    assert len(before["assignments"]) == len(kept) + 3

    from app.main import create_app
    create_app(settings)
    after = snapshot(path)
    assert after["version"] == 10
    for name in OPEN:
        assert name not in after["techs"]
    assert after["assignments"] == kept
    assert len(after["techs"]) == 17
    for name, t in before["techs"].items():
        if name not in OPEN:
            assert after["techs"][name] == t
    assert after["users"] == before["users"]
    assert after["certs"] == before["certs"]

    create_app(settings)
    again = snapshot(path)
    assert again["techs"] == after["techs"]
    assert again["assignments"] == after["assignments"]
    assert again["users"] == after["users"]


def test_other_data_on_open_position_is_kept_and_row_hidden(settings):
    path = settings.db_path
    _version_5_live_db(path)
    conn = db.connect(path)
    tid = conn.execute("SELECT id FROM technicians WHERE name='OPEN, PAUT Tech'").fetchone()[0]
    ts = "2026-12-28T05:00:00+00:00"
    conn.execute(
        """INSERT INTO assignments (technician_id, client, location, start_date, end_date, source,
               created_at, updated_at) VALUES (?, 'Shell', 'Deer Park', '2027-04-05', '2027-04-09', 'manual', ?, ?)""",
        (tid, ts, ts),
    )
    conn.commit()
    conn.close()
    from app.main import create_app
    create_app(settings)
    conn = db.connect(path)
    row = conn.execute("SELECT active FROM technicians WHERE name='OPEN, PAUT Tech'").fetchone()
    assert row is not None and row["active"] == 0
    left = [dict(r) for r in conn.execute("SELECT client, source FROM assignments WHERE technician_id=?", (tid,))]
    assert left == [{"client": "Shell", "source": "manual"}]
    for name in ("OPEN, PAUT Asst 1", "OPEN, PAUT Asst 2"):
        assert conn.execute("SELECT 1 FROM technicians WHERE name=?", (name,)).fetchone() is None
    conn.close()
