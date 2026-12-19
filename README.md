# Retail-FY

**A Semi-Automated GST and Profit Analytics System using AI and Machine Learning**

Sales, profit and GST for small Indian retailers — kirana and general stores — on a phone or a laptop.

**Live demo: https://retail-fy.vercel.app** — sign in as **demo@retailfy.test** / **demo-kirana-2026** (a shared demo
shop, rebuilt with fresh data every day, so feel free to add, edit and delete; the API is on a free plan, so the
first load after a quiet spell can take up to a minute).

- **Scan any bill** (photo, PDF, Excel/CSV, Word, text): Gemini reads it, the app checks GST maths and GSTINs, you
  review and save.
- **Profit & loss** by day, week, month and Indian financial year, with product margins, CSV/Excel export and a
  dashboard that leads with the month's result.
- **Sales forecast** (machine learning): expected units per product for the next 7 days on the dashboard, from
  gradient-boosted trees trained on the shop's own sales, weekdays and festival weeks, with its measured error shown
  beside two simple baselines.
- **Inventory**: stock in hand per product worked out from the saved bills (bought − sold + adjustments for opening
  stock, damage and counts), its value at cost, and *days left* from the sales forecast, so products about to run out
  are flagged.
- **GST** calculator and a GST 2.0 rate table for ~100 common retail items.
- **Assistant** for GST, profit, stock and loans that answers from the shop's own numbers, in English, Hindi or
  Hinglish, and answers GST rule questions from official GST Council and CBIC documents with citations (RAG).
- **Email check and "forgot password"**: a link is emailed on sign-up and on request (works once, expires).
- **Two-step login** (optional, in Settings): a code from Google Authenticator or any authenticator app after the
  password, with one-use backup codes for a lost phone.
- Installable as an app (PWA), dark mode, works at 360 px and up.

| Part | Stack |
|---|---|
| `web/` | Next.js 15 (App Router) · TypeScript · Tailwind 4 · Recharts · PWA |
| `api/` | FastAPI · SQLAlchemy 2 · Alembic · Pydantic v2 · Python 3.12 |
| Data | PostgreSQL 16+ · S3-compatible storage (MinIO locally) |
| Hosting | Vercel (web) · Render (API, Docker) · Neon (Postgres) — see §6 |
| AI | Google Gemini via `google-genai` (invoice extraction + chat with function calling) · Tesseract OCR fallback |

Architecture, folder layout and database schema: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

Project presentation (15 slides, PowerPoint): [docs/Retail-FY.pptx](docs/Retail-FY.pptx).

What every screen does and how it works (20-page PDF): [docs/Retail-FY-page-by-page-guide.pdf](docs/Retail-FY-page-by-page-guide.pdf).

## Screenshots

