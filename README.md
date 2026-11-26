# Retail-FY

Sales, profit and GST for small Indian retailers (kirana and general stores) — phone and desktop.

- **web/** — Next.js 15 + TypeScript + Tailwind (port 3001)
- **api/** — FastAPI + SQLAlchemy 2 + Alembic (port 8001)
- **Postgres 16**, MinIO (S3) for file storage

Architecture, folder structure and DB schema: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

> Status: **Phase 1** — scaffold, schema + migrations, auth, demo data, app shell. Later phases add the GST
> calculator and rate table, invoices + P&L analytics + dashboard, invoice scanning with Gemini, the chatbot, and
> PWA/mobile polish. (Full setup, env-var and deployment docs land in Phase 6.)

## Run with Docker (recommended)

Needs Docker Desktop (Windows: WSL 2 backend).

```powershell
copy .env.example .env
docker compose up --build
```

Then, in a second terminal, load the demo shop:

```powershell
docker compose exec api python -m app.seed.demo
```

Open http://localhost:3001 and sign in with **demo@retailfy.test** / **demo-kirana-2026**
(a local demo account created by the seed script). API docs: http://localhost:8001/docs.

Run the backend tests: `docker compose exec api pytest`

## Run without Docker (Windows)

Windows Smart App Control blocks some compiled Python packages (psycopg, SQLAlchemy 2.1's extensions), so the
native setup uses SQLAlchemy 2.0 (pure-Python fallback), the pure-Python `pg8000` driver and an embedded Postgres 16
from the `pgserver` package.

```powershell
cd api
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install "sqlalchemy>=2.0.36,<2.1" "fastapi>=0.115,<1" uvicorn alembic "pydantic>=2.9,<3" "pydantic-settings>=2.7" email-validator pyjwt argon2-cffi python-multipart pytest httpx pg8000 pgserver
.\.venv\Scripts\python.exe scripts\local_db.py start
$env:DATABASE_URL = "postgresql+pg8000://retailfy:retailfy@localhost:5433/retailfy"
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\python.exe -m app.seed.demo
.\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8001 --reload
```

```powershell
cd web
npm.cmd install
$env:API_INTERNAL_URL = "http://localhost:8001"; npm.cmd run dev -- -p 3001
```

Tests: `$env:TEST_DATABASE_URL = "postgresql+pg8000://retailfy:retailfy@localhost:5433/retailfy_test"; .\.venv\Scripts\python.exe -m pytest`

## Demo data

`python -m app.seed.demo` creates *Shree Ganesh Kirana Stores* (Pune, Maharashtra) with ~5 months of data ending
today: ~30 walk-in bills a day (busier on weekends, Ganesh Chaturthi, Navratri and Diwali), twice-weekly restocking
from three distributors (one in Gujarat → IGST), and monthly rent, salary, internet, packaging and electricity.
`--reset` deletes and recreates it.
