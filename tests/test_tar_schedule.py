"""Q1 2027 TAR season roster and assignments."""
import json
from app import db
from tests.test_cert_corrections import deployed_version_db, snapshot

EXPECTED = {
    ("Eric Hallberg", "Valero", "Port Arthur", "2026-12-14", "2026-12-18"),
    ("Eric Hallberg", "Valero", "Port Arthur", "2026-12-28", "2027-01-08"),
    ("Michael Walker", "Valero", "Port Arthur", "2027-01-11", "2027-01-29"),
    ("Eric Hallberg", "Exxon/XOM", "Baytown", "2027-01-18", "2027-02-14"),
    ("Raafat Ghattas", "Exxon/XOM", "Baytown", "2027-01-18", "2027-02-14"),
    ("Garrett Fleming", "CITGO", "Lake Charles", "2027-01-18", "2027-02-20"),
    ("OPEN, PAUT Asst 1", "CITGO", "Lake Charles", "2027-01-18", "2027-02-20"),
    ("James Logan Trent", "CITGO", "Lake Charles", "2027-01-18", "2027-02-20"),
    ("OPEN, PAUT Asst 2", "CITGO", "Lake Charles", "2027-01-18", "2027-02-20"),
    ("Daniel Meadows", "CITGO", "Lake Charles", "2027-01-18", "2027-01-30"),
    ("Justin Cosio", "CITGO", "Lake Charles", "2027-01-18", "2027-03-06"),
    ("Kai Greenwood", "CITGO", "Lake Charles", "2027-01-18", "2027-03-06"),
    ("Christopher Roy", "CITGO", "Lake Charles", "2027-01-18", "2027-03-06"),
    ("Hiedi Taylor", "CITGO", "Lake Charles", "2027-01-18", "2027-03-06"),
    ("OPEN, PAUT Tech", "CITGO", "Lake Charles", "2027-01-18", "2027-02-15"),
    ("Christopher Ennis", "CITGO", "Lake Charles", "2027-01-18", "2027-02-09"),
}


def db_tar_rows(path):
    conn = db.connect(path)
    names = {r["id"]: r["name"] for r in conn.execute("SELECT id, name FROM technicians")}
    rows = [dict(r) for r in conn.execute("SELECT * FROM assignments WHERE source='tar-q1-2027'")]
    conn.close()
    return rows, names


def tar_rows(client):
    names = {t["id"]: t["name"] for t in client.get("/api/technicians?include_inactive=true").json()}
    return [a for a in client.get("/api/assignments").json() if a["source"] == "tar-q1-2027"], names


def test_fresh_install_has_tar_schedule(admin):
    rows, names = tar_rows(admin)
    got = {(names[a["technician_id"]], a["client"], a["location"], a["start_date"], a["end_date"]) for a in rows}
    assert got == EXPECTED and len(rows) == 16
    by = {(names[a["technician_id"]], a["start_date"]): a for a in rows}
    assert by[("Eric Hallberg", "2027-01-18")]["shift"] == "Days"
    assert by[("Raafat Ghattas", "2027-01-18")]["shift"] == "Nights"
    assert by[("Justin Cosio", "2027-01-18")]["shift"] == "Days"
    assert "Pre-Down" in by[("Eric Hallberg", "2026-12-14")]["notes"]
    assert "TAR" in by[("Michael Walker", "2027-01-11")]["notes"]
    assert "12 days" in by[("Daniel Meadows", "2027-01-18")]["notes"]
    techs = admin.get("/api/technicians").json()
    tnames = [t["name"] for t in techs]
    assert not any("walton" in n.lower() for n in tnames)
    assert "Kia Greenwood" not in tnames and "Kai Greenwood" in tnames
    assert "Christopher Ennis" in tnames
    for n in ("Garrett Fleming", "James Logan Trent", "Daniel Meadows", "Hiedi Taylor"):
        t = next(t for t in techs if t["name"] == n)
        assert t["job_class"] == "" and t["methods"] == [] and t["certifications"] == []
    roy = next(t for t in techs if t["name"] == "Christopher Roy")
    assert roy["job_class"] == "" and roy["methods"] == ["UTSW", "AUTC", "PAUT"]
    assert sorted(c["cert_type"] for c in roy["certifications"]) == ["AUTC", "PAUT", "UTSW"]
    assert next(t for t in techs if t["name"] == "James Logan Trent")["display_name"] == "Trent, James Logan"
    assert next(t for t in techs if t["name"] == "Kai Greenwood")["display_name"] == "Greenwood, Kai"
    assert next(t for t in techs if t["name"] == "Kai Greenwood")["methods"] == ["AUTC Asst."]
    assert "20 days" in by[("Christopher Ennis", "2027-01-18")]["notes"]
    assert "25 days" in by[("OPEN, PAUT Tech", "2027-01-18")]["notes"]
    assert next(t for t in techs if t["name"] == "Christopher Roy")["display_name"] == "Roy, Christopher"
    assert sum(1 for n in tnames if "roy" in n.lower()) == 1
    assert "Chris Roy" not in tnames
    # calendar covers March 2027 and the rest of 2027
    weeks = admin.get("/api/meta").json()["weeks"]
    assert weeks[-1]["end"] >= "2027-12-31"


