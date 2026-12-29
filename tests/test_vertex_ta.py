"""Migration 11 adds Raafat Ghattas's Vertex TA."""
from app import db
from app.vertex_ta import SOURCE, apply_vertex_ta
from tests.conftest import make_client
from tests.test_app import new_assignment, tech_id
from tests.test_cert_corrections import snapshot


def test_fresh_install_seeds_vertex_ta(admin):
    tid = tech_id(admin, "Raafat Ghattas")
    all_rows = admin.get("/api/assignments").json()
    rows = [a for a in all_rows if a["source"] == SOURCE]
    assert len(rows) == 1
    a = rows[0]
    assert (a["technician_id"], a["client"], a["start_date"], a["end_date"]) == (
        tid, "Vertex", "2027-02-22", "2027-03-14")
    assert a["notes"] == "TA; requested by Christopher Freeman (Vertex Site Manager)"
    assert a["shift"] == "" and a["method"] == "" and a["location"] == ""

    for day, count in [("2027-02-21", 0), ("2027-02-22", 1), ("2027-03-14", 1), ("2027-03-15", 0)]:
        assert len(admin.get(f"/api/assignments?client=Vertex&start={day}&end={day}").json()) == count

    mine = [x for x in all_rows if x["technician_id"] == tid and x["source"] != SOURCE]
    assert not [x for x in mine if x["start_date"] <= a["end_date"] and x["end_date"] >= a["start_date"]]
    assert admin.get("/api/conflicts").json() == []

    clients = admin.get("/api/meta").json()["clients"]
    color = next(c["color"] for c in clients if c["name"] == "Vertex").upper()
    assert [c["color"].upper() for c in clients].count(color) == 1


def test_version_10_upgrade_adds_vertex_once_and_keeps_overlaps(settings, caplog):
    from app.main import create_app
    c = make_client(create_app(settings), "chief", "admin-password-123")
    tid = tech_id(c, "Raafat Ghattas")
    manual = new_assignment(c, tid, "2027-03-01", "2027-03-01", "Shell").json()["assignment"]
    conn = db.connect(settings.db_path)
    conn.execute("DELETE FROM assignments WHERE source=?", (SOURCE,))
    conn.execute("DELETE FROM data_loads WHERE name=?", (SOURCE,))
    conn.execute("UPDATE schema_version SET version=10")
    conn.commit()
    conn.close()
    before = snapshot(settings.db_path)

    caplog.set_level("INFO", logger="ande.db")
    create_app(settings)
    after = snapshot(settings.db_path)
    assert after["version"] == 11
    assert [a for a in after["assignments"] if a["source"] != SOURCE] == before["assignments"]
    for key in ("users", "techs", "certs"):
        assert after[key] == before[key]
    added = [a for a in after["assignments"] if a["source"] == SOURCE]
    assert len(added) == 1
    assert f"overlaps existing assignment {manual['id']}" in caplog.text

    conn = db.connect(settings.db_path)
    db.vertex_ta_migration(conn)
    assert len(conn.execute("SELECT id FROM assignments WHERE source=?", (SOURCE,)).fetchall()) == 1
    conn.execute("DELETE FROM assignments WHERE id=?", (added[0]["id"],))
    conn.commit()
    assert apply_vertex_ta(conn)["already_applied"]
    conn.close()
    create_app(settings)
    conn = db.connect(settings.db_path)
    assert conn.execute("SELECT COUNT(*) FROM assignments WHERE source=?", (SOURCE,)).fetchone()[0] == 0
    conn.close()
