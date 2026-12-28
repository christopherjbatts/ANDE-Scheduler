"""Migration 3: corrected certification lists for Flavio, Marko, Rodrigo, Eric and Michael, applied to an existing
(deployed-version, schema version 2) database without touching anything else."""
import json
import sqlite3

from app import db
from tests.conftest import make_client

EXPECTED = {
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
OLD = {
    "Flavio Silva": ["PAUT", "TOFD", "UT", "AUT"],
    "Marko Alekszity": ["PAUT", "TOFD", "UT", "AUT"],
    "Rodrigo Silva": ["PAUT", "TOFD", "UT", "AUT"],
    "Eric Scanlin": ["PAUT"],
    "Michael Walker": ["PAUT", "TOFD", "UT"],
    "Nabil Ward": ["AUT", "UTSW"],
    "Randy Tankersly": ["PAUT"],
    "Yong Ton": ["PAUT"],
    "Eric Hallberg": ["PAUT", "GUL"],
    "Raafat Ghattas": ["PAUT"],
    "Justin Cosio": ["PAUT"],
    "Amine Brittain": ["PAUT"],
    "Giang Nguyen": ["UT"],
    "Marco Rojas": ["PAUT"],
}


def deployed_version_db(path):
    """Database as the currently deployed version (schema version 2) leaves it, with old roster methods."""
    conn = db.connect(path)
    conn.execute("CREATE TABLE IF NOT EXISTS schema_version (version INTEGER NOT NULL)")
    conn.execute("INSERT INTO schema_version (version) VALUES (0)")
    for i, script in enumerate(db.MIGRATIONS, start=1):
        conn.executescript("BEGIN;" + script + "; UPDATE schema_version SET version = %d; COMMIT;" % i)
    assert conn.execute("SELECT version FROM schema_version").fetchone()[0] == 2
    ts = "2026-12-11T00:00:00+00:00"
    for order, (name, methods) in enumerate(OLD.items(), start=1):
        cur = conn.execute("INSERT INTO technicians (name, job_class, methods, sort_order, created_at, updated_at)"
                           " VALUES (?,?,?,?,?,?)", (name, "435", json.dumps(methods), order, ts, ts))
        for m in methods:
            conn.execute("INSERT INTO certifications (technician_id, cert_type, training_status, notes, source,"
                         " created_at, updated_at) VALUES (?,?,?,?,?,?,?)",
                         (cur.lastrowid, m, "On File - Verify Dates", "Seeded from roster", "seed", ts, ts))
    ids = {r["name"]: r["id"] for r in conn.execute("SELECT id, name FROM technicians")}
    for nm, cts in (("Raafat Ghattas", ["QUPA"]), ("Justin Cosio", ["QUPA", "QUTE", "ISQ"]),
                    ("Amine Brittain", ["QUPA"]), ("Giang Nguyen", ["ACCP", "CWI"])):

        for ct in cts:
            conn.execute("INSERT INTO certifications (technician_id, cert_type, source, created_at, updated_at)"
                         " VALUES (?,?,?,?,?)", (ids[nm], ct, "seed", ts, ts))
    for ct in ("Ropes/SPRAT", "Offshore/BOSIET"):
        conn.execute("INSERT INTO certifications (technician_id, cert_type, source, created_at, updated_at)"
                     " VALUES (?,?,?,?,?)", (ids["Eric Scanlin"], ct, "seed", ts, ts))
    conn.execute("UPDATE technicians SET offshore=1, ropes=1 WHERE name='Eric Scanlin'")
    for nm in ("Randy Tankersly", "Yong Ton"):
        for ct in ("Ropes/SPRAT", "Offshore/BOSIET"):
            conn.execute("INSERT INTO certifications (technician_id, cert_type, source, created_at, updated_at)"
                         " VALUES (?,?,?,?,?)", (ids[nm], ct, "seed", ts, ts))
        conn.execute("UPDATE technicians SET offshore=1, ropes=1 WHERE name=?", (nm,))
    # Chris entered a cert number on Flavio's PAUT row; someone added a manual cert for Rodrigo.
    conn.execute("UPDATE certifications SET cert_number='PAUT-123', expiration_date='2027-06-30'"
                 " WHERE technician_id=? AND cert_type='PAUT'", (ids["Flavio Silva"],))
    conn.execute("INSERT INTO certifications (technician_id, cert_type, cert_number, source, created_at, updated_at)"
                 " VALUES (?,?,?,?,?,?)", (ids["Rodrigo Silva"], "TWIC", "T-9", "manual", ts, ts))
    # an imported UT cert for Marko (workbook) should be left alone
    conn.execute("INSERT INTO certifications (technician_id, cert_type, source, created_at, updated_at)"
                 " VALUES (?,?,?,?,?)", (ids["Marko Alekszity"], "CWI", "workbook", ts, ts))
    conn.execute("INSERT INTO assignments (technician_id, client, start_date, end_date, created_at, updated_at)"
                 " VALUES (?,?,?,?,?,?)", (ids["Flavio Silva"], "Shell", "2026-12-28", "2027-01-03", ts, ts))
    conn.execute("INSERT INTO users (username, display_name, password_hash, role, created_at, updated_at)"
                 " VALUES ('chief', 'chief', 'hash-keep', 'admin', ?, ?)", (ts, ts))
    conn.commit()
    conn.close()
    return ids


def snapshot(path):
    c = sqlite3.connect(path)
    c.row_factory = sqlite3.Row
    out = {
        "techs": {r["name"]: dict(r) for r in c.execute("SELECT * FROM technicians")},
        "certs": [dict(r) for r in c.execute("SELECT * FROM certifications ORDER BY id")],
        "assignments": [dict(r) for r in c.execute("SELECT * FROM assignments ORDER BY id")],
        "users": [dict(r) for r in c.execute("SELECT * FROM users ORDER BY id")],
        "version": c.execute("SELECT version FROM schema_version").fetchone()[0],
    }
    c.close()
    return out


def cert_types(snap, name):
    tid = snap["techs"][name]["id"]
    return sorted(c["cert_type"] for c in snap["certs"] if c["technician_id"] == tid)


def test_fresh_install_has_corrected_lists(admin):
    by = {t["name"]: t for t in admin.get("/api/technicians").json()}
    for name, methods in EXPECTED.items():
        assert by[name]["methods"] == methods
        extra = (["Ropes/SPRAT", "Offshore/BOSIET"] if name in ("Eric Scanlin", "Randy Tankersly", "Yong Ton") else
                 ["QUPA"] if name == "Raafat Ghattas" else ["QUPA", "QUTE", "ISQ"] if name == "Justin Cosio" else
                 ["QUPA"] if name == "Amine Brittain" else ["ACCP", "CWI"] if name == "Giang Nguyen" else [])
        assert sorted(by[name]["cert_types"]) == sorted(methods + extra)
        if name in ("Eric Scanlin", "Randy Tankersly", "Yong Ton"):
            assert by[name]["offshore"] and by[name]["ropes"]
    meta = admin.get("/api/meta").json()
    for code in ("AUTC", "HT-PAUT", "TFM", "FractureM", "Mskip"):
        assert code in meta["methods"] and code in meta["cert_types"]


def test_migration_updates_existing_deployed_db(settings):
    path = settings.db_path
    deployed_version_db(path)
    before = snapshot(path)
    from app.main import create_app
    app = create_app(settings)
    after = snapshot(path)

    assert after["version"] == 8
    for name, methods in EXPECTED.items():
        assert json.loads(after["techs"][name]["methods"]) == methods
    # certification rows now match the corrected lists (+ untouched manual/workbook rows)
    assert cert_types(after, "Flavio Silva") == sorted(EXPECTED["Flavio Silva"])
    assert cert_types(after, "Marko Alekszity") == sorted(EXPECTED["Marko Alekszity"] + ["CWI"])
    assert cert_types(after, "Rodrigo Silva") == sorted(EXPECTED["Rodrigo Silva"] + ["TWIC"])
    assert cert_types(after, "Eric Scanlin") == sorted(EXPECTED["Eric Scanlin"] + ["Ropes/SPRAT", "Offshore/BOSIET"])
    assert cert_types(after, "Michael Walker") == sorted(EXPECTED["Michael Walker"])
    eric = after["techs"]["Eric Scanlin"]
    assert eric["offshore"] == 1 and eric["ropes"] == 1
    assert cert_types(after, "Nabil Ward") == sorted(EXPECTED["Nabil Ward"])
    for nm in ("Randy Tankersly", "Yong Ton"):
        assert cert_types(after, nm) == sorted(EXPECTED[nm] + ["Ropes/SPRAT", "Offshore/BOSIET"])
        assert after["techs"][nm]["offshore"] == 1 and after["techs"][nm]["ropes"] == 1
    # details entered on a kept seeded row survive
    flavio = before["techs"]["Flavio Silva"]["id"]
    paut = next(c for c in after["certs"] if c["technician_id"] == flavio and c["cert_type"] == "PAUT")
    assert paut["cert_number"] == "PAUT-123" and paut["expiration_date"] == "2027-06-30"
    # other technicians, assignments and users/passwords untouched
    assert cert_types(after, "Amine Brittain") == sorted(EXPECTED["Amine Brittain"] + ["QUPA"])
    assert cert_types(after, "Giang Nguyen") == sorted(EXPECTED["Giang Nguyen"] + ["ACCP", "CWI"])
    assert cert_types(after, "Marco Rojas") == sorted(EXPECTED["Marco Rojas"])
    assert [a for a in after["assignments"] if a["source"] not in ("tar-q1-2027", "tar-exxon-beaumont-2027", "bp-offshore-rotation-q1-2027")] == before["assignments"]
    # existing account and its password hash untouched (startup may add other seed accounts)
    chief_before = next(u for u in before["users"] if u["username"] == "chief")
    chief_after = next(u for u in after["users"] if u["username"] == "chief")
    assert chief_after == chief_before

    # API reflects it
    c = make_client(app)
    rows = c.get("/api/technicians")
    assert rows.status_code == 401


def test_migration_runs_once_and_keeps_later_edits(settings):
    path = settings.db_path
    deployed_version_db(path)
    from app.main import create_app
    create_app(settings)
    conn = db.connect(path)
    conn.execute("UPDATE technicians SET methods=? WHERE name='Rodrigo Silva'", (json.dumps(["PAUT"]),))
    conn.commit()
    conn.close()
    create_app(settings)  # restart: migration 3 must not run again
    snap = snapshot(path)
    assert json.loads(snap["techs"]["Rodrigo Silva"]["methods"]) == ["PAUT"]
    assert snap["version"] == 8


def test_migration_from_version_0_and_1(tmp_path):
    # brand-new file: SQL migrations + data migration
    conn = db.connect(tmp_path / "new.db")
    assert db.migrate(conn) == 8
    conn.commit()
    assert conn.execute("SELECT version FROM schema_version").fetchone()[0] == 8
    conn.close()
