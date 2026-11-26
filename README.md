# Retail-FY

Sales, profit and GST for small Indian retailers (kirana and general stores) — phone and desktop.

- **web/** — Next.js 15 + TypeScript + Tailwind (port 3001)
- **api/** — FastAPI + SQLAlchemy 2 + Alembic (port 8001)
- **Postgres 16**, MinIO (S3) for file storage

Architecture, folder structure and DB schema: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

> Status: **Phase 3** — scaffold, auth, demo data, GST calculator and rate table, manual invoice entry, invoice list,
> P&L analytics (daily / weekly / monthly / Indian FY) with CSV/Excel export, product margins and the dashboard.
> Next: invoice scanning with Gemini (4), the chatbot (5), and PWA/mobile polish + Playwright tests (6).
> Full setup, env-var and deployment docs land in Phase 6.

**How profit is counted:** sales − purchases − expenses for the period, all before GST (cash basis, no stock
adjustment). GST paid to unregistered parties can't be claimed, so it counts as a cost; GST on bills from
GSTIN-registered suppliers is input tax credit. Net GST payable = GST on sales − ITC.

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

Tests: `docker compose exec api pytest` (backend) and `cd web; npm.cmd test` (calculator maths, money formatting).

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
.\.venv\Scripts\python.exe -m app.seed.gst_rates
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

## GST rate table

The rate table lives in `api/app/seed/data/gst_rates.csv` (≈100 common retail items under GST 2.0, with the earlier
rate, a note and Hindi/brand search words). Docker loads it on every API start. To change rates without a deploy,
edit the CSV (row order = display order) and run:

```powershell
docker compose exec api python -m app.seed.gst_rates --as-of 2026-04-01
```

`--prune` also deletes rows that are no longer in the file. Sources: 56th GST Council release (PIB, 3 Sep 2025;
goods from 22 Sep 2025) and the tobacco/pan masala notifications effective 1 Feb 2026. The app tells users to
confirm by HSN on the CBIC site.
