"""Roster is alphabetical by last name and shown last name first; stored names are unchanged."""
import csv
import io

from openpyxl import load_workbook

from app.services.names import display_name, name_sort_key, same_person_key

EXPECTED = [
    "Alekszity, Marko", "Brittain, Amine", "Cosio, Justin", "Ennis, Christopher", "Fleming, Garrett",
    "Ghattas, Raafat", "Greenwood, Kai", "Hallberg, Eric", "Meadows, Daniel", "Nguyen, Giang",
    "OPEN, PAUT Asst 1", "OPEN, PAUT Asst 2", "OPEN, PAUT Tech", "Rojas, Marco", "Roy, Christopher", "Scanlin, Eric",
    "Silva, Flavio", "Silva, Rodrigo", "Tankersly, Randy", "Taylor, Hiedi", "Ton, Yong",
    "Trent, James Logan", "Walker, Michael", "Ward, Nabil",
]


def test_display_name_rules():
    assert display_name("Marko Alekszity") == "Alekszity, Marko"
    assert display_name("Alekszity, Marko") == "Alekszity, Marko"
    assert display_name("  Silva ,   Flavio ") == "Silva, Flavio"
    assert display_name("Cher") == "Cher"
    assert display_name("") == ""
    assert same_person_key("Flavio Silva") == same_person_key("Silva, Flavio")
    assert name_sort_key("Flavio Silva") < name_sort_key("Rodrigo Silva")


def test_roster_sorted_by_last_name_and_stored_names_kept(admin):
    techs = admin.get("/api/technicians").json()
    assert [t["display_name"] for t in techs] == EXPECTED
    assert len([t for t in techs if not t["name"].startswith("OPEN,")]) == 21
    by = {t["name"]: t for t in techs}
    # stored names are still "First Last"
    assert "Marko Alekszity" in by and by["Marko Alekszity"]["display_name"] == "Alekszity, Marko"
    # certification changes and hidden department numbers are untouched
    assert by["Flavio Silva"]["methods"] == ["UTSW", "AUTC", "PAUT", "TOFD", "TFM", "FractureM"]
    assert by["Kai Greenwood"]["methods"] == ["AUTC Asst."] and by["Kai Greenwood"]["job_class"] == ""


def test_new_technician_lands_in_alphabetical_position(admin):
    r = admin.post("/api/technicians", json={"name": "Aaron Adams", "methods": ["UTSW"]})
    assert r.status_code == 201, r.text
    assert r.json()["display_name"] == "Adams, Aaron"
    r = admin.post("/api/technicians", json={"name": "Zimmer, Zoe", "methods": []})
    assert r.status_code == 201, r.text
    names = [t["display_name"] for t in admin.get("/api/technicians").json()]
    assert names[0] == "Adams, Aaron" and names[-1] == "Zimmer, Zoe"
    assert names == sorted(names, key=lambda n: name_sort_key(n))
    # same person entered in the other order is rejected as a duplicate
    assert admin.post("/api/technicians", json={"name": "Alekszity, Marko"}).status_code == 409
    assert admin.post("/api/technicians", json={"name": "Adams, Aaron"}).status_code == 409


def test_exports_use_last_name_first_in_alphabetical_order(admin):
    techs = {t["name"]: t["id"] for t in admin.get("/api/technicians").json()}
    for name in ("Nabil Ward", "Marko Alekszity"):
        r = admin.post("/api/assignments", json={"technician_id": techs[name], "client": "Shell",
                                                 "start_date": "2026-03-02", "end_date": "2026-03-03"})
        assert r.status_code == 201, r.text
    rows = [r for r in csv.DictReader(io.StringIO(admin.get("/api/export/assignments.csv").text)) if r["client"] == "Shell" and r["start_date"] == "2026-03-02"]
    assert [r["technician"] for r in rows] == ["Alekszity, Marko", "Ward, Nabil"]
    wb = load_workbook(io.BytesIO(admin.get("/api/export/schedule.xlsx").content))
    ws = wb["Call-Out Schedule"]
    names = [row[0].value for row in ws.iter_rows(min_row=5) if row[0].value]
    assert names[:len(EXPECTED)] == EXPECTED
    cert_names = [r[0] for r in wb["Certifications"].iter_rows(min_row=2, values_only=True)]
    assert cert_names == sorted(cert_names, key=name_sort_key)
    assert "Alekszity, Marko" in cert_names
    backup = admin.get("/api/export/backup.json").json()
    assert "Marko Alekszity" in {t["name"] for t in backup["tables"]["technicians"]}
