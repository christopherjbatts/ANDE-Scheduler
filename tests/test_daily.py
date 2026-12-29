"""Daily assignments: single days, day ranges, per-day edits of weekly assignments, and migration."""
import sqlite3

from app import db
from tests.conftest import make_client
from tests.test_app import new_assignment, tech_id


def spans(client, tid):
    rows = [a for a in client.get("/api/assignments").json() if a["technician_id"] == tid and a["source"] not in ("bp-offshore-rotation-q1-2027", "capital-project-2026-12", "fmc-muller-giang-2026-12")]
    return sorted((a["start_date"], a["end_date"], a["client"]) for a in rows)


def on_day(client, tid, day):
    return sorted(a["client"] for a in client.get(f"/api/assignments?start={day}&end={day}").json()
                  if a["technician_id"] == tid)


def payload(a, **kw):
    d = {k: a[k] for k in ("technician_id", "client", "location", "start_date", "end_date", "shift", "crew_size",
                           "method", "notes")}
    d.update(kw)
    return d


# ---------------------------------------------------------------- daily creation
def test_single_day_and_different_days_same_week(admin):
    tid = tech_id(admin, "Eric Hallberg")
    # Week of Mon 2026-03-02: Mon Shell, Tue Linde, Wed-Thu BASF, Fri PIC
    for start, end, c in [("2026-03-02", "2026-03-02", "Shell"), ("2026-03-03", "2026-03-03", "Linde"),
                          ("2026-03-04", "2026-03-05", "BASF"), ("2026-03-06", "2026-03-06", "PIC")]:
        r = new_assignment(admin, tid, start, end, c)
        assert r.status_code == 201, r.text
        assert r.json()["conflicts"] == []          # different days -> no double booking
    assert on_day(admin, tid, "2026-03-02") == ["Shell"]
    assert on_day(admin, tid, "2026-03-03") == ["Linde"]
    assert on_day(admin, tid, "2026-03-04") == ["BASF"]
    assert on_day(admin, tid, "2026-03-05") == ["BASF"]
    assert on_day(admin, tid, "2026-03-06") == ["PIC"]
    assert on_day(admin, tid, "2026-03-07") == []
    assert admin.get("/api/conflicts").json() == []


def test_same_day_double_booking_flagged(admin):
    tid = tech_id(admin, "Justin Cosio")
    new_assignment(admin, tid, "2026-03-10", "2026-03-10", "Shell")
    r = new_assignment(admin, tid, "2026-03-10", "2026-03-10", "Linde")
    assert [c["client"] for c in r.json()["conflicts"]] == ["Shell"]


def test_daily_assignment_editable_and_viewer_read_only(admin, viewer, lead):
    tid = tech_id(admin, "Giang Nguyen")
    a = new_assignment(lead, tid, "2026-03-16", "2026-03-16", "Shell").json()["assignment"]
    r = lead.put(f"/api/assignments/{a['id']}", json=payload(a, end_date="2026-03-18", client="BASF"))
    assert r.status_code == 200 and r.json()["assignment"]["end_date"] == "2026-03-18"
    assert viewer.get("/api/assignments").status_code == 200
    assert new_assignment(viewer, tid, "2026-03-17", "2026-03-17").status_code == 403
    assert viewer.post(f"/api/assignments/{a['id']}/day", json={"day": "2026-03-17", "action": "clear"}).status_code == 403


# ---------------------------------------------------------------- per-day edits of weekly assignments
def test_replace_middle_day_of_weekly_assignment(admin):
    tid = tech_id(admin, "Michael Walker")
    a = new_assignment(admin, tid, "2026-02-02", "2026-02-08", "Shell").json()["assignment"]   # Mon-Sun
    r = admin.post(f"/api/assignments/{a['id']}/day",
                   json={"day": "2026-02-04", "action": "replace",
                         "assignment": payload(a, client="Linde", start_date="2026-02-04", end_date="2026-02-04")})
    assert r.status_code == 200, r.text
    assert r.json()["conflicts"] == []            # the original is not reported as conflicting with itself
    assert [x for x in spans(admin, tid) if x[2] not in ("Valero", "Exxon/XOM")] == [("2026-02-02", "2026-02-03", "Shell"), ("2026-02-04", "2026-02-04", "Linde"),
                                 ("2026-02-05", "2026-02-08", "Shell")]
    assert on_day(admin, tid, "2026-02-04") == ["Linde"]
    assert admin.get("/api/conflicts").json() == []
    kept = admin.get(f"/api/assignments/{a['id']}").json()
    assert kept["notes"] == "test" and kept["shift"] == "Days"   # other fields preserved on the kept pieces


