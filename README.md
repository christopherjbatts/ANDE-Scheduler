# ANDE Personnel Scheduler — Acuren Houston Area Operations

A small, deploy-ready web app that replaces the macro-enabled
**2026 Houston Area Operations – Schedule Worksheet – Rev.0.xlsm** for the ANDE Equipment Services team.

* **Backend:** Python 3.11+ · FastAPI · Uvicorn · SQLite (one file, no DB server)
* **Frontend:** plain HTML + CSS + ES-module JavaScript served by the backend. **No build step** — edit a
  `.js`/`.css`/`.html` file, push or upload it, refresh the browser.

| Module | What it does |
|---|---|
| Schedule grid | 14 techs × 55 Monday–Sunday week blocks (Jan 5 2026 → Jan 24 2027) with **END OF WEEK** markers, colour-coded by client, hover/click for full detail, add/edit/delete, jump-to-month / today, phone "Week list" view |
| Daily view | **Daily** button next to **Weekly**: technicians × Mon–Sun of one week (◀ ▶ to change week), or **Single day** / a day tab to focus one day. Click a day cell to assign a task for that day, or extend it to a range of days in the dialog (Single day / Mon–Fri / Whole week shortcuts). Existing weekly assignments show on each day they cover; opening one from the daily view offers **Edit <day> only** / **Clear <day> only**, which splits that day out and leaves the other days unchanged (`POST /api/assignments/{id}/day`). Schema migration 2 adds a date index only; existing data is untouched |
| Login & roles | Username/password, signed HTTP-only cookie. `admin` (everything + users + imports), `lead` (edit schedule/certs/equipment), `viewer` (read-only for field techs) |
| Certifications | Per-tech records (PAUT, TOFD, AUT, UTT, MT, PT, VT, PMI, CWI, ANDE Level III, QUPA, QUTE, ISQ, Ropes/SPRAT, Offshore/BOSIET …), expiry badges (Expired / Expiring < 60 days / Valid), training status, ANDE-notes flags *equipment communication sent* and *equipment list confirmed* |
| Equipment | Inventory (AUT/TOFD/Navi kits, OmniScan units, wedges, cal blocks …), status (Available/Assigned/Calibration/Repair), assign/return to techs, history, "who has what" |
| Filters | Client, method, certification, offshore/ropes, name search, conflicts-only |
| Conflict detection | Flags any tech double-booked on overlapping dates: banner with jump-to links, red-striped cells, warning inside the add/edit form (optionally block saving) |
| Print / export | Print preview that mirrors the call-out sheet (week block, tech rows × Mon–Sun, END OF WEEK divider); Excel call-out export, CSV, full JSON backup + restore |
| Persistence | SQLite with automatic migrations; workbook importer (CLI + admin upload) |

---

## 1. Run it locally (5 minutes)

```bash
cd ande-scheduler
python3 -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                 # then edit .env (see §2)
ENV=development uvicorn app.main:app --reload --port 8000
```

Open <http://localhost:8000>. With `ENV=development` and no `ADMIN_*` variables, a dev login
`admin` / `admin-dev-password` is created **(development only)**. `--reload` restarts the server when a
Python file changes; JS/CSS/HTML changes only need a browser refresh.

> The app reads real environment variables. To load `.env` locally use
> `set -a; source .env; set +a` (macOS/Linux) before `uvicorn`, or set them in your IDE run config.

Run the tests:

```bash
pip install -r requirements-dev.txt
pytest -q
```

---

## 2. Environment variables

| Variable | Required | Purpose |
|---|---|---|
| `SECRET_KEY` | **yes (prod)** | Signs login cookies. Generate: `python -c "import secrets; print(secrets.token_urlsafe(48))"`. If missing in production the app generates one and stores it at `<db folder>/.secret_key` (with a warning). |
| `DATABASE_PATH` | **yes (prod)** | SQLite file. Must be on a **persistent volume/disk** (`/data/ande_scheduler.db` on Railway, `/var/data/ande_scheduler.db` on Render). Default `data/ande_scheduler.db`. `DATABASE_URL=sqlite:////abs/path.db` also accepted. |
| `ADMIN_USERNAME` / `ADMIN_PASSWORD` | **yes** | First admin account, created on first start if it doesn't exist. Later changes are made in the app (Users tab). If no admin exists and these are unset, a random one-time password is printed in the server log. |
| `VIEWER_USERNAME` / `VIEWER_PASSWORD` | optional | Shared read-only login for field techs. |
| `RESET_SEED_PASSWORDS` | optional | `1` for **one** restart to force the two accounts above back to the env passwords (lock-out recovery). Remove afterwards. |
| `PORT` | auto | Railway/Render inject it. Default 8000. |
| `ENV` | optional | `production` (default) or `development` (dev login, `/api/docs`, non-secure cookies). |
| `SESSION_HOURS` | optional | Login lifetime, default `12`. |
| `COOKIE_SECURE` | optional | Default `1` in production (cookies only over HTTPS). Set `0` only for plain-HTTP testing. |
| `BLOCK_CONFLICTS` | optional | `1` = refuse to save a double-booking (HTTP 409) instead of saving and flagging it. |
| `PBKDF2_ITERATIONS` | optional | Password-hash cost, default 310 000. |

