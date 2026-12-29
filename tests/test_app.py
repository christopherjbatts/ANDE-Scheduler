import io
import json
from datetime import date, datetime

from openpyxl import Workbook, load_workbook

from app.services.conflicts import find_conflicts
from app.services.weeks import build_weeks
from tests.conftest import make_client

ROSTER = ["Flavio Silva", "Marko Alekszity", "Rodrigo Silva", "Eric Scanlin", "Michael Walker", "Nabil Ward",
          "Randy Tankersly", "Yong Ton", "Eric Hallberg", "Raafat Ghattas", "Justin Cosio", "Amine Brittain",
          "Giang Nguyen", "Marco Rojas",
          "Christopher Ennis", "Kai Greenwood"]


def tech_id(client, name):
    return next(t["id"] for t in client.get("/api/technicians").json() if t["name"] == name)


def new_assignment(client, tid, start, end, clientname="Shell", **kw):
    body = {"technician_id": tid, "client": clientname, "location": "Deer Park", "start_date": start, "end_date": end,
            "shift": "Days", "crew_size": 2, "method": "PAUT", "notes": "test"}
    body.update(kw)
    return client.post("/api/assignments", json=body)


# ---------------------------------------------------------------- auth / RBAC
def test_health_and_login_page(anon):
    assert anon.get("/api/health").json()["status"] == "ok"
    r = anon.get("/login")
    assert r.status_code == 200 and "ANDE Personnel Scheduler" in r.text


