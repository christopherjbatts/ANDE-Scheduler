"""
Central configuration.

Everything Chris is likely to tweak lives here:
  * environment variables (secrets, DB location, port)
  * the client colour palette used on the schedule grid
  * dropdown lists (methods, cert types, equipment categories, shifts ...)
  * the schedule date range

Edit the lists below, push / upload the file, restart -> done. No build step.
"""
from __future__ import annotations

import logging
import os
import secrets
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

log = logging.getLogger("ande.config")

BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"

# ---------------------------------------------------------------------------
# Schedule date range: Monday 5 Jan 2026 -> Sunday 24 Jan 2027 (55 week blocks)
# ---------------------------------------------------------------------------
SCHEDULE_START = date(2026, 1, 5)   # must be a Monday
SCHEDULE_WEEKS = 104                # last block = Mon 27 Dec 2027 - Sun 2 Jan 2028 (covers all of 2027)

# ---------------------------------------------------------------------------
# Client colour palette. `aliases` are upper-case keywords used by the workbook
# importer to recognise a client inside free text. Add / recolour freely.
# ---------------------------------------------------------------------------
CLIENTS: list[dict] = [
    {"name": "Enterprise",    "color": "#1F6FB2", "text": "#FFFFFF", "aliases": ["ENTERPRISE", "EPD"]},
    {"name": "Exxon/XOM",     "color": "#C8102E", "text": "#FFFFFF", "aliases": ["EXXON", "XOM", "EXXONMOBIL"]},
    {"name": "Lyondell CVO",  "color": "#2E8B57", "text": "#FFFFFF", "aliases": ["LYONDELL", "LYB"]},
    {"name": "Grizzly Oneok", "color": "#8B5A2B", "text": "#FFFFFF", "aliases": ["GRIZZLY", "ONEOK"]},
    {"name": "Ohmstede CVO",  "color": "#6A3D9A", "text": "#FFFFFF", "aliases": ["OHMSTEDE"]},
    {"name": "Linde",         "color": "#0097A7", "text": "#FFFFFF", "aliases": ["LINDE"]},
    {"name": "PIC",           "color": "#F2A900", "text": "#1B1B1B", "aliases": ["PIC"]},
    {"name": "NTP",           "color": "#E0607E", "text": "#FFFFFF", "aliases": ["NTP"]},
    {"name": "BASF",          "color": "#21A0D2", "text": "#FFFFFF", "aliases": ["BASF"]},
    {"name": "Shell",         "color": "#FBCE07", "text": "#1B1B1B", "aliases": ["SHELL"]},
    {"name": "CITGO",         "color": "#D35400", "text": "#FFFFFF", "aliases": ["CITGO"]},
    {"name": "Valero",        "color": "#00577D", "text": "#FFFFFF", "aliases": ["VALERO"]},
    {"name": "CPChem",        "color": "#5B8C2A", "text": "#FFFFFF", "aliases": ["CPCHEM", "CHEVRON PHILLIPS"]},
    {"name": "PEMEX",         "color": "#00684A", "text": "#FFFFFF", "aliases": ["PEMEX", "DEER PARK"]},
    {"name": "Training/PTO",  "color": "#9AA5B1", "text": "#1B1B1B", "aliases": ["TRAINING", "PTO", "VACATION", "HOLIDAY", "OFF"]},
    {"name": "BP",            "color": "#007F00", "text": "#FFFFFF", "aliases": ["BP"]},
    {"name": "Capital Project","color": "#4338CA", "text": "#FFFFFF", "aliases": ["CAPITAL PROJECT"]},
    {"name": "FMC",           "color": "#A21CAF", "text": "#FFFFFF", "aliases": ["FMC"]},
    {"name": "Muller",        "color": "#C8E58C", "text": "#1B1B1B", "aliases": ["MULLER"]},
    {"name": "Vertex",        "color": "#5EEAD4", "text": "#1B1B1B", "aliases": ["VERTEX"]},
    {"name": "Other",         "color": "#52606D", "text": "#FFFFFF", "aliases": []},
]
DEFAULT_CLIENT_COLOR = {"color": "#52606D", "text": "#FFFFFF"}

# Methods offered in the assignment form / method filter
METHODS = ["PAUT", "TOFD", "AUT", "AUTC", "UT", "UTT", "UTSW", "HT-PAUT", "TFM", "FractureM", "Mskip", "AUTC Asst.",
           "MT", "PT", "VT", "PMI", "GUL", "RT"]