Never commit `.env` (it is in `.gitignore`).

---

## 3. Deploy

First put the folder in a **private** GitHub repo:

```bash
cd ande-scheduler
git init && git add . && git commit -m "ANDE scheduler v1"
git branch -M main
git remote add origin https://github.com/<you>/ande-scheduler.git
git push -u origin main
```

### 3a. Railway

1. railway.com → **New Project → Deploy from GitHub repo** → pick the repo. Railway finds the
   `Dockerfile` and builds with it (Railway always uses a Dockerfile when one is present).
2. Service → **Settings → Volumes → Add Volume**, mount path **`/data`**.
3. Service → **Variables**: `SECRET_KEY`, `ADMIN_USERNAME`, `ADMIN_PASSWORD`, (optional `VIEWER_*`).
   `DATABASE_PATH=/data/ande_scheduler.db` is already the Dockerfile default.
4. **Settings → Networking → Generate Domain**. Under **Settings → Deploy** set the health-check path to
   `/api/health`.
5. Open the domain, sign in with the admin account.

`railway.json` is included (Dockerfile builder + `/api/health` health check), but Railway has deprecated
config-as-code files (`railway.json`/`railway.toml`): new services ignore them, so set the health check
and volume in the dashboard as above.

### 3b. Render

1. render.com → **New → Blueprint** → pick the repo. It reads `render.yaml` (web service, Python,
   1 GB disk at `/var/data`, `DATABASE_PATH=/var/data/ande_scheduler.db`, auto-generated `SECRET_KEY`).
2. Enter `ADMIN_USERNAME` / `ADMIN_PASSWORD` (and optional `VIEWER_*`) when prompted.
3. Deploy. Health check is `/api/health`.

**Important:** persistent disks need a paid instance type (the blueprint uses `starter`). On Render's free
plan the SQLite file is wiped on every deploy/restart.

### 3c. Linux VPS (Ubuntu/Debian, systemd + Caddy or nginx)

```bash
sudo adduser --system --group ande
sudo apt install -y python3-venv git
sudo git clone https://github.com/<you>/ande-scheduler.git /opt/ande-scheduler
cd /opt/ande-scheduler
sudo python3 -m venv .venv && sudo .venv/bin/pip install -r requirements.txt
sudo cp .env.example .env && sudo nano .env      # SECRET_KEY, ADMIN_*, DATABASE_PATH=/opt/ande-scheduler/data/ande_scheduler.db
sudo chown -R ande:ande /opt/ande-scheduler && sudo chmod 600 .env
sudo cp deploy/ande-scheduler.service /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now ande-scheduler
```

HTTPS reverse proxy, either:

* **Caddy** (automatic certificates): `sudo apt install caddy`, copy `deploy/Caddyfile` to
  `/etc/caddy/Caddyfile`, change the domain, `sudo systemctl reload caddy`.
* **nginx**: copy `deploy/nginx.conf` to `/etc/nginx/sites-available/ande-scheduler`, link it into
  `sites-enabled`, change the domain, `sudo nginx -t && sudo systemctl reload nginx`, then
  `sudo certbot --nginx -d your.domain`.

### 3d. Any Docker host

```bash
docker build -t ande-scheduler .
docker run -d -p 8000:8000 -v ande-data:/data \
  -e SECRET_KEY=... -e ADMIN_USERNAME=... -e ADMIN_PASSWORD=... ande-scheduler
```

---

## 4. Fast update workflow

| Host | How to ship a change |
|---|---|
| Railway / Render | `git add -A && git commit -m "tweak" && git push` → auto-deploys in ~1–2 min. The database on the volume/disk is untouched. |
| VPS (git) | `ssh vps 'cd /opt/ande-scheduler && sudo -u ande git pull && sudo systemctl restart ande-scheduler'` |
| VPS (drag-and-drop) | Upload the changed file(s) over SFTP/SCP (WinSCP, FileZilla, `scp static/js/grid.js vps:/opt/ande-scheduler/static/js/`). **Frontend files (`static/…`) are live immediately — just refresh the browser.** Python files need `sudo systemctl restart ande-scheduler`. |
| New Python package | Add it to `requirements.txt`, then push (Railway/Render rebuild) or `.venv/bin/pip install -r requirements.txt` + restart on the VPS. |

Static files are served with `Cache-Control: no-cache`, so browsers pick up edits right away.

