# Retail-FY

Sales, profit and GST for small Indian retailers (kirana and general stores) — phone and desktop.

- **web/** — Next.js 15 + TypeScript + Tailwind (port 3001)
- **api/** — FastAPI + SQLAlchemy 2 + Alembic (port 8001)
- **Postgres 16**, MinIO (S3) for file storage

Architecture, folder structure and DB schema: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

> Status: **Phase 5** — everything through the assistant: auth and demo data, GST calculator and rate table, invoices,
> P&L analytics and dashboard, invoice scanning with Gemini, and the chat assistant. Next: PWA/mobile polish, dark-mode
> toggle, Playwright tests and full deployment docs (6).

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
.\.venv\Scripts\python.exe -m pip install "sqlalchemy>=2.0.36,<2.1" "fastapi>=0.115,<1" uvicorn alembic "pydantic>=2.9,<3" "pydantic-settings>=2.7" email-validator pyjwt argon2-cffi python-multipart openpyxl pillow pillow-heif pdfplumber pytesseract python-docx xlrd google-genai boto3 pytest httpx pg8000 pgserver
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

## Invoice scanning (AI)

Set `GEMINI_API_KEY` (from https://aistudio.google.com/apikey) and `GEMINI_MODEL` in `.env` — the default is
`gemini-3.8-flash`, the latest stable Flash model (check https://ai.google.dev/gemini-api/docs/models when upgrading).
All model calls go through `app/llm` (`LLMProvider` → `GeminiProvider`); `LLM_PROVIDER=none` turns AI off.
`GEMINI_FALLBACK_MODELS` (default `gemini-4-hydrogen`) is tried at once when the main model is overloaded (503) or
the key is out of quota for it; `GEMINI_THINKING_LEVEL=low` keeps a bill to a few seconds. Measured with a real key:
3.6–17 s per bill across photo, scanned PDF, text PDF, Excel and Word, all read correctly.

How a file is processed (`app/extraction`):

1. **Detect** the type from its content (not the extension) — JPG/PNG/WEBP/HEIC, PDF, XLSX/XLS/CSV, DOCX, TXT;
   anything else is rejected. Max 20 MB per file, 10 files per upload.
2. **Store** the original (photos re-encoded without EXIF, so GPS location is removed; HEIC becomes JPEG).
3. **Prepare**: text PDFs → text (pdfplumber); scanned PDFs → sent to Gemini as PDF; photos → rotated and resized to
   ≤1800 px; Excel/CSV → CSV text; Word → text.
4. **Extract** with Gemini structured output (`response_schema` = `ExtractedInvoice`), in a background job.
5. **Check**: your shop's GSTIN/name decides sale vs purchase and the states decide CGST+SGST vs IGST; GSTINs are
   checksum-validated; dates sanity-checked; GST-inclusive prices converted; totals recomputed and compared with the
   printed total (>1 % = warning; ≤ ₹1 becomes round-off).
6. **Review**: the draft opens next to the original; nothing is saved until you press Save.

Without a key, files are still stored and you type the details. With Tesseract installed (it is in the Docker image),
text read from photos/scans is shown beside the form; `OCR_FIRST=true` sends that text to Gemini instead of the image
(cheaper, less accurate).

## Assistant (chat)

`/assistant` answers questions about GST & taxation, profit & pricing, stock & accounts, and banking/loans/UPI — in
English, Hindi or Hinglish, matching the user. It streams the answer (server-sent events) and saves each chat per user.

For the shop's own numbers it calls tools that run on a DB session locked to the signed-in shop (`app/chat/tools.py`):
`get_pl`, `top_products`, `product_margins`, `find_invoices`, `gst_rate_lookup`, `gst_due_summary`. The SDK's automatic
function calling is off — `GeminiProvider.chat_stream` runs the call → tool → response loop itself, so no tool can run
outside that scope. The system prompt carries today's date, the GST 2.0 slabs (0/5/18/40 %, 3 % gold and silver, from
22 Sep 2025; tobacco 40 % from 1 Feb 2026) and the rules: never invent notification numbers or loan rates, and suggest
confirming filings with a CA or the GST portal. Limits: 20 messages per shop per 10 minutes, 200 per day.

**Gemini free tier:** about 20 requests per model per day. One chat answer that uses a tool takes 2 requests and a
scanned bill takes 1, so the free tier runs out quickly in real use — fallback models help, but a billed key is needed
for a shop using it every day.
