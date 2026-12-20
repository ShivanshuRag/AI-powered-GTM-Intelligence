-- Local Zero-Config SQLite Schema for AI-Powered GTM Intelligence

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS accounts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    domain TEXT UNIQUE NOT NULL,
    company_name TEXT,
    scrape_status TEXT NOT NULL DEFAULT 'pending',
    pages_scraped TEXT,
    last_error TEXT,
    scraped_at TEXT DEFAULT (datetime('now')),
    created_at TEXT DEFAULT (datetime('now')),
    updated_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS ai_research (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id INTEGER UNIQUE NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    business_model TEXT NOT NULL,
    target_audience TEXT,
    icp_fit_rating INTEGER CHECK (icp_fit_rating BETWEEN 1 AND 5),
    has_enterprise_pricing INTEGER NOT NULL DEFAULT 0,
    is_hiring_sales_or_gtm INTEGER NOT NULL DEFAULT 0,
    detected_tech_signals TEXT DEFAULT '[]',
    inferred_pain_points TEXT DEFAULT '[]',
    personalized_outreach_hook TEXT,
    confidence_reason TEXT,
    model_used TEXT,
    tokens_used INTEGER DEFAULT 0,
    analyzed_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS sync_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    destination TEXT NOT NULL,
    status TEXT NOT NULL,
    external_id TEXT,
    response_message TEXT,
    synced_at TEXT DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_accounts_domain ON accounts(domain);
CREATE INDEX IF NOT EXISTS idx_accounts_scraped_at ON accounts(scraped_at);
CREATE INDEX IF NOT EXISTS idx_sync_logs_account ON sync_logs(account_id, destination);

-- Deterministic ICP Lead Scoring View (0-100)
DROP VIEW IF EXISTS v_scored_leads;
CREATE VIEW v_scored_leads AS
WITH signal_points AS (
    SELECT
        a.id AS account_id,
        a.domain,
        COALESCE(a.company_name, a.domain) AS company_name,
        r.business_model,
        r.target_audience,
        r.icp_fit_rating,
        r.has_enterprise_pricing,
        r.is_hiring_sales_or_gtm,
        r.personalized_outreach_hook,
        r.confidence_reason,
        r.tokens_used,
        r.analyzed_at,
        (
            CASE r.business_model
                WHEN 'B2B SaaS' THEN 35
                WHEN 'B2B Services' THEN 15
                WHEN 'Marketplace' THEN 10
                ELSE 0
            END
            + CASE WHEN r.has_enterprise_pricing = 1 THEN 20 ELSE 5 END
            + CASE WHEN r.is_hiring_sales_or_gtm = 1 THEN 15 ELSE 0 END
            + (COALESCE(r.icp_fit_rating, 1) * 6)
        ) AS icp_score
    FROM accounts a
    JOIN ai_research r ON a.id = r.account_id
)
SELECT
    account_id,
    domain,
    company_name,
    business_model,
    target_audience,
    icp_fit_rating,
    has_enterprise_pricing,
    is_hiring_sales_or_gtm,
    icp_score,
    CASE
        WHEN icp_score >= 75 THEN 'Tier A - Immediate Outbound'
        WHEN icp_score >= 50 THEN 'Tier B - Nurture'
        ELSE 'Tier C - Disqualified'
    END AS lead_tier,
    personalized_outreach_hook,
    confidence_reason,
    tokens_used,
    analyzed_at
FROM signal_points
ORDER BY icp_score DESC, analyzed_at DESC;
