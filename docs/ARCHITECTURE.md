# Retail-FY — architecture

## Start here

Read in this order to understand the app in about an hour:

1. **Money and GST maths:** `api/app/services/gst_math.py` (server) and `web/src/lib/invoice.ts` + `money.ts`
   (browser). Both compute the same totals; everything else builds on them.
2. **Data model:** the schema table below, then `api/app/models/`.
3. **One request end to end:** `web/src/app/(app)/invoices/new/page.tsx` → `components/invoice/InvoiceForm.tsx`
   → `POST /api/invoices` in `api/app/api/routes/invoices.py` → `api/app/services/invoices.py`.
4. **Shop isolation:** `api/app/db.py` and `api/app/api/deps.py` (see "Shop isolation" below).
5. **Bill scanning:** `api/app/extraction/pipeline.py` (job flow) → `llm/gemini.py` (prompt) →
   `extraction/normalize.py` (checks that turn the AI's answer into a draft for review).
6. **Assistant:** `api/app/chat/` (tools the AI may call) and `web/src/app/(app)/assistant/Assistant.tsx`.
7. **Sales forecast (ML):** `api/app/services/forecast.py` and `web/src/components/ForecastCard.tsx`; see below.
8. **Inventory:** `api/app/services/inventory.py` (stock = bought − sold + adjustments, days left from the forecast)
   and `web/src/app/(app)/inventory/InventoryView.tsx`.
9. **GST document search (RAG):** `api/app/knowledge/` (chunking, ingest, search, evaluate) and the assistant tool
   `search_gst_documents` in `api/app/chat/tools.py`; see below.

The tests in `api/tests/` and `web/src/lib/*.test.ts` are short worked examples of each rule.

## Glossary

Indian GST and retail terms used in the code:

| Term | Meaning |
|---|---|
| **GST** | Goods and Services Tax, India's sales tax, charged as a percentage on top of the price. |
| **CGST + SGST** | Central + State GST. Charged together, half each, when buyer and seller are in the **same state** (`supply_type = "intra"`). 18% GST = 9% CGST + 9% SGST. |
| **IGST** | Integrated GST, the full rate in one tax, charged when they are in **different states** (`supply_type = "inter"`). |
| **GSTIN** | 15-character GST registration number. The first 2 digits are the state code, then the PAN, and the last character is a checksum (`core/india.py`). |
| **State code** | 2-digit GST code of an Indian state (27 = Maharashtra). Decides intra- vs inter-state. |
| **HSN / SAC** | Code that classifies a product (HSN) or service (SAC); it decides the GST rate. |
| **GST slabs** | Allowed rates: 0, 0.25, 3, 5, 18 and 40%. Bills dated before **22 Sep 2025** ("GST 2.0") could also use 12% and 28%. |
| **Taxable value** | Amount before GST ("rate before GST" × quantity). |
| **Input tax credit (ITC)** | GST the shop paid on purchases and expenses; it is subtracted from the GST collected on sales. Net GST due = output tax (sales) − ITC. |
| **Round-off** | Small adjustment (at most ±₹10, usually under ₹1) printed on bills to make the total a whole rupee. |
| **Printed total** | The total as printed on a scanned bill; compared with the computed total to catch reading errors. |
| **kind** | Every bill is a `sale` (shop sells), `purchase` (stock bought to resell) or `expense` (rent, power, salaries …). |
| **Paise** | 1 rupee = 100 paise. The browser does all money maths in whole paise to avoid floating-point errors; the API uses `Decimal`. |
| **FY** | Indian financial year, 1 April – 31 March, shown as "FY 2026-27" (`core/dates.py`). |
| **IST** | Indian Standard Time (UTC+5:30); "today" is always the date in India (`today_ist()`). |
| **Kirana** | A small neighbourhood grocery store, the app's target user. |
| **P&L** | Profit and loss: sales − purchases − expenses, on a cash basis (no stock adjustment). |

## Folder structure

```
retail-fy/
├── docker-compose.yml          db (Postgres 16) · minio (S3) · api (FastAPI) · web (Next.js)
├── .env.example                every env var, with comments
├── db/init/                    SQL run once on first DB start (creates the test database)
├── docs/ARCHITECTURE.md        this file
├── api/                        FastAPI backend (Python 3.12)
│   ├── Dockerfile
│   ├── requirements.txt        runtime deps
│   ├── requirements-dev.txt    pytest etc.
│   ├── alembic.ini
│   ├── alembic/versions/       migrations (0001_initial …)
│   ├── app/
│   │   ├── main.py             app factory, middleware, routers
│   │   ├── config.py           pydantic-settings (all env vars)
│   │   ├── db.py               engine, sessions, shop-scoping guard
│   │   ├── models/             SQLAlchemy 2 models (one file per area)
│   │   ├── schemas/            Pydantic v2 request/response models
│   │   ├── api/                deps.py (current user/shop) + routes/*.py
│   │   ├── core/               security (argon2, JWT cookies), india (states, GSTIN), money
│   │   ├── services/           gst_math, gst_rates, invoices, products, analytics, forecast (ML)
│   │   ├── extraction/         file detection, preprocessing, Gemini schema, normalisation, OCR, job pipeline
│   │   ├── chat/               assistant tools (shop-scoped), system prompt, streaming service
│   │   ├── knowledge/          RAG over official GST documents: chunking, ingest, search, evaluate
│   │   ├── llm/                LLMProvider interface + GeminiProvider (extraction + chat with tool loop)
│   │   ├── storage/            Storage interface: LocalStorage, S3Storage
│   │   └── seed/               demo kirana data, GST rate table (P2)
│   └── tests/                  pytest (needs Postgres; runs inside Docker)
└── web/                        Next.js 15 App Router + TypeScript + Tailwind 4
    ├── Dockerfile
    ├── next.config.ts          /api/* is proxied to the API, so auth cookies are first-party
    └── src/
        ├── app/(auth)/         login, signup
        ├── app/(app)/          signed-in pages: dashboard, sales, invoices, scan, assistant,
        │                       calculator, rates, settings, more (mobile)
        ├── components/         AppShell (sidebar + mobile bottom tabs), UI primitives
        ├── lib/                brand.ts (APP_NAME), api.ts, money.ts, gst.ts, invoice.ts, chat.ts, theme.ts
    ├── public/sw.js            service worker (never caches /api), offline.html, icons
    └── e2e/                    Playwright: scan → review → save, P&L period switch, PWA offline
```

## Database schema (PostgreSQL 16)

All ids are UUIDs. All money is `NUMERIC(14,2)`; GST % is `NUMERIC(5,2)`; quantities `NUMERIC(12,3)`.
Every table except `gst_rates` (shared reference data) has `shop_id → shops.id ON DELETE CASCADE`.

| Table | Columns |
|---|---|
| **shops** | id, name, legal_name, gstin, state_code (2-digit GST code), address, phone, created_at, updated_at |
| **users** | id, shop_id, email (unique, lower-case), password_hash (argon2), full_name, role (owner·staff), is_active, token_version, created_at, last_login_at, totp_secret, totp_enabled, totp_last_step, backup_code_hashes (sha-256), email_verified_at |
| **products** | id, shop_id, name, name_key (normalised for matching), hsn, default_gst_percent, unit, created_at, updated_at — unique (shop_id, name_key, hsn) |
| **invoices** | id, shop_id, kind (sale·purchase·expense), invoice_number, date, party_name, party_gstin, party_state_code, supply_type (intra·inter), expense_category, taxable_value, cgst, sgst, igst, tax_total, round_off, grand_total, printed_total, payment_status (paid·unpaid), due_date, notes, source (manual·upload·seed), upload_id, created_by, created_at, updated_at — indexes (shop_id, date), (shop_id, kind) |
| **invoice_items** | id, shop_id, invoice_id (cascade), product_id, line_no, name, hsn, qty, unit, rate_before_gst, gst_percent, taxable_value, cgst, sgst, igst, line_total |
| **stock_adjustments** | id, shop_id, product_id (cascade), date, qty (+ adds, − removes; never 0), reason (opening·damaged·lost·count·other), note, created_by, created_at — index (shop_id, product_id) |
| **uploads** | id, shop_id, original_filename, content_type, size_bytes, sha256, storage_key, created_by, created_at — index (shop_id, sha256) for duplicate detection |
| **jobs** | id, shop_id, upload_id, type, status (queued·running·done·failed), attempts, result (JSONB extraction), error, created_at, started_at, finished_at |
| **chat_sessions** | id, shop_id, user_id, title, created_at, updated_at |
| **chat_messages** | id, shop_id, session_id (cascade), role (user·assistant·tool), content, tool_name, tool_payload (JSONB), created_at |
| **gst_rates** | id, item, category, hsn, rate, previous_rate, note, keywords, as_of, sort_order, updated_at — unique (item, hsn) |

Expenses are `invoices` rows with `kind = 'expense'` and an `expense_category`, so P&L, GST input credit and
search work the same for all three kinds.

## Sales forecast (machine learning)

`GET /api/analytics/forecast` predicts how many units of each product will sell on each of the next 7 days.

- **Data:** one row per product per day with the units sold (0 if none), from the shop's sale bills only.
- **Features** use only sales at least 7 days old, so a 7-day forecast never needs a value that doesn't exist yet:
  weekday, festival week (`core/dates.py`), units sold 7 and 14 days earlier, and the daily average over days 7–13
  and 7–34 before.
- **Model:** scikit-learn `HistGradientBoostingRegressor` with Poisson loss (sales are counts, never negative), one
  model for all products, kept small (≤ 15 leaves, minimum leaf size growing with the data) so it doesn't learn noise.
- **Evaluation:** the last 28 days are held out; the model is trained on the rest, forecasts those days, and its
  error on 7-day totals per product (WAPE = total absolute error ÷ units sold) is compared with "same weekday last
  week" and "28-day average". On the demo shop (as of 5 Dec 2026): model 21.6%, 28-day average 22.6%, last week
  31.3%. Single products on single days are mostly random, so weekly totals are the fair measure.
- **Needs** at least 21 days of sales history; otherwise the endpoint returns a message instead of a forecast.
  From 69 days it uses everything above. With 21–68 days it leaves out the 7–34 day average (so features reach only
  14 days back), tests on as many whole weeks (up to 4) as leave a week to train on, and compares with a 7-day
  average instead of the 28-day one. Accuracy is shown from 28 days; between 21 and 27 days there is a forecast but
  no week left to test it on. A short history gives a rougher forecast; this mode exists so a new shop sees one soon.
- The festival calendar covers 2026; add each new year's dates in `core/dates.py`.

## GST document search (RAG)

The assistant answers GST rule questions from official documents instead of the model's memory, and cites them.

| Document (`api/knowledge/`, listed in `sources.json`) | Publisher | Date |
|---|---|---|
| FAQs on the recommendations of the 57th GST Council | GST Council | 9 Oct 2026 |
| Recommendations of the 57th GST Council meeting | GST Council / PIB | 9 Oct 2026 |
| FAQs on the decisions of the 56th GST Council (GST 2.0) | GST Council / PIB | 3 Sep 2025 |
| Recommendations of the 56th GST Council, with rate changes | GST Council / PIB | 3 Sep 2025 |
| GST Concept & Status | CBIC | 1 Apr 2019 |

A 2017 CBIC composition FAQ was considered and left out: it gives the old ₹75 lakh limit (₹1.5 crore since 2019).
Superseded parts of the 2019 document (the "New Return System" that never launched, 2019 late-fee waivers and
deadline extensions, the old 5/12/18/28% slabs) are left out with `exclude` patterns in `sources.json`. The 57th
Council FAQ is laid out as a Question | Answer table, so it is read cell by cell (`"tables": true`); reading straight
across the page mixed the two columns' words.

**Pipeline**

1. **Ingest** (`python -m app.knowledge.ingest`): extract each PDF's text (pdfplumber), drop browser print headers and
   footers, split where a numbered question or section starts, and pack into passages of ≤ 1,200 characters (about 550 in
   all). Each passage is embedded with Gemini `gemini-embedding-001` (task type RETRIEVAL_DOCUMENT, 768 numbers,
   scaled to unit length) and stored in `knowledge_chunks` with its page. Re-runs skip unchanged files and settings (SHA-256) and reuse stored embeddings for unchanged passages. The
   free tier embeds 100 passages a minute, so loading paces itself (about 4 minutes the first time).
2. **Retrieve** (`search_gst_documents` tool): embed the question (task type RETRIEVAL_QUERY) and rank all passages by
   cosine similarity, exactly, in numpy (well under a millisecond at this size; pgvector with an HNSW index is the
   step up past ~50,000 passages). Passages below a similarity of 0.62 are dropped, so a question the documents don't
   cover gets no passages rather than loosely related ones. Without embeddings (no AI key, rate limit), Postgres
   full-text search ranks by keywords instead.
3. **Generate**: the model answers from the top 5 passages, cites each fact as (document, month year, page), follows
   the newest source when two disagree, and says plainly when the documents don't cover a question, putting anything
   else under "General guidance (not from the documents)".

**Evaluation** (`python -m app.knowledge.evaluate`, 30 questions in `knowledge/eval_questions.json`, worded
differently from the documents on purpose; a question may list several right passages, since a press release and
its FAQ often both answer it; one embedding request per run):

| Method | Right passage first (hit@1) | In top 5 (hit@5) | MRR |
|---|---|---|---|
| Keyword (Postgres full-text) | 13.3% | 40.0% | 0.26 |
| **Meaning (embeddings) — used** | **76.7%** | **100%** | **0.852** |
| Hybrid (reciprocal rank fusion) | 43.3% | 90.0% | 0.604 |

Hybrid search was tried first and scored below meaning search alone; any keyword weight from 0.1 to 1 lowered the
score, so keywords are only the fallback. Caveat: reworded questions favour meaning search; exact form codes such as
"CMP-08" are where keywords would help most. The 0.62 threshold comes from the same data: every evaluation question's
best passage scores ≥ 0.68, while off-topic questions (loans, UPI, income tax) score 0.51–0.58. Near-topic questions
the documents don't answer (registration fee, GSTR-9 due dates) score 0.67–0.71, so for those the instructions, not
the threshold, make the assistant say the documents don't cover it.

### Shop isolation
1. Every request resolves the signed-in user from the JWT cookie and stores `shop_id` on the DB session.
2. A SQLAlchemy `do_orm_execute` hook adds `WHERE shop_id = :current_shop` to every ORM query on a shop-scoped
   model (`with_loader_criteria`), so a forgotten filter cannot leak another shop's rows.
3. A `before_flush` hook stamps `shop_id` on new rows and refuses to write rows of another shop.
4. Raw SQL (analytics) always takes `shop_id` as a bound parameter; tests cover cross-shop leaks.

### Auth
Email + password (argon2id). Login sets an httpOnly, SameSite=Lax JWT cookie (`Secure` in production).
The browser only ever talks to the Next.js origin, which proxies `/api/*` to FastAPI, so the cookie is
first-party in dev and on Vercel. Unsafe requests with a foreign `Origin` header are rejected.

**Two-step login** (optional, `app/core/totp.py`, RFC 6238 with the standard library). With it on, a right password
only sets a 5-minute "half signed in" cookie; `POST /api/auth/login/code` then takes the 6-digit code (one step of
clock drift allowed, each code usable once) or a one-use backup code, with the same 10-per-15-minutes lockout as
passwords. Turning it on signs out every other device; turning it off needs a code. The shared demo account can't
use it.

**Email links** (`app/core/mail.py`, plain SMTP). Sign-up emails a 24-hour "confirm your email" link; until it's opened
the app shows a banner. "Forgot password" emails a 30-minute reset link and answers the same whether or not the
account exists. Links are signed single-purpose tokens (`purpose` claim, no `shop` claim, so never a session); the
reset link carries a fingerprint of the current password hash, so it works once. A reset signs out every device but
doesn't skip two-step login. Emails are limited to 3 an hour per address and 200 an hour in all.