def test_unauthenticated_rejected(anon):
    assert anon.get("/api/technicians").status_code == 401
    assert anon.get("/api/assignments").status_code == 401
    assert anon.get("/api/export/assignments.csv").status_code == 401
    r = anon.get("/", follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"] == "/login"


def test_bad_password_and_throttle(anon):
    for _ in range(8):
        assert anon.post("/api/auth/login", json={"username": "chief", "password": "nope"}).status_code == 401
    assert anon.post("/api/auth/login", json={"username": "chief", "password": "nope"}).status_code == 429


def test_csrf_header_required(app):
    from fastapi.testclient import TestClient
    c = TestClient(app)
    r = c.post("/api/auth/login", json={"username": "chief", "password": "admin-password-123"})
    assert r.status_code == 403


def test_login_logout_me(admin):
    me = admin.get("/api/auth/me").json()
    assert me["username"] == "chief" and me["role"] == "admin"
    assert admin.get("/", follow_redirects=False).status_code == 200
    admin.post("/api/auth/logout")
    admin.cookies.clear()
    assert admin.get("/api/auth/me").status_code == 401


def test_viewer_cannot_write(viewer, admin):
    tid = tech_id(viewer, "Flavio Silva")
    assert viewer.get("/api/assignments").status_code == 200
    assert new_assignment(viewer, tid, "2026-02-02", "2026-02-06").status_code == 403
    assert viewer.post("/api/certifications", json={"technician_id": tid, "cert_type": "PAUT"}).status_code == 403
    assert viewer.post("/api/equipment", json={"asset_id": "X1", "name": "Kit"}).status_code == 403
    assert viewer.get("/api/users").status_code == 403
    assert viewer.get("/api/meta").json()["can_edit"] is False
    aid = new_assignment(admin, tid, "2026-02-02", "2026-02-06").json()["assignment"]["id"]
    assert viewer.delete(f"/api/assignments/{aid}").status_code == 403


def test_lead_can_write_but_not_manage_users(lead):
    tid = tech_id(lead, "Yong Ton")
    assert new_assignment(lead, tid, "2026-03-02", "2026-03-08").status_code == 201
    assert lead.get("/api/users").status_code == 403


def test_disable_user_kills_session(app, admin, lead):
    uid = next(u["id"] for u in admin.get("/api/users").json() if u["username"] == "lead1")
    assert admin.put(f"/api/users/{uid}", json={"active": False}).status_code == 200
    assert lead.get("/api/technicians").status_code == 401


def test_password_change_and_reset(app, admin):
    r = admin.post("/api/auth/change-password", json={"current_password": "admin-password-123", "new_password": "brand-new-password-1"})
    assert r.status_code == 200
    assert admin.get("/api/auth/me").status_code == 200          # re-issued cookie still valid
    make_client(app, "chief", "brand-new-password-1")


def test_last_admin_protected(admin):
    uid = admin.get("/api/auth/me").json()["id"]
    assert admin.put(f"/api/users/{uid}", json={"role": "viewer"}).status_code == 400


# ---------------------------------------------------------------- roster / weeks
def test_roster_seeded(admin):
    techs = admin.get("/api/technicians").json()
    assert set(ROSTER) <= {t["name"] for t in techs}  # original roster still present
    by = {t["name"]: t for t in techs}
    r = by["Raafat Ghattas"]
    assert r["job_class"] == "435" and r["secondary_job_class"] == "470" and r["dual_class"]
    assert r["job_class_display"] == "435 / 470" and "QUPA" in r["cert_types"]
    assert sum(1 for t in techs if t["name"] == "Raafat Ghattas") == 1
    assert by["Giang Nguyen"]["job_class"] == "407" and {"ACCP", "CWI"} <= set(by["Giang Nguyen"]["cert_types"])
    assert {"QUPA", "QUTE", "ISQ"} <= set(by["Justin Cosio"]["cert_types"])
    assert not by["Eric Scanlin"]["offshore"] and not by["Eric Scanlin"]["ropes"]
    assert by["Flavio Silva"]["methods"] == ["UTSW", "AUTC", "PAUT", "TOFD", "TFM", "FractureM"]
    assert by["Nabil Ward"]["methods"] == ["UTSW", "AUTC"]
    assert by["Eric Hallberg"]["methods"] == ["UTSW", "AUTC", "PAUT", "GUL"]
    assert all(t["job_class"] in ("435", "407", "") for t in techs)
    # no fabricated schedule data
    assert [a for a in admin.get("/api/assignments").json() if a["source"] not in ("tar-q1-2027", "tar-exxon-beaumont-2027", "bp-offshore-rotation-q1-2027", "capital-project-2026-12", "fmc-muller-giang-2026-12", "vertex-ta-raafat-2027")] == []


def test_55_weeks():
    weeks = build_weeks()
    assert len(weeks) == 104
    assert weeks[0]["start"] == "2026-01-05" and weeks[-1]["end"] == "2028-01-02"
    for w in weeks:
        assert date.fromisoformat(w["start"]).weekday() == 0 and date.fromisoformat(w["end"]).weekday() == 6
        assert len(w["days"]) == 7


def test_meta(admin):
    m = admin.get("/api/meta").json()
    assert len(m["weeks"]) == 104
    names = {c["name"] for c in m["clients"]}
    assert {"Enterprise", "Exxon/XOM", "Lyondell CVO", "Grizzly Oneok", "Ohmstede CVO", "Linde", "PIC", "NTP", "BASF", "Shell"} <= names
    assert set(m["method_filters"]) == {"PAUT", "TOFD", "AUT", "UTT", "MT", "PT", "VT", "PMI"}


# ---------------------------------------------------------------- assignments + conflicts
def test_assignment_crud(admin):
    tid = tech_id(admin, "Michael Walker")
    r = new_assignment(admin, tid, "2026-04-06", "2026-04-17", "BASF", shift="Nights")
    assert r.status_code == 201 and r.json()["conflicts"] == []
    a = r.json()["assignment"]
    assert a["technician_name"] == "Michael Walker" and a["shift"] == "Nights"
    r = admin.put(f"/api/assignments/{a['id']}", json={**{k: a[k] for k in ("technician_id", "client", "location", "start_date",
                  "end_date", "shift", "crew_size", "method", "notes")}, "location": "Freeport"})
    assert r.json()["assignment"]["location"] == "Freeport"
    assert len(admin.get("/api/assignments?start=2026-04-10&end=2026-04-10").json()) == 1
    assert admin.delete(f"/api/assignments/{a['id']}").status_code == 200
    assert admin.get(f"/api/assignments/{a['id']}").status_code == 404


def test_assignment_validation(admin):
    tid = tech_id(admin, "Yong Ton")
    assert new_assignment(admin, tid, "2026-05-10", "2026-05-01").status_code == 422
    assert new_assignment(admin, 99999, "2026-05-01", "2026-05-02").status_code == 400


def test_conflict_detection(admin):
    tid = tech_id(admin, "Flavio Silva")
    other = tech_id(admin, "Rodrigo Silva")
    a1 = new_assignment(admin, tid, "2026-06-01", "2026-06-10", "Shell").json()["assignment"]
    new_assignment(admin, other, "2026-06-01", "2026-06-10", "Linde")          # different tech: no conflict
    new_assignment(admin, tid, "2026-06-11", "2026-06-12", "PIC")              # adjacent: no conflict
    r = new_assignment(admin, tid, "2026-06-08", "2026-06-15", "BASF")         # overlaps both
    assert r.status_code == 201
    assert {c["client"] for c in r.json()["conflicts"]} == {"Shell", "PIC"}
    conflicts = admin.get("/api/conflicts").json()
    assert len(conflicts) == 2 and all(c["technician_name"] == "Flavio Silva" for c in conflicts)
    shell = next(c for c in conflicts if "Shell" in (c["a_client"], c["b_client"]))
    assert shell["overlap_start"] == "2026-06-08" and shell["overlap_end"] == "2026-06-10"
    chk = admin.post("/api/conflicts/check", json={"technician_id": tid, "start_date": "2026-06-05", "end_date": "2026-06-05",
                                                   "exclude_id": a1["id"]}).json()
    assert chk == []


def test_conflict_pure_function():
    rows = [dict(id=1, technician_id=1, client="A", start_date="2026-01-05", end_date="2026-01-09"),
            dict(id=2, technician_id=1, client="B", start_date="2026-01-09", end_date="2026-01-12"),
            dict(id=3, technician_id=1, client="C", start_date="2026-01-13", end_date="2026-01-14")]
    c = find_conflicts(rows)
    assert len(c) == 1 and c[0]["overlap_start"] == c[0]["overlap_end"] == "2026-01-09"


def test_block_conflicts_setting(settings):
    settings.block_conflicts = True
    from app.main import create_app
    c = make_client(create_app(settings), "chief", "admin-password-123")
    tid = tech_id(c, "Marco Rojas")
    assert new_assignment(c, tid, "2026-07-01", "2026-07-05").status_code == 201
    assert new_assignment(c, tid, "2026-07-03", "2026-07-08").status_code == 409


# ---------------------------------------------------------------- certifications
def test_cert_crud_and_status(admin):
    tid = tech_id(admin, "Amine Brittain")
    r = admin.post("/api/certifications", json={"technician_id": tid, "cert_type": "CWI", "cert_number": "123",
                                                 "expiration_date": "2020-01-01", "training_status": "Expired"})
    assert r.status_code == 201 and r.json()["status"] == "expired"
    cid = r.json()["id"]
    r = admin.put(f"/api/certifications/{cid}", json={"technician_id": tid, "cert_type": "CWI", "expiration_date": "2099-01-01"})
    assert r.json()["status"] == "valid"
    assert any(c["id"] == cid for c in admin.get(f"/api/certifications?technician_id={tid}").json())
    assert admin.delete(f"/api/certifications/{cid}").status_code == 200
    r = admin.patch(f"/api/certifications/technician/{tid}/flags", json={"equipment_comm_sent": True, "ande_notes": "kit list sent"})
    assert r.json() == {"equipment_comm_sent": True, "equipment_list_confirmed": False, "ande_notes": "kit list sent"}


# ---------------------------------------------------------------- equipment
def test_equipment_crud_assign(admin, viewer):
    tid = tech_id(admin, "Nabil Ward")
    r = admin.post("/api/equipment", json={"asset_id": "AUT-001", "name": "AUT crawler kit", "category": "AUT Kit"})
    assert r.status_code == 201 and r.json()["status"] == "Available"
    eid = r.json()["id"]
    assert admin.post("/api/equipment", json={"asset_id": "aut-001", "name": "dup"}).status_code == 409
    r = admin.post(f"/api/equipment/{eid}/assign", json={"technician_id": tid})
    assert r.json()["status"] == "Assigned" and r.json()["technician_name"] == "Nabil Ward" and r.json()["checkout_date"]
    t = viewer.get(f"/api/technicians/{tid}").json()
    assert [e["asset_id"] for e in t["equipment"]] == ["AUT-001"]
    assert len(admin.get(f"/api/equipment?technician_id={tid}").json()) == 1
    assert len(admin.get("/api/equipment?q=crawler").json()) == 1
    r = admin.post(f"/api/equipment/{eid}/unassign", json={"status": "Calibration"})
    assert r.json()["status"] == "Calibration" and r.json()["technician_id"] is None
    assert admin.post(f"/api/equipment/{eid}/assign", json={"technician_id": tid}).status_code == 409
    hist = admin.get(f"/api/equipment/{eid}").json()["history"]
    assert [h["action"] for h in hist][:2] == ["unassigned", "assigned"]
    r = admin.put(f"/api/equipment/{eid}", json={"asset_id": "AUT-001", "name": "AUT crawler kit", "status": "Available"})
    assert r.json()["status"] == "Available"
    assert admin.delete(f"/api/equipment/{eid}").status_code == 200


# ---------------------------------------------------------------- users
def test_user_crud(admin, app):
    r = admin.post("/api/users", json={"username": "fieldtech", "role": "viewer", "password": "short"})
    assert r.status_code == 400
    r = admin.post("/api/users", json={"username": "fieldtech", "role": "viewer", "password": "long-enough-pass"})
    assert r.status_code == 201
    uid = r.json()["id"]
    assert admin.post("/api/users", json={"username": "fieldtech", "role": "viewer", "password": "long-enough-pass"}).status_code == 409
    assert admin.put(f"/api/users/{uid}", json={"role": "lead", "password": "another-long-pass"}).json()["role"] == "lead"
    make_client(app, "fieldtech", "another-long-pass")


# ---------------------------------------------------------------- exports
def test_exports(admin):
    tid = tech_id(admin, "Raafat Ghattas")
    new_assignment(admin, tid, "2026-01-05", "2026-01-14", "Exxon/XOM", location="Baytown")
    r = admin.get("/api/export/assignments.csv")
    assert r.status_code == 200 and "text/csv" in r.headers["content-type"]
    assert "Ghattas, Raafat" in r.text and "Exxon/XOM" in r.text
    r = admin.get("/api/export/schedule.xlsx")
    assert r.status_code == 200
    wb = load_workbook(io.BytesIO(r.content))
    assert wb.sheetnames == ["Call-Out Schedule", "Assignments", "Certifications", "Equipment"]
    ws = wb["Call-Out Schedule"]
    header = [c.value for c in ws[4]]
    assert header.count("END OF WEEK") == 104
    row = next(r for r in ws.iter_rows(min_row=5) if r[0].value == "Ghattas, Raafat")
    assert row[1].value == "435 / 470"
    assert sum(1 for c in row if c.value and "Exxon/XOM" in str(c.value)) >= 10
    r = admin.get("/api/export/backup.json")
    data = r.json()
    assert len(data["tables"]["technicians"]) == 17 and len([a for a in data["tables"]["assignments"] if a["source"] not in ("tar-q1-2027", "tar-exxon-beaumont-2027", "bp-offshore-rotation-q1-2027", "capital-project-2026-12", "fmc-muller-giang-2026-12", "vertex-ta-raafat-2027")]) == 1
    assert "password_hash" not in json.dumps(data)


def test_restore(admin):
    tid = tech_id(admin, "Yong Ton")
    new_assignment(admin, tid, "2026-08-03", "2026-08-07")
    backup = admin.get("/api/export/backup.json").content
    new_assignment(admin, tid, "2026-09-07", "2026-09-11")
    assert len([a for a in admin.get("/api/assignments").json() if a["source"] not in ("tar-q1-2027", "tar-exxon-beaumont-2027", "bp-offshore-rotation-q1-2027", "capital-project-2026-12", "fmc-muller-giang-2026-12", "vertex-ta-raafat-2027")]) == 2
    r = admin.post("/api/admin/restore", files={"file": ("b.json", backup, "application/json")})
    assert r.status_code == 200, r.text
    assert len([a for a in admin.get("/api/assignments").json() if a["source"] not in ("tar-q1-2027", "tar-exxon-beaumont-2027", "bp-offshore-rotation-q1-2027", "capital-project-2026-12", "fmc-muller-giang-2026-12", "vertex-ta-raafat-2027")]) == 1


# ---------------------------------------------------------------- workbook importer (synthetic fixture)
def _synthetic_workbook() -> bytes:
    """Tiny stand-in for the Rev.0 layout - used only to exercise the parser."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Call Out"
    ws.append(["HOUSTON AREA OPERATIONS"])
    days = [datetime(2026, 1, 5 + i) for i in range(7)] + ["END OF WEEK"] + [datetime(2026, 1, 12 + i) for i in range(7)]
    ws.append(["NAME", "CLASS"] + days)
    ws.append(["FLAVIO SILVA", "435"] + ["SHELL - DEER PARK NIGHTS PAUT"] * 5 + [None, None, "END OF WEEK"] + ["BASF FREEPORT DAYS"] * 3 + [None] * 4)
    ws.append(["JOHN DOE", "435"] + ["LINDE"] * 7)
    n = wb.create_sheet("ANDE NOTES")
    n.append(["Tech Name", "Third Party Certs", "Equipment Communication Sent", "Equipment List Confirmed", "Notes"])
    n.append(["Justin Cosio", "QUPA / QUTE / ISQ", "Yes", "No", "Has TOFD kit 2"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_workbook_import_endpoint(admin, viewer):
    files = {"file": ("2026 Houston Area Operations - Schedule Worksheet - Rev.0.xlsm", _synthetic_workbook(), "application/octet-stream")}
    r = admin.post("/api/admin/import-workbook?dry_run=true", files=files)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["dry_run"] and d["notes_sheet"] == "ANDE NOTES" and d["assignments_found"] == 2
    assert "JOHN DOE" in d["unmatched_names"]
    assert [a for a in admin.get("/api/assignments").json() if a["source"] not in ("tar-q1-2027", "tar-exxon-beaumont-2027", "bp-offshore-rotation-q1-2027", "capital-project-2026-12", "fmc-muller-giang-2026-12", "vertex-ta-raafat-2027")] == []
    assert viewer.post("/api/admin/import-workbook", files=files).status_code == 403
    r = admin.post("/api/admin/import-workbook?dry_run=false", files=files)
    assert r.json()["assignments_imported"] == 2
    rows = sorted(admin.get("/api/assignments").json(), key=lambda a: a["start_date"])
    assert (rows[0]["client"], rows[0]["start_date"], rows[0]["end_date"], rows[0]["shift"], rows[0]["method"]) == \
        ("Shell", "2026-01-05", "2026-01-09", "Nights", "PAUT")
    assert (rows[1]["client"], rows[1]["start_date"], rows[1]["end_date"], rows[1]["shift"]) == ("BASF", "2026-01-12", "2026-01-14", "Days")
    cosio = next(t for t in admin.get("/api/technicians").json() if t["name"] == "Justin Cosio")
    assert cosio["equipment_comm_sent"] is True and cosio["equipment_list_confirmed"] is False
    assert "TOFD kit 2" in cosio["ande_notes"]
    # re-import replaces rather than duplicates
    admin.post("/api/admin/import-workbook?dry_run=false", files=files)
    assert len([a for a in admin.get("/api/assignments").json() if a["source"] not in ("tar-q1-2027", "tar-exxon-beaumont-2027", "bp-offshore-rotation-q1-2027", "capital-project-2026-12", "fmc-muller-giang-2026-12", "vertex-ta-raafat-2027")]) == 2


def test_import_script(tmp_path):
    import subprocess, sys
    from pathlib import Path
    wbp = tmp_path / "wb.xlsm"
    wbp.write_bytes(_synthetic_workbook())
    root = Path(__file__).resolve().parent.parent
    db = tmp_path / "cli.db"
    out = subprocess.run([sys.executable, "scripts/import_workbook.py", str(wbp), "--db", str(db), "--dry-run"],
                         cwd=root, capture_output=True, text=True, env={"PATH": "/usr/bin:/bin", "PBKDF2_ITERATIONS": "1000"})
    assert out.returncode == 0, out.stderr
    assert "Assignments found: 2" in out.stdout and "Dry run" in out.stdout
    out = subprocess.run([sys.executable, "scripts/import_workbook.py", str(wbp), "--db", str(db)],
                         cwd=root, capture_output=True, text=True, env={"PATH": "/usr/bin:/bin", "PBKDF2_ITERATIONS": "1000"})
    assert out.returncode == 0 and '"assignments_imported": 2' in out.stdout
