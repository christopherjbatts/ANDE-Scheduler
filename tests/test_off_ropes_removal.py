"""Migration 9 removes OFF and ROPES from Eric Scanlin, Yong Ton and Randy Tankersly."""
import json

from app import db
from tests.test_cert_corrections import snapshot

THREE = {
    "Eric Scanlin": ["UTSW", "AUTC", "PAUT", "Mskip"],
    "Yong Ton": ["UTSW", "AUTC", "PAUT", "Mskip"],
    "Randy Tankersly": ["UTSW", "AUTC", "PAUT"],
}


def test_fresh_install_has_no_off_or_ropes(admin):
    techs = admin.get("/api/technicians").json()
    by = {t["name"]: t for t in techs}
    assert not any(t["offshore"] or t["ropes"] for t in techs)
    for name, methods in THREE.items():
        assert by[name]["methods"] == methods
        assert sorted(by[name]["cert_types"]) == sorted(methods)


def test_live_version_8_database_loses_off_and_ropes_once(settings):
    from app.main import create_app
    create_app(settings)
    path = settings.db_path
    conn = db.connect(path)
    ts = "2026-12-28T22:09:18+00:00"
    for name in THREE:
        tid = conn.execute("SELECT id FROM technicians WHERE name=?", (name,)).fetchone()[0]
        conn.execute("UPDATE technicians SET offshore=1, ropes=1 WHERE id=?", (tid,))
        for ct in ("Ropes/SPRAT", "Offshore/BOSIET"):
            conn.execute("INSERT INTO certifications (technician_id, cert_type, source, created_at, updated_at) VALUES (?,?,?,?,?)",
                         (tid, ct, "seed", ts, ts))
    # another technician's manual ropes cert must stay
    other = conn.execute("SELECT id FROM technicians WHERE name='Flavio Silva'").fetchone()[0]
    conn.execute("INSERT INTO certifications (technician_id, cert_type, source, created_at, updated_at) VALUES (?,?,?,?,?)",
                 (other, "Ropes/SPRAT", "manual", ts, ts))
    conn.execute("UPDATE schema_version SET version = 8")
    conn.commit()
    conn.close()
    before = snapshot(path)

    create_app(settings)
    after = snapshot(path)
    assert after["version"] == 10
    for name, methods in THREE.items():
        t = after["techs"][name]
        assert t["offshore"] == 0 and t["ropes"] == 0
        assert json.loads(t["methods"]) == methods
        certs = sorted(c["cert_type"] for c in after["certs"] if c["technician_id"] == t["id"])
        assert certs == sorted(methods)
    assert after["assignments"] == before["assignments"]
    assert after["users"] == before["users"]
    for name, t in before["techs"].items():
        if name not in THREE:
            assert after["techs"][name] == t
    flavio = [c for c in after["certs"] if c["technician_id"] == other and c["cert_type"] == "Ropes/SPRAT"]
    assert len(flavio) == 1

    # later manual re-check is kept on restart
    conn = db.connect(path)
    conn.execute("UPDATE technicians SET ropes=1 WHERE name='Yong Ton'")
    conn.commit()
    conn.close()
    create_app(settings)
    conn = db.connect(path)
    assert conn.execute("SELECT ropes FROM technicians WHERE name='Yong Ton'").fetchone()[0] == 1
    conn.close()