**Back up before big changes:** Import / Backup → *Download JSON backup* (also restorable there).
On a VPS you can also copy the `.db` file while the app is stopped, or use
`sqlite3 data/ande_scheduler.db ".backup backup.db"` while it runs.

---

## 5. Importing the Rev.0 workbook

The roster ships pre-loaded; **schedule assignments come from the workbook** (none are invented).

**In the app (admin):** Import / Backup → choose the `.xlsm` → **Preview** → check the table → **Import**.

**From the command line:**

```bash
source .venv/bin/activate
python scripts/import_workbook.py "2026 Houston Area Operations - Schedule Worksheet - Rev.0.xlsm" --dry-run
python scripts/import_workbook.py "2026 Houston Area Operations - Schedule Worksheet - Rev.0.xlsm"
# options: --db /data/ande_scheduler.db   --keep (don't replace a previous import)   --json
```

What it reads (`app/services/workbook_import.py`):

* **ANDE NOTES** tab: the header row with a *Name/Tech* column; columns containing *Cert/Qual/Third*,
  *Comm*, *Confirm/Equipment List*, *Equip*, *Notes* … become third-party cert records, the two equipment
  flags and the tech's ANDE notes.
* **Call-out grid** (any other sheet): the row with the most dates is the date header; rows whose first
  cells hold a roster name are tech rows; identical text in consecutive day/week columns becomes one
  assignment. Client, shift (Days/Nights), method and crew size are parsed from the text, and the **raw
  cell text is always kept in the notes**. Names not on the 14-person roster are listed and skipped.
* Formulas are read from Excel's cached values, so save the workbook in Excel before importing. Macros
  are ignored.
* Re-importing replaces only rows created by a previous import; hand-entered rows are kept.

If the real workbook's layout trips the parser, adjust the keyword lists at the top of that file (or send
the preview output) — it's a single, self-contained module.

---

## 6. Where to change things

```
ande-scheduler/
├── app/
│   ├── config.py              ← client colours, methods, cert types, equipment categories, date range, env vars
│   ├── seed_data.py           ← the 14-tech roster seed (used only on an empty DB)
│   ├── db.py                  ← SQLite schema + MIGRATIONS list + seeding
│   ├── auth.py                ← PBKDF2 password hashing, signed session cookie, require_auth/editor/admin
│   ├── main.py                ← app factory, security headers, CSRF check, static files
│   ├── deps.py                ← per-request DB connection
│   ├── routes/                ← auth, meta, technicians, assignments, certifications, equipment, export, users
│   └── services/              ← conflicts.py, weeks.py, exporter.py, workbook_import.py
├── static/
│   ├── index.html, login.html
│   ├── css/styles.css         ← theme variables at the top (navy #012B5D)
│   ├── css/print.css          ← call-out print layout
│   └── js/                    ← api, state, util, filters, grid, daily, modals, certs, equipment, users, print, app, login
├── scripts/import_workbook.py, scripts/manage_users.py
├── tests/                     ← pytest suite
├── deploy/                    ← systemd unit, Caddyfile, nginx.conf
├── Dockerfile, Procfile, railway.json, render.yaml, requirements*.txt, .env.example
```

* **New client / colour:** add a line to `CLIENTS` in `app/config.py` (aliases help the importer), restart.
* **New cert type / method / equipment category:** edit the lists in `app/config.py`, restart.
* **Add a technician:** Certifications tab → **+ Tech** (lead/admin). Deactivate = admin. Seed file is only for a brand-new DB.
* **Schema change:** append a new SQL string to `MIGRATIONS` in `app/db.py` (never edit old ones); it runs at the next start.
* **New API endpoint:** add a function in the matching `app/routes/*.py` (or a new module included in `main.py`).
* **UI tweak:** edit the matching file in `static/js/` — each tab has its own module.

### Lock-out recovery

* Railway/Render shell or VPS: `python scripts/manage_users.py set-password <username>`
* Or set `ADMIN_PASSWORD` + `RESET_SEED_PASSWORDS=1`, restart once, then remove `RESET_SEED_PASSWORDS`.

---

## 7. Security notes

* Every page and API call except `/login`, `/api/health` and static assets requires a valid session.
* Passwords: PBKDF2-HMAC-SHA256 (310k iterations, per-user salt). Min length 10.
* Sessions: signed, HTTP-only, `SameSite=Lax`, `Secure` in production; invalidated on password reset,
  role change or account disable.
* State-changing API calls must send `X-Requested-With: ande-scheduler` (CSRF defence; the frontend does this).
* Failed logins are throttled (8 per 15 min per IP + username).
* All changes are written to an audit log (Import / Backup → Recent activity).
* Run a single app process (the default). SQLite + one Uvicorn worker is plenty for this team; the login
  throttle is in-memory per process.
