"""Migration 7: tentative Exxon Beaumont TAR, Mar 27 - May 19, 2027."""
from app import db
from tests.test_cert_corrections import snapshot

EXPECTED = {
    "Eric Hallberg": ("Days", "Tentative; PAUT Tech; Exxon Beaumont TAR"),
    "Justin Cosio": ("Days", "Tentative; PAUT Tech; Exxon Beaumont TAR"),
    "Raafat Ghattas": ("Days", "Tentative; PAUT Tech; Exxon Beaumont TAR"),
    "Michael Walker": ("Nights", "Tentative; PAUT Tech; Exxon Beaumont TAR"),
    "Christopher Ennis": ("Nights", "Tentative; PAUT Tech; Exxon Beaumont TAR"),
    "Christopher Roy": ("Nights", "Tentative; PAUT Tech; Exxon Beaumont TAR"),
    "Kai Greenwood": ("Days", "Tentative; PAUT Asst; Exxon Beaumont TAR"),
}
SRC = "tar-exxon-beaumont-2027"


def rows(path):
    conn = db.connect(path)
    names = {r["id"]: r["name"] for r in conn.execute("SELECT id, name FROM technicians")}
    out = [dict(r) for r in conn.execute("SELECT * FROM assignments WHERE source=?", (SRC,))]
    conn.close()
    return out, names


def check(path):
    got, names = rows(path)
    assert len(got) == 7
    for a in got:
        n = names[a["technician_id"]]
        assert (a["shift"], a["notes"]) == EXPECTED[n]
        assert (a["client"], a["location"], a["method"]) == ("Exxon/XOM", "Beaumont", "PAUT")
        assert (a["start_date"], a["end_date"]) == ("2027-03-27", "2027-05-19")
    assert {names[a["technician_id"]] for a in got} == set(EXPECTED)


def test_fresh_install_has_beaumont_tar(settings):
    from app.main import create_app
    create_app(settings)
    check(settings.db_path)
    snap = snapshot(settings.db_path)
    assert len(snap["techs"]) == 17
    for n in snap["techs"]:
        assert not n.startswith("OPEN") and "taylor" not in n.lower() and "walton" not in n.lower()


def test_live_version_6_database_gets_beaumont_once(settings):
    from app.main import create_app
    create_app(settings)
    path = settings.db_path
    conn = db.connect(path)
    conn.execute("DELETE FROM assignments WHERE source=?", (SRC,))
    conn.execute("DELETE FROM data_loads WHERE name=?", (SRC,))
    conn.execute("UPDATE schema_version SET version = 6")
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
    # deleting one and restarting does not restore it or duplicate the others
    conn = db.connect(path)
    conn.execute("DELETE FROM assignments WHERE id=(SELECT MIN(id) FROM assignments WHERE source=?)", (SRC,))
    conn.commit()
    conn.close()
    create_app(settings)
    assert len(rows(path)[0]) == 6
