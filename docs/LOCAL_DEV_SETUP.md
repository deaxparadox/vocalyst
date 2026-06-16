# Fully-Isolated Local Development Setup

This guide migrates your machine from the **current remote setup** (Cursor
port-forwards to a shared AWS environment) to a **fully-local, isolated**
development stack. No application logic is changed — only infrastructure and
local dev configuration.

---

## 1. Audit — what you are connected to today

Cursor (`Cursor.exe`) port-forwards remote AWS services to your `localhost`.
The host-run backend then talks to those remote services through the tunnels:

| Local port | Service              | Actually hosted on            |
| ---------- | -------------------- | ----------------------------- |
| `20190`    | PostgreSQL           | Remote (Docker `172.18.0.2`)  |
| `20193`    | Redis                | Remote AWS (`...-aws x86_64`) |
| `7880`     | LiveKit              | Remote                        |
| `8001`     | Remote backend       | Remote                        |
| `5173`     | Remote frontend      | Remote                        |
| `110/143`  | Mail (POP3/IMAP)     | Remote                        |
| `9000`     | (S3/MinIO-style)     | Remote                        |

Evidence the current DB/broker are remote:

- Redis `INFO server` → `os: Linux 7.0.0-1004-aws x86_64`
- Celery worker node → `celery@ip-172-31-5-185` (AWS EC2 internal hostname)
- Postgres `inet_server_addr()` → `172.18.0.2` (Docker bridge on the remote host)
- Production-scale data: ~1,166 users / ~1,156 organizations

> Verify any time with: `python scripts/verify_local_only.py` (from `backend/`).

---

## 2. Configuration locations

| Concern             | Where                                                            |
| ------------------- | --------------------------------------------------------------- |
| Active env (secrets)| `backend/.env`  *(currently remote-pointing; gitignored)*       |
| Settings + defaults | `backend/config/settings.py` (`env_file=".env"`)                |
| Existing dev stack  | `backend/docker-compose.yml` *(ports collide w/ forwards)*      |
| **New local stack** | `backend/docker-compose.local.yml`  ← created                   |
| **New local env**   | `backend/.env.local`  ← created                                 |
| **Verifier**        | `backend/scripts/verify_local_only.py`  ← created               |
| Celery wiring       | `backend/modules/campaign/celery_app.py` (broker = `REDIS_URL`) |
| External services   | OpenAI, ElevenLabs, Deepgram, LiveKit, Twilio, AWS S3, Google, SMTP/IMAP |

---

## 3. What was created

- **`backend/docker-compose.local.yml`** — self-contained Postgres, Redis,
  LiveKit (dev), Celery worker + beat. Host ports are offset so they do **not**
  collide with the Cursor forwards:

  | Service  | Container | Host (local) |
  | -------- | --------- | ------------ |
  | Postgres | 5432      | **55432**    |
  | Redis    | 6379      | **56379**    |
  | LiveKit  | 7880/1/2  | **17880/1/2**|

  Celery containers reach the DB/broker by **service name** (`postgres:5432`,
  `redis:6379`) via `environment:` overrides, and reach the host backend via
  `host.docker.internal:8000`. The worker uses a unique node name
  (`-n local-worker@%h`) so the `DuplicateNodenameWarning` disappears.

- **`backend/.env.local`** — points DB/Redis/LiveKit at the local stack and
  leaves **all third-party API keys blank** (no remote calls). Real outbound
  calling is disabled (`CAMPAIGN_TELEPHONY_DIALING_ENABLED=false`).

- **`backend/scripts/verify_local_only.py`** — fails (exit 1) if anything still
  points at remote/AWS; passes (exit 0) when fully local.

---

## 4. Prerequisite — install Docker Desktop

Docker is **not currently installed** on this machine (no `docker` CLI, no
Docker Desktop binary). Install it first:

1. Download Docker Desktop for Windows:
   https://www.docker.com/products/docker-desktop/
2. Install, reboot if prompted, and launch Docker Desktop.
3. Confirm in a new terminal:

   ```powershell
   docker --version
   docker compose version
   ```

---

## 5. Step-by-step migration

Run from `backend/` unless noted.

### Step 1 — Stop the remote tunnels (avoid port confusion)

In Cursor's **Ports** panel, stop the forwards for `20190`, `20193`, `7880`
(and `8001`, `5173`, `9000`, `110`, `143` if present). The local stack uses
different ports, so this is mainly to prevent accidentally hitting remote.

### Step 2 — Back up the current (remote) env and switch to local

```powershell
Copy-Item .env .env.remote.bak    # keep the remote config safe
Copy-Item .env.local .env         # activate local-only config
```

> `.env.remote.bak` and `.env.local` are gitignored.

### Step 3 — Start the local infrastructure

```powershell
docker compose -f docker-compose.local.yml up -d --build
docker compose -f docker-compose.local.yml ps
```

Wait until `postgres` and `redis` are `healthy`.

### Step 4 — Create the schema in the fresh local DB

```powershell
.\venv\Scripts\Activate.ps1
alembic upgrade head
```

This builds all 28 tables in your **empty local** Postgres.

### Step 5 — Run the backend against local services

```powershell
uvicorn main:app --reload --port 8000
```

Health check: http://localhost:8000/api/v1/health → `{"status":"ok"}`

### Step 6 — Run the frontend

```powershell
cd ..\frontend
npm run dev      # http://localhost:20198  (Vite proxies /api to :8000)
```

---

## 6. Verify no remote / AWS connection remains

```powershell
# from backend/, with venv active and the local backend running
python scripts/verify_local_only.py
```

Expected after cutover:

```
DATABASE_URL host : localhost
REDIS_URL    host : localhost
Redis server OS   : Linux ... (NOT aws)
Celery workers    : ['local-worker@...']
RESULT: OK - backend is wired to local-only infrastructure.
```

Additional manual checks:

```powershell
# No established connections to the old forwarded ports
Get-NetTCPConnection -State Established |
  Where-Object { $_.RemotePort -in 20190,20193,7880 }

# Local containers are the ones serving the DB/broker
docker compose -f docker-compose.local.yml ps

# Row counts should be ~0 on a fresh local DB (proves it's not production)
```

---

## 7. Optional — local Celery only

`celery-worker` + `celery-beat` already run in `docker-compose.local.yml`
against the local Redis. To watch them:

```powershell
docker compose -f docker-compose.local.yml logs -f celery-worker celery-beat
```

If you prefer to run Celery on the host instead of in Docker, use a unique node
name to avoid the duplicate-node warning:

```powershell
celery -A modules.campaign.celery_app:celery_app worker -l info -n local-worker@%h
```

---

## 8. Rollback to the remote setup

```powershell
docker compose -f docker-compose.local.yml down        # add -v to wipe local data
Copy-Item .env.remote.bak .env                          # restore remote config
```

Re-enable the Cursor port forwards, and the backend talks to remote again.

---

## Notes & cautions

- **Do not** run `alembic upgrade/downgrade` while `.env` points at the remote
  tunnels — it would alter the shared/production database.
- The local stack starts with an **empty** database. Create a user via the
  app's signup/registration flow (or a seed script) after migrating.
- All external integrations (OpenAI, ElevenLabs, Deepgram, Twilio, AWS S3,
  Google, SMTP/IMAP) are disabled in `.env.local`. Fill in a specific key only
  if you intentionally want to exercise that integration locally.
- No application code was modified — only infra files and local env/config.