# Certification / qualification types available in the cert tracker
CERT_TYPES = [
    "PAUT", "TOFD", "AUT", "AUTC", "UT", "UTT", "UTSW", "HT-PAUT", "TFM", "FractureM", "Mskip", "AUTC Asst.", "MT", "PT", "VT", "PMI", "GUL",
    "CWI", "ANDE Level III", "ASNT Level III", "ACCP",
    "QUPA", "QUTE", "QUSE-PA", "ISQ",
    "Ropes/SPRAT", "Offshore/BOSIET", "TWIC", "Other",
]
# Cert types shown in the schedule-grid certification filter
CERT_FILTERS = ["QUPA", "QUTE", "ISQ", "CWI", "ANDE Level III", "ACCP", "Ropes/SPRAT", "Offshore/BOSIET"]

TRAINING_STATUSES = ["Current", "In Training", "Pending Exam", "Renewal Due", "Expired", "On File - Verify Dates"]
EXPIRING_SOON_DAYS = 60

SHIFTS = ["Days", "Nights", "Days/Nights"]

EQUIPMENT_CATEGORIES = [
    "AUT Kit", "TOFD Kit", "Navi Kit", "OmniScan Unit", "PAUT Probe", "Wedge",
    "Calibration Block", "UT Flaw Detector", "Thickness Gauge", "Scanner",
    "Encoder", "Cable", "Couplant System", "Other",
]
EQUIPMENT_STATUSES = ["Available", "Assigned", "Calibration", "Repair"]

ROLES = ["admin", "lead", "viewer"]
EDITOR_ROLES = {"admin", "lead"}


def _bool(v: str | None, default: bool = False) -> bool:
    if v is None or v == "":
        return default
    return v.strip().lower() in ("1", "true", "yes", "on")


def _resolve_db_path() -> Path:
    p = os.getenv("DATABASE_PATH", "").strip()
    if not p:
        url = os.getenv("DATABASE_URL", "").strip()
        if url.startswith("sqlite:///"):
            p = url[len("sqlite:///"):]
        elif url:
            log.warning("DATABASE_URL=%r is not a sqlite:/// URL; only SQLite is supported. "
                        "Falling back to the default path.", url)
    path = Path(p) if p else BASE_DIR / "data" / "ande_scheduler.db"
    if not path.is_absolute():
        path = BASE_DIR / path
    return path


@dataclass
class Settings:
    env: str = "production"
    db_path: Path = field(default_factory=lambda: BASE_DIR / "data" / "ande_scheduler.db")
    secret_key: str = ""
    admin_username: str | None = None
    admin_password: str | None = None
    viewer_username: str | None = None
    viewer_password: str | None = None
    reset_seed_passwords: bool = False
    session_max_age: int = 12 * 3600
    cookie_secure: bool = True
    pbkdf2_iterations: int = 310_000
    block_conflicts: bool = False

    @property
    def is_dev(self) -> bool:
        return self.env in ("development", "dev", "local", "test")


def load_settings() -> Settings:
    env = os.getenv("ENV", "production").strip().lower()
    s = Settings(env=env, db_path=_resolve_db_path())
    s.admin_username = os.getenv("ADMIN_USERNAME") or None
    s.admin_password = os.getenv("ADMIN_PASSWORD") or None
    s.viewer_username = os.getenv("VIEWER_USERNAME") or None
    s.viewer_password = os.getenv("VIEWER_PASSWORD") or None
    s.reset_seed_passwords = _bool(os.getenv("RESET_SEED_PASSWORDS"))
    s.session_max_age = int(float(os.getenv("SESSION_HOURS", "12")) * 3600)
    s.cookie_secure = _bool(os.getenv("COOKIE_SECURE"), default=not s.is_dev)
    s.pbkdf2_iterations = int(os.getenv("PBKDF2_ITERATIONS", "310000"))
    s.block_conflicts = _bool(os.getenv("BLOCK_CONFLICTS"))

    key = os.getenv("SECRET_KEY", "").strip()
    if not key:
        if s.is_dev:
            key = "dev-only-insecure-secret-key-change-me"
            log.warning("SECRET_KEY not set - using the development fallback key (ENV=%s).", env)
        else:
            # Persist a generated key next to the database so sessions survive restarts.
            key_file = s.db_path.parent / ".secret_key"
            key_file.parent.mkdir(parents=True, exist_ok=True)
            if key_file.exists():
                key = key_file.read_text().strip()
            else:
                key = secrets.token_urlsafe(48)
                key_file.write_text(key)
                try:
                    key_file.chmod(0o600)
                except OSError:
                    pass
            log.warning("SECRET_KEY not set - generated one and stored it at %s. "
                        "Set SECRET_KEY in your host's environment for production.", key_file)
    s.secret_key = key
    return s