def test_restart_does_not_duplicate_or_restore_deleted(admin, settings):
    from app.main import create_app
    from tests.conftest import make_client
    rows, _ = tar_rows(admin)
    admin.delete(f"/api/assignments/{rows[0]['id']}")
    c = make_client(create_app(settings), "chief", "admin-password-123")
    again, _ = tar_rows(c)
    assert len(again) == len(rows) - 1
    assert len(c.get("/api/technicians").json()) == 24


def _live_like_db(path, kia_name="Kia Greenwood"):
    deployed_version_db(path)
    conn = db.connect(path)
    ts = "2026-12-20T00:00:00+00:00"
    tid = conn.execute("SELECT id FROM technicians WHERE name='Eric Hallberg'").fetchone()[0]
    conn.execute("""INSERT INTO assignments (technician_id, client, location, start_date, end_date, source, created_at, updated_at)
                    VALUES (?, 'Shell', 'Deer Park', '2026-12-14', '2026-12-16', 'manual', ?, ?)""", (tid, ts, ts))
    # simulate the undeployed roster additions already applied, with the old spelling
    for name, methods in (("Christopher Ennis", '["UTSW", "AUTC", "PAUT"]'), (kia_name, '["AUTC Asst."]')):
        conn.execute("INSERT INTO technicians (name, job_class, methods, sort_order, created_at, updated_at) VALUES (?, '', ?, 30, ?, ?)",
                     (name, methods, ts, ts))
    conn.commit()
    conn.close()


def test_existing_database_gets_tar_schedule_once_and_renames_kia(settings):
    path = settings.db_path
    _live_like_db(path)
    before = snapshot(path)
    kia_id = before["techs"]["Kia Greenwood"]["id"]
    from app.main import create_app
    from tests.conftest import make_client
    create_app(settings)
    after = snapshot(path)
    assert after["version"] == 4
    assert "Kia Greenwood" not in after["techs"]
    assert after["techs"]["Kai Greenwood"]["id"] == kia_id
    assert [a for a in after["assignments"] if a["source"] != "tar-q1-2027"] == before["assignments"]
    rows, names = db_tar_rows(path)
    got = {(names[a["technician_id"]], a["client"], a["location"], a["start_date"], a["end_date"]) for a in rows}
    assert got == EXPECTED
    for name, t in before["techs"].items():
        if name != "Kia Greenwood":
            assert after["techs"][name]["id"] == t["id"]
    create_app(settings)
    assert len(db_tar_rows(path)[0]) == 16
    assert len(snapshot(path)["techs"]) == len(after["techs"])


def test_existing_database_already_at_version_3_with_kia(settings):
    path = settings.db_path
    _live_like_db(path)
    conn = db.connect(path)
    db.MIGRATIONS  # noqa
    # bring to version 3 using migration 3 only
    from app.db import apply_cert_corrections
    conn.execute("BEGIN")
    apply_cert_corrections(conn)
    conn.execute("UPDATE schema_version SET version = 3")
    conn.execute("COMMIT")
    conn.close()
    before = snapshot(path)
    from app.main import create_app
    from tests.conftest import make_client
    create_app(settings)
    after = snapshot(path)
    assert after["version"] == 4
    assert "Kai Greenwood" in after["techs"] and "Kia Greenwood" not in after["techs"]
    assert len(db_tar_rows(path)[0]) == 16
    assert [a for a in after["assignments"] if a["source"] != "tar-q1-2027"] == before["assignments"]


def test_existing_chris_roy_is_renamed_not_duplicated(settings):
    path = settings.db_path
    _live_like_db(path)
    conn = db.connect(path)
    conn.execute("INSERT INTO technicians (name, job_class, methods, sort_order, created_at, updated_at)"
                 " VALUES ('Chris Roy', '', '[]', 40, 'x', 'x')")
    conn.commit()
    conn.close()
    from app.main import create_app
    create_app(settings)
    snap = snapshot(path)
    roy = [n for n in snap["techs"] if "roy" in n.lower()]
    assert roy == ["Christopher Roy"]
    rows, names = db_tar_rows(path)
    roy_rows = [a for a in rows if names[a["technician_id"]] == "Christopher Roy"]
    assert [(a["start_date"], a["end_date"]) for a in roy_rows] == [("2027-01-18", "2027-03-06")]


def test_existing_database_gets_christopher_roy_certs(settings):
    path = settings.db_path
    _live_like_db(path)
    from app.main import create_app
    create_app(settings)
    conn = db.connect(path)
    row = conn.execute("SELECT id, methods, job_class FROM technicians WHERE name='Christopher Roy'").fetchone()
    assert json.loads(row["methods"]) == ["UTSW", "AUTC", "PAUT"] and row["job_class"] == ""
    certs = sorted(r[0] for r in conn.execute("SELECT cert_type FROM certifications WHERE technician_id=?", (row["id"],)))
    assert certs == ["AUTC", "PAUT", "UTSW"]
    assert conn.execute("SELECT COUNT(*) FROM technicians WHERE name LIKE '%Roy%'").fetchone()[0] == 1
    conn.close()