| Dashboard | Next 7 days forecast |
|---|---|
| ![Dashboard with the month's profit, sales, GST and a 6-month chart](docs/screenshots/dashboard.png) | ![Expected sales per product for the next 7 days](docs/screenshots/forecast.png) |
| **Assistant** | **Sales & profit** |
| ![Assistant answering GST rate and GST payable questions from the shop's data](docs/screenshots/assistant.png) | ![Profit and loss by month with CSV and Excel export](docs/screenshots/sales.png) |
| **Inventory** | **GST calculator** |
| ![Stock in hand per product with days left from the forecast, low-stock products first](docs/screenshots/inventory.png) | ![GST calculator splitting a price into CGST and SGST](docs/screenshots/calculator.png) |

<p align="center"><img src="docs/screenshots/mobile.png" width="260" alt="Dashboard on a phone"></p>

---

## 1. Run it with Docker (recommended)

Needs Docker Desktop (on Windows, with the WSL 2 backend).

```powershell
copy .env.example .env        # then put your GEMINI_API_KEY in .env (optional — see §4)
docker compose up --build
```

```powershell
docker compose exec api python -m app.seed.demo     # demo kirana store, ~5 months of data
```

| What | Where |
|---|---|
| App | http://localhost:3001 — sign in as **demo@retailfy.test** / **demo-kirana-2026** (local demo account) |
| API docs | http://localhost:8001/docs |
| MinIO console | http://localhost:9001 (retailfy / retailfy-dev-secret) |
| Postgres | localhost:5433, user/password/db `retailfy` |

The API container migrates the database on every start and loads the GST rate table the first time. Host ports avoid 3000/8000
so another app can run alongside.

## 2. Run it without Docker (Windows)

Windows Smart App Control blocks some compiled Python packages (psycopg, SQLAlchemy 2.1's extensions). The native setup
therefore uses SQLAlchemy 2.0 (pure-Python fallback), the pure-Python `pg8000` driver, and an embedded Postgres 16 from
the `pgserver` package. Needs Python 3.11+ and Node 20+.

**Day to day:** after the one-time setup below, double-click **`Start Retail-FY.bat`**. It starts the database, the
API (reading `.env`) and the web app in their own windows, waits until the app answers and opens http://localhost:3001.

```powershell
cd api
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install "sqlalchemy>=2.0.36,<2.1" "fastapi>=0.115,<1" uvicorn alembic "pydantic>=2.9,<3" "pydantic-settings>=2.7" email-validator pyjwt argon2-cffi segno python-multipart openpyxl pillow pillow-heif pdfplumber pytesseract python-docx xlrd google-genai boto3 scikit-learn pytest httpx pg8000 pgserver
.\.venv\Scripts\python.exe scripts\local_db.py start          # Postgres on 127.0.0.1:5433
$env:DATABASE_URL = "postgresql+pg8000://retailfy:retailfy@localhost:5433/retailfy"
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m app.seed.gst_rates
.\.venv\Scripts\python.exe -m app.seed.demo
$env:GEMINI_API_KEY = "your-key"                              # only needed for the next line's embeddings
.\.venv\Scripts\python.exe -m app.knowledge.ingest           # official GST documents for the assistant (~4 min once)
.\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8001 --reload
```

```powershell
cd web
npm.cmd install
$env:API_INTERNAL_URL = "http://localhost:8001"; npm.cmd run dev -- -p 3001
```

To use Gemini natively, set `GEMINI_API_KEY` (and the other AI variables) in the same PowerShell window before starting
uvicorn.

## 3. Environment variables

The API reads these from the environment (Docker Compose loads `.env`). Defaults are for local development.

| Variable | Default | Notes |
|---|---|---|
| `APP_NAME` | `Retail-FY` | Name used by the API (the web app's name is `APP_NAME` in `web/src/lib/brand.ts`). |
| `ENVIRONMENT` | `dev` | `prod` refuses to start without a real `JWT_SECRET` and `COOKIE_SECURE=true`, and hides `/docs`. |
| `DATABASE_URL` | local Postgres | `postgres://…` URLs from hosts are accepted and given the `psycopg` driver. |
| `JWT_SECRET` | dev-only value | 32+ random characters in production. |
| `JWT_EXPIRE_MINUTES` | `10080` | Sign-in lasts 7 days. |
| `COOKIE_SECURE` | `false` | `true` in production (HTTPS). |
| `ALLOWED_ORIGINS` | `http://localhost:3001` | Comma-separated web origins allowed to POST/PUT/DELETE (CSRF guard). |
| `APP_URL` | `http://localhost:3001` | Web app address, for links in emails. |
| `SMTP_HOST` / `SMTP_PORT` / `SMTP_USER` / `SMTP_PASSWORD` / `MAIL_FROM` | empty / `587` | Email for "forgot password" and the email check (any SMTP provider, e.g. Brevo's free plan). Empty host: nothing is sent; in dev the email is printed in the API console. |
| `STORAGE_BACKEND` | `local` | `local` (folder `UPLOAD_DIR`) or `s3`. |
| `UPLOAD_DIR` | `./uploads` | Local storage folder. |
| `MAX_UPLOAD_MB` / `MAX_FILES_PER_UPLOAD` | `20` / `10` | Upload limits. |
| `S3_ENDPOINT_URL`, `S3_BUCKET`, `S3_ACCESS_KEY`, `S3_SECRET_KEY`, `S3_REGION` | MinIO values | Any S3-compatible service (AWS S3, Cloudflare R2, MinIO). |
| `LLM_PROVIDER` | `gemini` | `none` turns AI off (scans become manual entry; the assistant is disabled). |
| `GEMINI_API_KEY` | — | From https://aistudio.google.com/apikey. Never commit it. |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | Answered every request in under 1 s in Nov 2026 tests, while 3.5/3.8-flash were often overloaded (503) or hung; check https://ai.google.dev/gemini-api/docs/models. |
| `GEMINI_FALLBACK_MODELS` | `gemini-4-hydrogen,gemini-3.5-flash` | Tried at once if the main model is overloaded or out of quota. |
| `GEMINI_THINKING_LEVEL` | `low` | Fast enough for a bill in a few seconds; dropped automatically if a model rejects it. |
| `OCR_FIRST` / `TESSERACT_CMD` | `false` / — | OCR photos locally and send text to Gemini (cheaper); path to `tesseract` if not on PATH. |

The web app needs one variable: **`API_INTERNAL_URL`** — where Next.js forwards `/api/*` (e.g. `http://api:8000` in
Docker, `https://your-api.onrender.com` in production). It is read at build time.

## 4. Demo data, GST rates and AI

- `python -m app.seed.demo [--reset] [--days N]` creates *Shree Ganesh Kirana Stores* (Pune) with ~5 months of data ending today
  (or only the last N days, e.g. `--days 21` to show the forecast's minimum history):
  ~30 bills a day with festival peaks, twice-weekly restocking from three distributors (one in Gujarat → IGST) and
  monthly rent, salary, internet, packaging and electricity.
- `python -m app.seed.gst_rates [--as-of YYYY-MM-DD] [--prune]` loads `api/app/seed/data/gst_rates.csv` (GST 2.0 from
  the 56th GST Council release; tobacco/pan masala from 1 Feb 2026). Edit the CSV and re-run to update rates without a
  deploy; row order is display order.
- `python -m app.knowledge.ingest [--no-embed]` loads the official GST documents in `api/knowledge/` (listed in
  `sources.json`) for the assistant's document search. Re-running skips unchanged files. Without an AI key, or with
  `--no-embed`, passages are stored for keyword search only. `python -m app.knowledge.evaluate` measures the search.
- **Gemini free tier** allows about 20 requests per model per day. A scanned bill uses 1; a chat answer that looks
  something up uses 2. The fallback models stretch this for a demo, but a shop using the app daily needs a billed key.

### How scanning works

1. Type detected from the file's content; photos re-encoded without EXIF (GPS removed); HEIC → JPEG.
2. Text PDFs → text; scanned PDFs sent to Gemini as PDF; photos rotated and resized to ≤1800 px; Excel/CSV → CSV text;
   Word → text.
3. Gemini structured output (`response_schema` = `ExtractedInvoice`) in a background job.
4. Checks: your GSTIN/name decides sale vs purchase; states decide CGST+SGST vs IGST; GSTIN checksum; date sanity;
   GST-inclusive prices converted; totals recomputed and compared with the printed total (>1 % warns, ≤ ₹1 becomes
   round-off).
5. Review screen beside the original; nothing is saved until you press Save.

### How the assistant works

Eight tools — `get_pl`, `top_products`, `product_margins`, `find_invoices`, `stock_levels`, `gst_rate_lookup`,
`gst_due_summary` and `search_gst_documents` — run on a database session locked to the signed-in shop. `search_gst_documents` is the
retrieval step of a RAG pipeline over official GST documents: the assistant answers rule questions from the passages
it returns and cites them (see `docs/ARCHITECTURE.md`, "GST document search"). Automatic function calling is off; the API runs the call → tool →
response loop itself and streams the answer as server-sent events. Chats are saved per user. Limits: 20 messages per
shop per 10 minutes, 200 per day.

## 5. Tests

| Suite | Command | Covers |
|---|---|---|
| API (pytest) | `docker compose exec api pytest` · natively: `$env:TEST_DATABASE_URL = "postgresql+pg8000://retailfy:retailfy@localhost:5433/retailfy_test"` then `.\.venv\Scripts\python.exe -m pytest` | GST maths, FY bucketing, P&L aggregation, stock levels, extraction validation with a mocked Gemini client, file handling, chat loop, shop data isolation |
| Web unit (Vitest) | `cd web; npm.cmd test` | Calculator maths, money formatting, invoice totals, SSE parsing |
| End-to-end (Playwright) | `cd web; npm.cmd run e2e` | Upload → review → save and the P&L period switch on desktop and phone; PWA offline behaviour |

The end-to-end suite builds the web app, starts its own API on port 8002 with AI switched off, and resets a separate
`retailfy_e2e` database each run (created by `scripts/local_db.py` and by the Docker init script). It uses the installed
Microsoft Edge (`PW_CHANNEL=chrome` for Chrome, or `PW_CHANNEL=` with `npx playwright install chromium`).

On GitHub, `.github/workflows/tests.yml` runs the API tests (against a Postgres 16 service) and the web type check
and unit tests on every push and pull request.
`.github/workflows/codeql.yml` runs GitHub's CodeQL security scan on the Python and TypeScript code on every push and
weekly; findings appear under the repo's **Security → Code scanning**.

## 6. Deploy

Running now at **https://retail-fy.vercel.app** with exactly this setup. Free setup: **web → Vercel**, **API → Render (free)**, **Postgres → Neon (free)**. The browser only ever talks to the
Vercel domain; `/api/*` is forwarded to the API, so the sign-in cookie stays first-party. A laptop and a phone signed in
to the same account see the same data.

1. **Neon:** create a project (Postgres 16, region near your users) and copy its connection string.
2. **Render:** New → **Blueprint** → this repo. `render.yaml` creates the Docker service from `api/` on the free plan.
   Fill in `DATABASE_URL` (the Neon string), `GEMINI_API_KEY`, and for now `ALLOWED_ORIGINS=https://placeholder`.
   The container migrates the database, loads GST rates on first start and listens on `$PORT` by itself.
3. **Vercel:** import the repo, **Root Directory = `web`**, add `API_INTERNAL_URL` = the Render URL
   (e.g. `https://retail-fy-api.onrender.com`; read at build time).
4. Back on Render, set `ALLOWED_ORIGINS` to the exact Vercel URL (e.g. `https://retail-fy.vercel.app`).
5. GitHub → Settings → Secrets and variables → Actions → **Variables**: `API_HEALTH_URL` = the Render URL +
   `/api/health`. `.github/workflows/keep-awake.yml` then pings it every 10 minutes so it doesn't fall asleep.
6. Email (optional, for "forgot password" and the email check): make a free [Brevo](https://www.brevo.com) account,
   verify a sender address, and on Render set `SMTP_HOST=smtp-relay.brevo.com`, `SMTP_USER` and `SMTP_PASSWORD`
   (Brevo → SMTP & API) and `MAIL_FROM` (the verified sender). Without it, everything else works; no emails go out.

To copy an existing database into Neon: `pg_dump --no-owner --no-acl -Fc` the local one, then
`pg_restore --no-owner --no-acl --clean --if-exists -d "<neon url>"`. To start with demo data instead, run
`python -m app.seed.demo` from the Render service shell.

Free-plan limits:

- Render's free disk is wiped on every redeploy, so uploaded bill files are temporary (invoices saved from them are in
  the database and kept). For permanent files set `STORAGE_BACKEND=s3` with a bucket, e.g. Cloudflare R2: endpoint
  `https://<account>.r2.cloudflarestorage.com`, region `auto`, plus `S3_BUCKET`, `S3_ACCESS_KEY`, `S3_SECRET_KEY`.
- If the API does fall asleep, the first page load can fail; reload after a minute.

Production checklist:

- `ENVIRONMENT=prod`, a random `JWT_SECRET` (32+ chars), `COOKIE_SECURE=true` (render.yaml sets these).
- `ALLOWED_ORIGINS` = the exact web origin(s).
- A billed Gemini key for real use.
- One API instance: scan jobs run as in-process background tasks and the rate limits are in memory. Moving to several
  instances means a real job queue and a shared limiter (e.g. Redis).

## 7. Notes

- Money is stored as `NUMERIC(14,2)`; all GST maths uses Decimal (API) or integer paise (browser) with half-up
  rounding, so both sides agree to the paisa.
- Every table has `shop_id`; a session-level guard adds `WHERE shop_id = …` to every ORM query and refuses writes to
  another shop. Raw SQL (analytics) binds `shop_id` explicitly. Tests cover both.
- Profit is cash-basis: sales − purchases − expenses, no stock adjustment.

**Disclaimer:** GST figures and assistant answers are general guidance from saved data, not tax advice. Confirm rates by
HSN on the CBIC site and filings with a Chartered Accountant or on gst.gov.in.

## License

[MIT](LICENSE)
