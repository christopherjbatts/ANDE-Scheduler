"""Migration 5 removes TAR personnel supplied by other departments, once."""
import json

from app import db
from tests.test_cert_corrections import snapshot

OTHER = ["Garrett Fleming", "James Logan Trent", "Daniel Meadows", "Hiedi Taylor"]
IMPORTED = {
    "Garrett Fleming": ("2027-01-18", "2027-02-20", "PAUT Tech"),
    "James Logan Trent": ("2027-01-18", "2027-02-20", "PAUT Tech"),
    "Daniel Meadows": ("2027-01-18", "2027-01-30", "PAUT Tech; 12 days"),
    "Hiedi Taylor": ("2027-01-18", "2027-03-06", "PAUT Asst"),
}


def _version_4_live_db(path):
    """A database as the live cdc9cb5 release left it: schema version 4, TAR roster loaded."""
    from app.main import create_app
    # Build the current schema, then put back the four people and their imported assignments
    # exactly as migration 4 wrote them, and mark the database as version 4.
    from app.config import Settings
    settings = Settings(env="test", db_path=path, secret_key="test-secret-key",
                        admin_username="chief", admin_password="admin-password-123",
                        viewer_username="field", viewer_password="viewer-password-123",
                        cookie_secure=False, pbkdf2_iterations=1000)
    create_app(settings)
    conn = db.connect(path)
    ts = "2026-12-28T04:19:18+00:00"
    for name in OTHER:
        order = conn.execute("SELECT COALESCE(MAX(sort_order), 0) + 1 FROM technicians").fetchone()[0]
        cur = conn.execute(
            """INSERT INTO technicians (name, job_class, secondary_job_class, methods, offshore, ropes,
                   notes, sort_order, active, created_at, updated_at)
               VALUES (?, '', '', '[]', 0, 0, 'Added from the Q1 2027 TAR roster.', ?, 1, ?, ?)""",
            (name, order, ts, ts),
        )
        start, end, notes = IMPORTED[name]
        conn.execute(
            """INSERT INTO assignments (technician_id, client, location, start_date, end_date, shift, method, notes,
                   source, created_by, updated_by, created_at, updated_at)
               VALUES (?, 'CITGO', 'Lake Charles', ?, ?, '', 'PAUT', ?, 'tar-q1-2027', 'system', 'system', ?, ?)""",
            (cur.lastrowid, start, end, notes, ts, ts),
        )
    conn.execute("UPDATE schema_version SET version = 4")
    conn.commit()
    conn.close()
    return settings


def test_live_version_4_database_loses_other_department_people_once(settings):
    path = settings.db_path
    _version_4_live_db(path)
    before = snapshot(path)
    assert before["version"] == 4
    for name in OTHER:
        assert name in before["techs"]
    kept_assignments = [a for a in before["assignments"]
                        if a["technician_id"] not in {before["techs"][n]["id"] for n in OTHER}]

    from app.main import create_app
    create_app(settings)
    after = snapshot(path)
    assert after["version"] == 5
    for name in OTHER:
        assert name not in after["techs"]
    assert after["assignments"] == kept_assignments
    names = set(after["techs"])
    for name in ("Christopher Roy", "Christopher Ennis", "Kai Greenwood",
                 "OPEN, PAUT Asst 1", "OPEN, PAUT Asst 2", "OPEN, PAUT Tech"):
        assert name in names
    assert not any("walton" in n.lower() for n in names)
    assert after["users"] == before["users"]
    roy = after["techs"]["Christopher Roy"]
    assert json.loads(roy["methods"]) == ["UTSW", "AUTC", "PAUT"]

    create_app(settings)  # restart does not bring them back
    again = snapshot(path)
    assert again["techs"] == after["techs"]
    assert again["assignments"] == after["assignments"]
    assert again["users"] == after["users"]


def test_other_data_on_removed_person_is_preserved_and_person_is_hidden(settings):
    path = settings.db_path
    _version_4_live_db(path)
    conn = db.connect(path)
    tid = conn.execute("SELECT id FROM technicians WHERE name='Daniel Meadows'").fetchone()[0]
    ts = "2026-12-28T05:00:00+00:00"
    conn.execute(
        """INSERT INTO assignments (technician_id, client, location, start_date, end_date, source,
               created_at, updated_at) VALUES (?, 'Shell', 'Deer Park', '2027-04-05', '2027-04-09', 'manual', ?, ?)""",
        (tid, ts, ts),
    )
    conn.execute(
        """INSERT INTO certifications (technician_id, cert_type, source, created_at, updated_at)
           VALUES (?, 'TWIC', 'manual', ?, ?)""",
        (tid, ts, ts),
    )
    conn.commit()
    conn.close()

    from app.main import create_app
    create_app(settings)
    conn = db.connect(path)
    row = conn.execute("SELECT id, active FROM technicians WHERE name='Daniel Meadows'").fetchone()
    assert row is not None and row["active"] == 0
    left = [dict(r) for r in conn.execute("SELECT client, source FROM assignments WHERE technician_id=?", (tid,))]
    assert left == [{"client": "Shell", "source": "manual"}]
    assert conn.execute("SELECT cert_type FROM certifications WHERE technician_id=?", (tid,)).fetchone()[0] == "TWIC"
    for name in ("Garrett Fleming", "James Logan Trent", "Hiedi Taylor"):
        assert conn.execute("SELECT 1 FROM technicians WHERE name=?", (name,)).fetchone() is None
    conn.close()

    from tests.conftest import make_client
    app = create_app(settings)
    client = make_client(app, "chief", "admin-password-123")
    visible = [t["name"] for t in client.get("/api/technicians").json()]
    assert "Daniel Meadows" not in visible
    assert not any(n in visible for n in OTHER)
