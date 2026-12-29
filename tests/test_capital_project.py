"""Migration 10 adds the Capital Project for Marco Rojas and Randy Tankersly."""
from app import db
from app.capital_project import SOURCE, apply_capital_project
from tests.test_app import new_assignment, tech_id
from tests.test_cert_corrections import snapshot


def test_fresh_install_seeds_capital_project(admin):
    rows = [a for a in admin.get("/api/assignments").json() if a["source"] == SOURCE]
    assert sorted(a["technician_name"] for a in rows) == ["Marco Rojas", "Randy Tankersly"]
    for a in rows:
        assert (a["client"], a["start_date"], a["end_date"]) == ("Capital Project", "2026-12-01", "2027-12-31")
        assert a["notes"] == "6x12 (6 days/week, 12-hr shifts)"
    for day, count in [("2026-11-30", 0), ("2026-12-01", 2), ("2026-12-28", 2), ("2027-12-31", 2), ("2028-01-01", 0)]:
        got = admin.get(f"/api/assignments?start={day}&end={day}&client=Capital Project").json()
        assert len(got) == count
    colors = {c["name"]: c["color"] for c in admin.get("/api/meta").json()["clients"]}
    assert list(colors.values()).count(colors["Capital Project"]) == 1
    assert admin.get("/api/conflicts").json() == []


def test_upgrade_from_version_9_preserves_data_and_runs_once(settings, caplog):
    from app.main import create_app
    from tests.conftest import make_client
    c = make_client(create_app(settings), "chief", "admin-password-123")
    marco = tech_id(c, "Marco Rojas")
    assert new_assignment(c, marco, "2027-01-04", "2027-01-08", "Shell").status_code == 201
    conn = db.connect(settings.db_path)
    conn.execute("DELETE FROM assignments WHERE source IN (?, 'fmc-muller-giang-2026-12')", (SOURCE,))
    conn.execute("DELETE FROM data_loads WHERE name IN (?, 'fmc-muller-giang-2026-12')", (SOURCE,))
    conn.execute("UPDATE schema_version SET version=9")
    conn.commit()
    conn.close()
    before = snapshot(settings.db_path)

    caplog.set_level("INFO", logger="ande.db")
    create_app(settings)
    after = snapshot(settings.db_path)
    assert after["version"] == 11
    assert [a for a in after["assignments"] if a["source"] not in (SOURCE, "fmc-muller-giang-2026-12")] == before["assignments"]
    for key in ("users", "techs", "certs"):
        assert after[key] == before[key]
    added = [a for a in after["assignments"] if a["source"] == SOURCE]
    assert len(added) == 2 and all(a["end_date"] == "2027-12-31" for a in added)
    assert "overlaps existing assignment" in caplog.text

    conn = db.connect(settings.db_path)
    col = next(r for r in conn.execute("PRAGMA table_info(assignments)") if r["name"] == "end_date")
    assert col["notnull"] == 1
    db.capital_project_migration(conn)
    assert len(conn.execute("SELECT id FROM assignments WHERE source=?", (SOURCE,)).fetchall()) == 2

    # Later user edits and deletions survive a restart.
    conn.execute("DELETE FROM assignments WHERE id=?", (added[0]["id"],))
    conn.execute("UPDATE assignments SET end_date='2027-02-01' WHERE id=?", (added[1]["id"],))
    conn.commit()
    assert apply_capital_project(conn)["already_applied"]
    conn.close()
    create_app(settings)
    conn = db.connect(settings.db_path)
    left = conn.execute("SELECT id, end_date FROM assignments WHERE source=?", (SOURCE,)).fetchall()
    assert [tuple(r) for r in left] == [(added[1]["id"], "2027-02-01")]
    conn.close()


def test_capital_project_overlap_is_flagged(admin):
    randy = tech_id(admin, "Randy Tankersly")
    r = new_assignment(admin, randy, "2027-12-31", "2027-12-31", "Linde")
    assert [c["client"] for c in r.json()["conflicts"]] == ["Capital Project"]
    r = new_assignment(admin, randy, "2028-01-01", "2028-01-01", "Linde")
    assert r.json()["conflicts"] == []
