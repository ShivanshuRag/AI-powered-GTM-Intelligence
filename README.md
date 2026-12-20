# AI-Powered GTM Intelligence Engine

An end-to-end **GTM Engineering & RevOps pipeline** that scrapes target company websites, extracts structured buying signals and personalized outreach hooks using **Google Gemini (Structured Outputs + Pydantic)**, computes deterministic **0–100 ICP lead scores in SQL** (`v_scored_leads`), and syncs high-intent (`Tier A` / `Tier B`) accounts to **HubSpot CRM** and **Slack**.

## Why This Architecture?

Most naive AI lead scorers ask an LLM to guess a score from 1–100, which causes inconsistent math and non-auditable routing. This system separates responsibilities cleanly:

1. **Python Smart Scraper (`src/scraper.py`)** — Normalizes URLs (`https://www.clay.com/pricing` → `clay.com`), targets only high-signal pages (`/`, `/pricing`, `/about`, `/careers`), strips boilerplate HTML (`<nav>`, `<footer>`, `<script>`) to cut LLM token costs, and retries transient `429`/`5xx` errors with exponential backoff.
2. **Gemini Structured Extractor (`src/analyzer.py`)** — Uses `google-genai` + a strict **Pydantic** schema (`WebsiteResearch`) so the LLM outputs reliable, typed JSON signals (business model, enterprise pricing, GTM hiring, pain points, and a 1-line personalized hook).
3. **Deterministic SQL Scoring (`sql/schema_postgres.sql` & `sql/schema_sqlite.sql`)** — Stores normalized `accounts`, `ai_research`, and `sync_logs` tables with idempotent `ON CONFLICT (domain) DO UPDATE` upserts and a 30-day freshness cache. A SQL `VIEW` (`v_scored_leads`) computes the exact 0–100 ICP score and `Tier A / B / C` bucket.
4. **CRM & Alert Sync (`src/crm_sync.py`)** — Pushes `Tier A/B` accounts to HubSpot via idempotent search-then-upsert and posts `Tier A` Slack alerts with full audit logging in `sync_logs`.

```mermaid
flowchart LR
    A["CSV / Domains"] --> B["URL Normalizer + 30d SQL Cache"]
    B -->|Cache Miss| C["Targeted Scraper (/, /pricing, /about, /careers)"]
    C --> D["Gemini API + Pydantic JSON"]
    D --> E["PostgreSQL / SQLite Upsert"]
    E --> F["SQL View: v_scored_leads (0-100 + Tier A/B/C)"]
    F -->|Tier A & B| G["HubSpot Company Upsert"]
    F -->|Tier A| H["Slack Alert Webhook"]
```

## Quick Start (Zero-Config Local Demo)

Run the full pipeline offline (no API key or external database required):

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 1. Run offline demo mode + export scored CSV
python3 -m src.pipeline --input data/sample_companies.csv --demo --export-csv data/sample_output_scored_leads.csv

# 2. Re-run to verify 30-day SQL freshness cache (8/8 cache hits!)
python3 -m src.pipeline --input data/sample_companies.csv --demo

# 3. Run unit & SQL scoring tests
python3 -m unittest discover -s tests -v
```

## Running Live with Gemini + Supabase PostgreSQL + HubSpot

1. Copy `.env.example` to `.env` and fill in your credentials:
   ```bash
   cp .env.example .env
   ```
2. Set `GEMINI_API_KEY` (and optionally `DATABASE_URL` for Supabase PostgreSQL, `HUBSPOT_ACCESS_TOKEN`, and `SLACK_WEBHOOK_URL`).
3. Run live scraping, Gemini analysis, SQL scoring, and CRM sync:
   ```bash
   python3 -m src.pipeline --input data/sample_companies.csv --sync-crm --export-csv scored_leads.csv
   ```

## SQL Scoring Formula (`v_scored_leads`)

| Signal | Points |
| :--- | :---: |
| `business_model = 'B2B SaaS'` (`B2B Services`: 15, `Marketplace`: 10) | +35 |
| `has_enterprise_pricing = TRUE` (else +5) | +20 |
| `is_hiring_sales_or_gtm = TRUE` | +15 |
| `icp_fit_rating` (1–5) × 6 | +6 to +30 |
| **Total Score** | **0–100** |

- **Tier A (`>= 75`):** Immediate Outbound → HubSpot Upsert + Slack Alert
- **Tier B (`50–74`):** Nurture → HubSpot Upsert
- **Tier C (`< 50`):** Disqualified → Logged in SQL, skipped from CRM sync
# AI-powered-GTM-Intelligence
