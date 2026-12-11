#!/usr/bin/env python3
"""
Import the legacy Rev.0 schedule workbook (.xlsm) into the scheduler database.

Usage (from the project root, with the venv active):

    python scripts/import_workbook.py "2026 Houston Area Operations - Schedule Worksheet - Rev.0.xlsm" --dry-run
    python scripts/import_workbook.py "2026 Houston Area Operations - Schedule Worksheet - Rev.0.xlsm"

Options:
    --db PATH       database file (default: DATABASE_PATH env or data/ande_scheduler.db)
    --dry-run       parse and print what would be imported; change nothing
    --keep          keep assignments from a previous workbook import (default replaces them)
    --json          print the full parse result as JSON

Re-running is safe: only rows previously created by this importer are replaced;
anything entered by hand in the web app is left alone.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("workbook")
    ap.add_argument("--db")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--keep", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    if args.db:
        os.environ["DATABASE_PATH"] = args.db
    os.environ.setdefault("ENV", "development")  # CLI never needs production secrets

    from app.config import load_settings
    from app.db import connect, init_db
    from app.services.workbook_import import apply_import, parse_workbook

    wb = Path(args.workbook)
    if not wb.exists():
        print(f"Workbook not found: {wb}", file=sys.stderr)
        return 2
    settings = load_settings()
    init_db(settings)
    conn = connect(settings.db_path)
    try:
        techs = {r["name"]: r["id"] for r in conn.execute("SELECT id, name FROM technicians WHERE active=1")}
        result = parse_workbook(str(wb), techs)
        summary = result.summary({v: k for k, v in techs.items()})
        if args.json:
            print(json.dumps(summary, indent=2, default=str))
        else:
            print(f"Database:          {settings.db_path}")
            print(f"Sheets:            {', '.join(summary['sheets'])}")
            print(f"ANDE NOTES sheet:  {summary['notes_sheet'] or 'NOT FOUND'}")
            print(f"Techs with notes:  {len(summary['technicians_with_notes'])}")
            print(f"Certs found:       {summary['certs_found']}")
            print(f"Assignments found: {summary['assignments_found']}")
            for a in summary["assignments_preview"][:40]:
                print(f"  - {a['technician']:<18} {a['start_date']} -> {a['end_date']}  {a['client']:<16} "
                      f"{a['location'][:24]:<24} {a['shift']:<6} {a['method']}")
            if summary["unmatched_names"]:
                print("Not on roster (skipped):", ", ".join(summary["unmatched_names"]))
            for w in summary["warnings"]:
                print("WARNING:", w)
        if args.dry_run:
            print("\nDry run - nothing written.")
            return 0
        applied = apply_import(conn, result, "import-script", replace=not args.keep)
        conn.commit()
        print("\nImported:", json.dumps(applied))
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
