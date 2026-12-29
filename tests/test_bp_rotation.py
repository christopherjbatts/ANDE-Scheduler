"""Migration 8: BP offshore 2-on / 2-off rotation, Q1 2027."""
from app import db
from tests.test_cert_corrections import snapshot

SRC = "bp-offshore-rotation-q1-2027"
A = [("2027-01-04", "2027-01-17"), ("2027-02-01", "2027-02-14"), ("2027-03-01", "2027-03-14")]
B = [("2027-01-18", "2027-01-31"), ("2027-02-15", "2027-02-28"), ("2027-03-15", "2027-03-28")]


def bp_rows(path):
    conn = db.connect(path)
    names = {r["id"]: r["name"] for r in conn.execute("SELECT id, name FROM technicians")}
    out = [dict(r) for r in conn.execute("SELECT * FROM assignments WHERE source=? ORDER BY id", (SRC,))]
    conn.close()
    return out, names


def check(path):
    got, names = bp_rows(path)
    assert len(got) == 9
    by = {}
    for a in got:
        assert (a["client"], a["location"], a["shift"], a["method"]) == ("BP", "Offshore", "", "")
        by.setdefault(names[a["technician_id"]], []).append(a)
    assert set(by) == {"Eric Scanlin", "Yong Ton", "Amine Brittain"}
    for n, hitch, spans in (("Eric Scanlin", "A", A), ("Yong Ton", "A", A), ("Amine Brittain", "B", B)):
        assert sorted((a["start_date"], a["end_date"]) for a in by[n]) == spans
        assert {a["notes"] for a in by[n]} == {f"2-on / 2-off rotation (Hitch {hitch})"}


def test_fresh_install_has_bp_rotation(settings, admin):
    check(settings.db_path)
    clients = {c["name"]: c for c in admin.get("/api/meta").json()["clients"]}
    assert clients["BP"]["color"].upper() == "#007F00" and clients["BP"]["text"].upper() == "#FFFFFF"


def test_live_version_7_database_gets_bp_rotation_once(settings):
    from app.main import create_app
    create_app(settings)
    path = settings.db_path
    conn = db.connect(path)
    conn.execute("DELETE FROM assignments WHERE source=?", (SRC,))
    conn.execute("DELETE FROM data_loads WHERE name=?", (SRC,))
    conn.execute("UPDATE schema_version SET version = 7")
    conn.commit()
    conn.close()
    before = snapshot(path)
    create_app(settings)
    after = snapshot(path)
    assert after["version"] == 10
    check(path)
    assert after["techs"] == before["techs"]
    assert after["users"] == before["users"] and after["certs"] == before["certs"]
    assert [a for a in after["assignments"] if a["source"] != SRC] == before["assignments"]
    conn = db.connect(path)
    conn.execute("DELETE FROM assignments WHERE id=(SELECT MIN(id) FROM assignments WHERE source=?)", (SRC,))
    conn.commit()
    conn.close()
    create_app(settings)
    assert len(bp_rows(path)[0]) == 8
