"""Christopher Ennis and Kai Greenwood: added on fresh installs and to existing databases, once."""
import json

from app import db
from tests.test_cert_corrections import deployed_version_db, snapshot

NEW = {"Christopher Ennis": ["UTSW", "AUTC", "PAUT"], "Kai Greenwood": ["AUTC Asst."]}


def test_fresh_install_includes_new_technicians_at_end(admin):
    techs = admin.get("/api/technicians").json()
    assert {"Christopher Ennis", "Kai Greenwood"} <= {t["name"] for t in techs}
    by = {t["name"]: t for t in techs}
    for name, methods in NEW.items():
        assert by[name]["methods"] == methods
        assert by[name]["cert_types"] == sorted(methods)
        assert by[name]["job_class"] == "" and by[name]["job_class_display"] == ""
    assert len(techs) == 17  # 16 roster + Christopher Roy
    meta = admin.get("/api/meta").json()
    assert "AUTC Asst." in meta["methods"] and "AUTC Asst." in meta["cert_types"]


def test_existing_deployed_db_gets_new_technicians_once(settings):
    path = settings.db_path
    deployed_version_db(path)
    before = snapshot(path)
    from app.main import create_app
    create_app(settings)
    after = snapshot(path)
    names = sorted(after["techs"], key=lambda n: after["techs"][n]["sort_order"])
    assert "Christopher Ennis" in names and "Kai Greenwood" in names and "Kia Greenwood" not in names
    for name, methods in NEW.items():
        t = after["techs"][name]
        assert json.loads(t["methods"]) == methods and t["job_class"] == "" and t["active"] == 1
        assert certs_of(after, name) == sorted(methods)
    # existing technicians keep their ids; assignments and users untouched
    for name, t in before["techs"].items():
        assert after["techs"][name]["id"] == t["id"]
    assert [a for a in after["assignments"] if a["source"] not in ("tar-q1-2027", "tar-exxon-beaumont-2027", "bp-offshore-rotation-q1-2027", "capital-project-2026-12", "fmc-muller-giang-2026-12", "vertex-ta-raafat-2027")] == before["assignments"]
    chief_before = next(u for u in before["users"] if u["username"] == "chief")
    assert next(u for u in after["users"] if u["username"] == "chief") == chief_before

    create_app(settings)  # restart: no duplicates
    again = snapshot(path)
    assert len(again["techs"]) == len(after["techs"])
    assert again["certs"] == after["certs"]


def certs_of(snap, name):
    tid = snap["techs"][name]["id"]
    return sorted(c["cert_type"] for c in snap["certs"] if c["technician_id"] == tid)


def test_new_technician_already_present_is_not_duplicated(settings):
    path = settings.db_path
    deployed_version_db(path)
    conn = db.connect(path)
    conn.execute("INSERT INTO technicians (name, job_class, methods, sort_order, active, created_at, updated_at)"
                 " VALUES ('kia greenwood', '', '[\"AUTC Asst.\"]', 50, 0, 'x', 'x')")
    conn.commit()
    conn.close()
    from app.main import create_app
    create_app(settings)
    snap = snapshot(path)
    # the earlier "Kia Greenwood" spelling is kept as one person and renamed to Kai
    assert sum(1 for n in snap["techs"] if n.lower() in ("kia greenwood", "kai greenwood")) == 1
    assert "Kai Greenwood" in snap["techs"]
    assert "Christopher Ennis" in snap["techs"]