def test_replace_first_and_last_day(admin):
    tid = tech_id(admin, "Nabil Ward")
    a = new_assignment(admin, tid, "2026-02-09", "2026-02-13", "Shell").json()["assignment"]
    admin.post(f"/api/assignments/{a['id']}/day", json={"day": "2026-02-09", "action": "replace",
                                                        "assignment": payload(a, client="PIC")})
    assert spans(admin, tid) == [("2026-02-09", "2026-02-09", "PIC"), ("2026-02-10", "2026-02-13", "Shell")]
    admin.post(f"/api/assignments/{a['id']}/day", json={"day": "2026-02-13", "action": "replace",
                                                        "assignment": payload(a, client="BASF")})
    assert spans(admin, tid) == [("2026-02-09", "2026-02-09", "PIC"), ("2026-02-10", "2026-02-12", "Shell"),
                                 ("2026-02-13", "2026-02-13", "BASF")]


def test_replace_single_day_updates_in_place(admin):
    tid = tech_id(admin, "Randy Tankersly")
    a = new_assignment(admin, tid, "2026-02-17", "2026-02-17", "Shell").json()["assignment"]
    r = admin.post(f"/api/assignments/{a['id']}/day", json={"day": "2026-02-17", "action": "replace",
                                                            "assignment": payload(a, client="Linde")})
    assert r.json()["assignment"]["id"] == a["id"]
    assert spans(admin, tid) == [("2026-02-17", "2026-02-17", "Linde")]


def test_clear_days(admin):
    tid = tech_id(admin, "Eric Scanlin")
    a = new_assignment(admin, tid, "2026-02-23", "2026-02-27", "Shell").json()["assignment"]
    assert admin.post(f"/api/assignments/{a['id']}/day", json={"day": "2026-02-25", "action": "clear"}).status_code == 200
    assert spans(admin, tid) == [("2026-02-23", "2026-02-24", "Shell"), ("2026-02-26", "2026-02-27", "Shell")]
    assert admin.post(f"/api/assignments/{a['id']}/day", json={"day": "2026-02-23", "action": "clear"}).status_code == 200
    assert spans(admin, tid) == [("2026-02-24", "2026-02-24", "Shell"), ("2026-02-26", "2026-02-27", "Shell")]
    # clearing the only day removes that piece
    assert admin.post(f"/api/assignments/{a['id']}/day", json={"day": "2026-02-24", "action": "clear"}).status_code == 200
    assert spans(admin, tid) == [("2026-02-26", "2026-02-27", "Shell")]


def test_day_edit_validation(admin):
    tid = tech_id(admin, "Marko Alekszity")
    a = new_assignment(admin, tid, "2026-04-06", "2026-04-08", "Shell").json()["assignment"]
    assert admin.post(f"/api/assignments/{a['id']}/day", json={"day": "2026-04-09", "action": "clear"}).status_code == 400
    assert admin.post(f"/api/assignments/{a['id']}/day", json={"day": "2026-04-07", "action": "replace"}).status_code == 422
    assert admin.post(f"/api/assignments/{a['id']}/day", json={"day": "2026-04-07", "action": "nope"}).status_code == 422
    assert admin.post("/api/assignments/99999/day", json={"day": "2026-04-07", "action": "clear"}).status_code == 404
    assert spans(admin, tid) == [("2026-04-06", "2026-04-08", "Shell")]


def test_day_replace_to_other_technician_and_block_conflicts(settings):
    settings.block_conflicts = True
    from app.main import create_app
    c = make_client(create_app(settings), "chief", "admin-password-123")
    t1 = tech_id(c, "Amine Brittain")
    t2 = tech_id(c, "Marco Rojas")
    a = new_assignment(c, t1, "2026-05-04", "2026-05-08", "Shell").json()["assignment"]
    new_assignment(c, t2, "2026-05-06", "2026-05-06", "Linde")
    # moving Wed to Marco conflicts with Marco's Linde day -> blocked, nothing changed
    r = c.post(f"/api/assignments/{a['id']}/day", json={"day": "2026-05-06", "action": "replace",
                                                       "assignment": payload(a, technician_id=t2)})
    assert r.status_code == 409
    assert spans(c, t1) == [("2026-05-04", "2026-05-08", "Shell")]
    # moving Thu to Marco is fine
    r = c.post(f"/api/assignments/{a['id']}/day", json={"day": "2026-05-07", "action": "replace",
                                                       "assignment": payload(a, technician_id=t2)})
    assert r.status_code == 200, r.text
    assert spans(c, t2) == [("2026-05-06", "2026-05-06", "Linde"), ("2026-05-07", "2026-05-07", "Shell")]
    assert spans(c, t1) == [("2026-05-04", "2026-05-06", "Shell"), ("2026-05-08", "2026-05-08", "Shell")]


def test_daily_assignments_in_exports_and_backup(admin):
    tid = tech_id(admin, "Yong Ton")
    new_assignment(admin, tid, "2026-06-01", "2026-06-01", "Shell")
    new_assignment(admin, tid, "2026-06-03", "2026-06-04", "Linde")
    csv = admin.get("/api/export/assignments.csv").text
    assert "2026-06-01,2026-06-01" in csv and "2026-06-03,2026-06-04" in csv
    assert admin.get("/api/export/schedule.xlsx").status_code == 200
    backup = admin.get("/api/export/backup.json").content
    r = admin.post("/api/admin/restore", files={"file": ("b.json", backup, "application/json")})
    assert r.status_code == 200
    assert spans(admin, tid) == [("2026-06-01", "2026-06-01", "Shell"), ("2026-06-03", "2026-06-04", "Linde")]


