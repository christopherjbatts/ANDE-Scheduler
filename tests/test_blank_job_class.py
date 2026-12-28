"""Blank job class: no empty parentheses in dialogs, and profiles with a blank job class save fine."""
import csv
import io
import shutil
import subprocess
from pathlib import Path

import pytest
from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parent.parent
JS = ROOT / "static" / "js"
NEW = ["Christopher Ennis", "Kai Greenwood"]


def tech(client, name):
    return next(t for t in client.get("/api/technicians").json() if t["name"] == name)


def profile_payload(t, **changes):
    """Same shape the Edit technician dialog sends (see certs.js openTechModal)."""
    keys = ["name", "job_class", "secondary_job_class", "methods", "offshore", "ropes", "equipment_comm_sent",
            "equipment_list_confirmed", "ande_notes", "notes", "sort_order", "active"]
    p = {k: t[k] for k in keys}
    p.update(changes)
    return p


@pytest.mark.parametrize("name", NEW)
def test_edit_and_save_profile_with_blank_job_class(admin, name):
    t = tech(admin, name)
    assert t["job_class"] == ""
    # Save unchanged, as the dialog would.
    r = admin.put(f"/api/technicians/{t['id']}", json=profile_payload(t))
    assert r.status_code == 200, r.text
    assert r.json()["job_class"] == "" and r.json()["job_class_display"] == ""
    # Change notes and methods while leaving the job class blank.
    methods = t["methods"] + (["TOFD"] if "TOFD" not in t["methods"] else [])
    r = admin.put(f"/api/technicians/{t['id']}", json=profile_payload(t, notes="edited", methods=methods))
    assert r.status_code == 200, r.text
    got = tech(admin, name)
    assert got["notes"] == "edited" and got["methods"] == methods
    assert got["job_class"] == "" and got["secondary_job_class"] == "" and got["job_class_display"] == ""
    assert got["sort_order"] == t["sort_order"] and got["active"]
    # Omitting job_class entirely is also accepted and stays blank.
    p = profile_payload(t)
    del p["job_class"]
    r = admin.put(f"/api/technicians/{t['id']}", json=p)
    assert r.status_code == 200 and r.json()["job_class"] == ""


def test_add_technician_with_blank_job_class(admin):
    r = admin.post("/api/technicians", json={"name": "Blank Class Person", "job_class": "", "methods": ["UTSW"]})
    assert r.status_code == 201, r.text
    assert r.json()["job_class_display"] == ""


def test_secondary_only_job_class_has_no_leading_separator(admin):
    t = tech(admin, "Kai Greenwood")
    r = admin.put(f"/api/technicians/{t['id']}", json=profile_payload(t, secondary_job_class="470"))
    assert r.status_code == 200 and r.json()["job_class_display"] == "470"
    r2 = tech(admin, "Raafat Ghattas")
    assert r2["job_class_display"] == "435 / 470"


def test_exports_have_blank_not_placeholder_job_class(admin):
    for name in NEW:
        t = tech(admin, name)
        r = admin.post("/api/assignments", json={"technician_id": t["id"], "client": "Shell",
                                                 "start_date": "2026-03-02", "end_date": "2026-03-03"})
        assert r.status_code == 201, r.text
    rows = list(csv.DictReader(io.StringIO(admin.get("/api/export/assignments.csv").text)))
    mine = [r for r in rows if r["technician"] in ("Ennis, Christopher", "Greenwood, Kai") and r["client"] == "Shell"]
    assert len(mine) == 2 and all(r["job_class"] == "" for r in mine)
    wb = load_workbook(io.BytesIO(admin.get("/api/export/schedule.xlsx").content))
    ws = wb["Call-Out Schedule"]
    seen = {}
    for row in ws.iter_rows(min_row=5):
        if row[0].value in ("Ennis, Christopher", "Greenwood, Kai"):
            seen[row[0].value] = row[1].value
    assert set(seen) == {"Ennis, Christopher", "Greenwood, Kai"} and all(v in (None, "") for v in seen.values())
    certs = wb["Certifications"]
    cert_rows = [r for r in certs.iter_rows(min_row=2, values_only=True) if r[0] in ("Ennis, Christopher", "Greenwood, Kai")]
    assert cert_rows and all(r[1] in (None, "") for r in cert_rows)


def test_dialogs_do_not_hardcode_parentheses_around_job_class():
    modals = (JS / "modals.js").read_text()
    assert "(${t.job_class_display})" not in modals
    assert "(${esc(t?.job_class_display" not in modals
    assert modals.count("techLabel(t)") == 2
    certs = (JS / "certs.js").read_text()
    assert '''${t.job_class_display ? `<span class="muted small">${esc(t.job_class_display)}</span>` : ''}''' in certs


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_tech_label_omits_empty_parentheses():
    script = """
      import { techLabel } from '%s';
      const cases = [
        [{ name: 'Christopher Ennis', job_class_display: '' }, 'Ennis, Christopher'],
        [{ name: 'Kai Greenwood', job_class_display: '' }, 'Greenwood, Kai'],
        [{ name: 'Kai Greenwood' }, 'Greenwood, Kai'],
        [{ name: 'Flavio Silva', job_class_display: '435' }, 'Silva, Flavio (435)'],
        [{ name: 'Raafat Ghattas', job_class_display: '435 / 470' }, 'Ghattas, Raafat (435 / 470)'],
      ];
      for (const [t, want] of cases) {
        const got = techLabel(t);
        if (got !== want) { console.error(JSON.stringify({ t, got, want })); process.exit(1); }
      }
      console.log('ok');
    """ % (JS / "util.js").as_uri()
    out = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == "ok"
