#!/usr/bin/env python3
"""
Emergency account tool (run on the server / Railway shell / Render shell).

    python scripts/manage_users.py list
    python scripts/manage_users.py set-password <username>          # prompts for the new password
    python scripts/manage_users.py create <username> <admin|lead|viewer>
    python scripts/manage_users.py disable <username>
"""
from __future__ import annotations

import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.auth import hash_password  # noqa: E402
from app.config import ROLES, load_settings  # noqa: E402
from app.db import connect, init_db, now_iso  # noqa: E402


def _pw() -> str:
    a = getpass.getpass("New password (min 10 chars): ")
    if len(a) < 10 or a != getpass.getpass("Repeat: "):
        sys.exit("Passwords too short or do not match.")
    return a


def main(argv):
    if not argv:
        sys.exit(__doc__)
    s = load_settings()
    init_db(s)
    conn = connect(s.db_path)
    cmd, rest = argv[0], argv[1:]
    if cmd == "list":
        for r in conn.execute("SELECT username, role, active FROM users ORDER BY username"):
            print(f"{r['username']:<24} {r['role']:<7} {'active' if r['active'] else 'DISABLED'}")
    elif cmd == "set-password" and rest:
        cur = conn.execute("UPDATE users SET password_hash=?, active=1, session_version=session_version+1, updated_at=? WHERE username=?",
                           (hash_password(_pw(), s.pbkdf2_iterations), now_iso(), rest[0]))
        print("Updated." if cur.rowcount else "No such user.")
    elif cmd == "create" and len(rest) == 2 and rest[1] in ROLES:
        ts = now_iso()
        conn.execute("INSERT INTO users (username, display_name, password_hash, role, created_at, updated_at) VALUES (?,?,?,?,?,?)",
                     (rest[0], rest[0], hash_password(_pw(), s.pbkdf2_iterations), rest[1], ts, ts))
        print("Created.")
    elif cmd == "disable" and rest:
        cur = conn.execute("UPDATE users SET active=0, session_version=session_version+1 WHERE username=?", (rest[0],))
        print("Disabled." if cur.rowcount else "No such user.")
    else:
        sys.exit(__doc__)
    conn.commit()
    conn.close()


if __name__ == "__main__":
    main(sys.argv[1:])