# ---------------------------------------------------------------- migration
def _legacy_db(path):
    """Build a database as the previous release left it (schema version 1) with weekly assignments."""
    conn = db.connect(path)
    conn.execute("CREATE TABLE IF NOT EXISTS schema_version (version INTEGER NOT NULL)")
    conn.execute("INSERT INTO schema_version (version) VALUES (0)")
    conn.executescript("BEGIN;" + db.MIGRATIONS[0] + "; UPDATE schema_version SET version = 1; COMMIT;")
    conn.execute("""INSERT INTO technicians (id, name, job_class, created_at, updated_at)
                    VALUES (1, 'Legacy Tech', '435', 'x', 'x')""")
    conn.execute("""INSERT INTO assignments (id, technician_id, client, location, start_date, end_date, shift, notes, source,
                        created_at, updated_at)
                    VALUES (7, 1, 'Shell', 'Deer Park', '2026-01-05', '2026-01-11', 'Days', 'weekly', 'workbook', 'x', 'x'),
                           (8, 1, 'BASF', 'Freeport', '2026-01-12', '2026-01-16', 'Nights', 'weekly', 'manual', 'x', 'x')""")
    conn.commit()
    conn.close()


def test_migration_from_previous_schema_preserves_weekly_assignments(tmp_path):
    path = tmp_path / "legacy.db"
    _legacy_db(path)
    conn = db.connect(path)
    before = [tuple(r) for r in conn.execute("SELECT * FROM assignments ORDER BY id")]
    assert db.migrate(conn) == len(db.MIGRATIONS) + len(db.DATA_MIGRATIONS) >= 3
    conn.commit()
    assert conn.execute("SELECT version FROM schema_version").fetchone()[0] == len(db.MIGRATIONS) + len(db.DATA_MIGRATIONS)
    after = [tuple(r) for r in conn.execute("SELECT * FROM assignments WHERE id < 100 ORDER BY id") if r["source"] not in ("tar-q1-2027", "tar-exxon-beaumont-2027", "bp-offshore-rotation-q1-2027", "capital-project-2026-12", "fmc-muller-giang-2026-12", "vertex-ta-raafat-2027")]
    assert after == before
    idx = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='index'")}
    assert "ix_assign_dates" in idx
    # running again is a no-op
    db.migrate(conn)
    assert [tuple(r) for r in conn.execute("SELECT * FROM assignments ORDER BY id") if r["source"] not in ("tar-q1-2027", "tar-exxon-beaumont-2027", "bp-offshore-rotation-q1-2027", "capital-project-2026-12", "fmc-muller-giang-2026-12", "vertex-ta-raafat-2027")] == before
    conn.close()


def test_app_start_migrates_legacy_db_and_weekly_stays_editable(settings):
    _legacy_db(settings.db_path)
    from app.main import create_app
    c = make_client(create_app(settings), "chief", "admin-password-123")
    rows = c.get("/api/assignments").json()
    rows = [r for r in rows if r["source"] not in ("tar-q1-2027", "tar-exxon-beaumont-2027", "bp-offshore-rotation-q1-2027", "capital-project-2026-12", "fmc-muller-giang-2026-12", "vertex-ta-raafat-2027")]
    assert [(r["id"], r["client"], r["start_date"], r["end_date"]) for r in rows] == [
        (7, "Shell", "2026-01-05", "2026-01-11"), (8, "BASF", "2026-01-12", "2026-01-16")]
    # shows on each day of its week in day queries
    assert [r["client"] for r in c.get("/api/assignments?start=2026-01-07&end=2026-01-07").json()] == ["Shell"]
    # weekly assignment still editable as a whole
    a = c.get("/api/assignments/7").json()
    r = c.put("/api/assignments/7", json=payload(a, end_date="2026-01-09"))
    assert r.status_code == 200 and r.json()["assignment"]["end_date"] == "2026-01-09"
    # and editable for a single day
    r = c.post("/api/assignments/8/day", json={"day": "2026-01-14", "action": "replace",
                                               "assignment": payload(a, client="PIC", technician_id=1)})
    assert r.status_code == 200, r.text
    got = sorted((x["start_date"], x["end_date"], x["client"]) for x in c.get("/api/assignments").json() if x["source"] not in ("tar-q1-2027", "tar-exxon-beaumont-2027", "bp-offshore-rotation-q1-2027", "capital-project-2026-12", "fmc-muller-giang-2026-12", "vertex-ta-raafat-2027"))
    assert got == [("2026-01-05", "2026-01-09", "Shell"), ("2026-01-12", "2026-01-13", "BASF"),
                   ("2026-01-14", "2026-01-14", "PIC"), ("2026-01-15", "2026-01-16", "BASF")]
    raw = sqlite3.connect(settings.db_path)
    assert raw.execute("SELECT version FROM schema_version").fetchone()[0] == len(db.MIGRATIONS) + len(db.DATA_MIGRATIONS)
    raw.close()
