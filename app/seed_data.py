"""
Roster seed (the 14 ANDE technicians, Houston Area Operations).

Only facts supplied by Chris are seeded here. No client assignments are
fabricated - real schedule data comes from scripts/import_workbook.py
(or Admin > Import Workbook) run against the Rev.0 .xlsm workbook.
"""

ROSTER = [
    # name, job_class, secondary_job_class, methods, third-party certs, offshore, ropes, notes
    dict(name="Flavio Silva",    job_class="435", secondary_job_class="", methods=["UTSW", "AUTC", "PAUT", "TOFD", "TFM", "FractureM"], certs=[], offshore=False, ropes=False),
    dict(name="Marko Alekszity", job_class="435", secondary_job_class="", methods=["UTSW", "AUTC", "PAUT", "HT-PAUT", "TOFD", "TFM"], certs=[], offshore=False, ropes=False),
    dict(name="Rodrigo Silva",   job_class="435", secondary_job_class="", methods=["UTSW", "AUTC", "PAUT", "TOFD"], certs=[], offshore=False, ropes=False),
    dict(name="Eric Scanlin",    job_class="435", secondary_job_class="", methods=["UTSW", "AUTC", "PAUT", "Mskip"], certs=["Ropes/SPRAT", "Offshore/BOSIET"], offshore=True, ropes=True),
    dict(name="Michael Walker",  job_class="435", secondary_job_class="", methods=["UTSW", "AUTC", "PAUT", "TOFD", "Mskip", "FractureM"], certs=[], offshore=False, ropes=False),
    dict(name="Nabil Ward",      job_class="435", secondary_job_class="", methods=["UTSW", "AUTC"], certs=[], offshore=False, ropes=False),
    dict(name="Randy Tankersly", job_class="435", secondary_job_class="", methods=["UTSW", "AUTC", "PAUT"], certs=["Ropes/SPRAT", "Offshore/BOSIET"], offshore=True, ropes=True),
    dict(name="Yong Ton",        job_class="435", secondary_job_class="", methods=["UTSW", "AUTC", "PAUT", "Mskip"], certs=["Ropes/SPRAT", "Offshore/BOSIET"], offshore=True, ropes=True),
    dict(name="Eric Hallberg",   job_class="435", secondary_job_class="", methods=["UTSW", "AUTC", "PAUT", "GUL"], certs=[], offshore=False, ropes=False),
    dict(name="Raafat Ghattas",  job_class="435", secondary_job_class="470", methods=["UTSW", "AUTC", "PAUT", "TOFD", "Mskip", "FractureM"], certs=["QUPA"], offshore=False, ropes=False,
         notes="Dual job class 435 / 470 (listed under both on the source roster)."),
    dict(name="Justin Cosio",    job_class="435", secondary_job_class="", methods=["UTSW", "AUTC", "PAUT", "HT-PAUT", "TOFD", "TFM", "Mskip", "FractureM"], certs=["QUPA", "QUTE", "ISQ"], offshore=False, ropes=False),
    dict(name="Amine Brittain",  job_class="435", secondary_job_class="", methods=["UTSW", "AUTC", "PAUT", "Mskip"], certs=["QUPA"], offshore=False, ropes=False),
    dict(name="Giang Nguyen",    job_class="407", secondary_job_class="", methods=["UTSW", "PAUT"], certs=["ACCP", "CWI"], offshore=False, ropes=False,
         notes="ACCP UT / CWI (job class 407)."),
    dict(name="Marco Rojas",     job_class="435", secondary_job_class="", methods=["UTSW", "PAUT"], certs=[], offshore=False, ropes=False),
    # Added Dec 27, 2026 at Chris's request. Job class not provided, so left blank.
    dict(name="Christopher Ennis", job_class="", secondary_job_class="", methods=["UTSW", "AUTC", "PAUT"], certs=[], offshore=False, ropes=False),
    dict(name="Kia Greenwood",  job_class="", secondary_job_class="", methods=["AUTC Asst."], certs=[], offshore=False, ropes=False),
]
