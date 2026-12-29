"""Migration 10 also adds Giang Nguyen's weekly FMC and Muller assignments."""
from datetime import date, timedelta

from app import db
from app.fmc_muller import SOURCE, apply_fmc_muller
from tests.conftest import make_client
from tests.test_app import new_assignment, tech_id
from tests.test_cert_corrections import snapshot


def test_fresh_install_schedules_every_weekday(admin):
    tid = tech_id(admin, "Giang Nguyen")
    rows = [a for a in admin.get("/api/assignments").json() if a["source"] == SOURCE]
    assert len(rows) == 114
    assert all(a["technician_id"] == tid for a in rows)
    assert sum(a["client"] == "FMC" for a in rows) == 57
    assert sum(a["client"] == "Muller" for a in rows) == 57
    assert (rows[0]["client"], rows[0]["start_date"], rows[0]["end_date"]) == ("FMC", "2026-12-01", "2026-12-03")
    assert (rows[-1]["client"], rows[-1]["start_date"], rows[-1]["end_date"]) == ("Muller", "2027-12-31", "2027-12-31")

    day = date(2026, 11, 30)
    while day <= date(2028, 1, 2):
        iso = day.isoformat()
        got = [a["client"] for a in rows if a["start_date"] <= iso <= a["end_date"]]
        expected = []
        if date(2026, 12, 1) <= day <= date(2027, 12, 31):
            if day.weekday() <= 3:
                expected = ["FMC"]
            elif day.weekday() == 4:
                expected = ["Muller"]
        assert got == expected, iso
        day += timedelta(days=1)

    friday = admin.get(f"/api/assignments?technician_id={tid}&start=2027-01-01&end=2027-01-01").json()
    assert [a["client"] for a in friday] == ["Muller"]
    assert admin.get(f"/api/assignments?technician_id={tid}&start=2027-01-02&end=2027-01-03").json() == []
    assert admin.get("/api/conflicts").json() == []

    colors = [c["color"].upper() for c in admin.get("/api/meta").json()["clients"]]
    by = {c["name"]: c["color"].upper() for c in admin.get("/api/meta").json()["clients"]}
    for name in ("FMC", "Muller", "Capital Project"):
        assert colors.count(by[name]) == 1


def test_version_9_upgrade_adds_fmc_muller_once(settings, caplog):
    from app.main import create_app
    c = make_client(create_app(settings), "chief", "admin-password-123")
    tid = tech_id(c, "Giang Nguyen")
    assert new_assignment(c, tid, "2027-01-04", "2027-01-04", "Shell").status_code == 201
    assert new_assignment(c, tid, "2027-01-09", "2027-01-10", "Training/PTO").status_code == 201

    conn = db.connect(settings.db_path)
    conn.execute("DELETE FROM assignments WHERE source IN (?, 'capital-project-2026-12')", (SOURCE,))
    conn.execute("DELETE FROM data_loads WHERE name IN (?, 'capital-project-2026-12')", (SOURCE,))
    conn.execute("UPDATE schema_version SET version=9")
    conn.commit()
    conn.close()
    before = snapshot(settings.db_path)

    caplog.set_level("INFO", logger="ande.db")
    create_app(settings)
    after = snapshot(settings.db_path)
    assert after["version"] == 11
    new_sources = (SOURCE, "capital-project-2026-12")
    assert [a for a in after["assignments"] if a["source"] not in new_sources] == before["assignments"]
    for key in ("users", "techs", "certs"):
        assert after[key] == before[key]
    added = [a for a in after["assignments"] if a["source"] == SOURCE]
    assert len(added) == 114

    overlaps = [line for line in caplog.messages if "FMC/Muller" in line and "overlaps" in line]
    assert len(overlaps) == 1 and "Shell" in overlaps[0]
    assert len(c.get("/api/conflicts").json()) == 1

    conn = db.connect(settings.db_path)
    db.capital_project_migration(conn)
    conn.execute("DELETE FROM assignments WHERE id=?", (added[0]["id"],))
    conn.execute("UPDATE assignments SET client='Linde' WHERE id=?", (added[1]["id"],))
    conn.commit()
    assert apply_fmc_muller(conn)["already_applied"]
    conn.close()

    create_app(settings)
    conn = db.connect(settings.db_path)
    left = {r["id"]: dict(r) for r in conn.execute("SELECT * FROM assignments WHERE source=?", (SOURCE,))}
    assert len(left) == 113
    assert added[0]["id"] not in left
    assert left[added[1]["id"]]["client"] == "Linde"
    conn.close()
