# Retail-FY — architecture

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
│   │   ├── services/           gst_math, gst_rates, invoices, products, analytics
│   │   ├── extraction/         file detection, preprocessing, Gemini schema, normalisation, OCR, job pipeline
│   │   ├── chat/               assistant tools (shop-scoped), system prompt, streaming service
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
| **users** | id, shop_id, email (unique, lower-case), password_hash (argon2), full_name, role (owner·staff), is_active, token_version, created_at, last_login_at |
| **products** | id, shop_id, name, name_key (normalised for matching), hsn, default_gst_percent, unit, created_at, updated_at — unique (shop_id, name_key, hsn) |
| **invoices** | id, shop_id, kind (sale·purchase·expense), invoice_number, date, party_name, party_gstin, party_state_code, supply_type (intra·inter), expense_category, taxable_value, cgst, sgst, igst, tax_total, round_off, grand_total, printed_total, payment_status (paid·unpaid), due_date, notes, source (manual·upload·seed), upload_id, created_by, created_at, updated_at — indexes (shop_id, date), (shop_id, kind) |
| **invoice_items** | id, shop_id, invoice_id (cascade), product_id, line_no, name, hsn, qty, unit, rate_before_gst, gst_percent, taxable_value, cgst, sgst, igst, line_total |
| **uploads** | id, shop_id, original_filename, content_type, size_bytes, sha256, storage_key, created_by, created_at — index (shop_id, sha256) for duplicate detection |
| **jobs** | id, shop_id, upload_id, type, status (queued·running·done·failed), attempts, result (JSONB extraction), error, created_at, started_at, finished_at |
| **chat_sessions** | id, shop_id, user_id, title, created_at, updated_at |
| **chat_messages** | id, shop_id, session_id (cascade), role (user·assistant·tool), content, tool_name, tool_payload (JSONB), created_at |
| **gst_rates** | id, item, category, hsn, rate, previous_rate, note, keywords, as_of, sort_order, updated_at — unique (item, hsn) |

Expenses are `invoices` rows with `kind = 'expense'` and an `expense_category`, so P&L, GST input credit and
search work the same for all three kinds.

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
