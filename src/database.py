from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
from typing import List, Optional

from src.config import PROJECT_ROOT, Settings
from src.models import ScoredLead, WebsiteResearch


class GTMDatabase:
    """Unified SQL database layer supporting both local SQLite and PostgreSQL/Supabase."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self.is_postgres = settings.is_postgres
        self._conn = None

    def connect(self):
        if self._conn is not None:
            return self._conn

        if self.is_postgres:
            import psycopg2
            import psycopg2.extras

            self._conn = psycopg2.connect(self.settings.database_url)
            self._conn.autocommit = False
        else:
            self._conn = sqlite3.connect(str(self.settings.sqlite_path))
            self._conn.row_factory = sqlite3.Row
            self._conn.execute("PRAGMA foreign_keys = ON;")
        return self._conn

    def close(self):
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    def init_schema(self):
        conn = self.connect()
        schema_file = (
            PROJECT_ROOT / "sql" / ("schema_postgres.sql" if self.is_postgres else "schema_sqlite.sql")
        )
        sql_text = Path(schema_file).read_text(encoding="utf-8")
        if self.is_postgres:
            with conn.cursor() as cur:
                cur.execute(sql_text)
            conn.commit()
        else:
            conn.executescript(sql_text)
            conn.commit()

    def is_fresh_in_cache(self, domain: str, ttl_days: int) -> bool:
        """Return True if domain was successfully analyzed within the last `ttl_days`."""
        conn = self.connect()
        cutoff = datetime.now(timezone.utc) - timedelta(days=ttl_days)

        if self.is_postgres:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT r.analyzed_at
                    FROM accounts a
                    JOIN ai_research r ON a.id = r.account_id
                    WHERE a.domain = %s AND a.scrape_status = 'success' AND r.analyzed_at >= %s
                    LIMIT 1
                    """,
                    (domain, cutoff),
                )
                return cur.fetchone() is not None
        else:
            cutoff_str = cutoff.strftime("%Y-%m-%d %H:%M:%S")
            cur = conn.execute(
                """
                SELECT r.analyzed_at
                FROM accounts a
                JOIN ai_research r ON a.id = r.account_id
                WHERE a.domain = ? AND a.scrape_status = 'success' AND r.analyzed_at >= ?
                LIMIT 1
                """,
                (domain, cutoff_str),
            )
            return cur.fetchone() is not None

    def upsert_account(
        self,
        domain: str,
        company_name: Optional[str],
        scrape_status: str,
        pages_scraped: List[str],
        last_error: Optional[str] = None,
    ) -> int:
        """Idempotent upsert on unique domain; returns account_id."""
        conn = self.connect()
        pages_str = ",".join(pages_scraped)
        now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")

        if self.is_postgres:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO accounts (domain, company_name, scrape_status, pages_scraped, last_error, scraped_at, updated_at)
                    VALUES (%s, %s, %s, %s, %s, NOW(), NOW())
                    ON CONFLICT (domain) DO UPDATE SET
                        company_name = COALESCE(EXCLUDED.company_name, accounts.company_name),
                        scrape_status = EXCLUDED.scrape_status,
                        pages_scraped = EXCLUDED.pages_scraped,
                        last_error = EXCLUDED.last_error,
                        scraped_at = NOW(),
                        updated_at = NOW()
                    RETURNING id
                    """,
                    (domain, company_name, scrape_status, pages_str, last_error),
                )
                account_id = cur.fetchone()[0]
            conn.commit()
            return int(account_id)
        else:
            conn.execute(
                """
                INSERT INTO accounts (domain, company_name, scrape_status, pages_scraped, last_error, scraped_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(domain) DO UPDATE SET
                    company_name = COALESCE(excluded.company_name, accounts.company_name),
                    scrape_status = excluded.scrape_status,
                    pages_scraped = excluded.pages_scraped,
                    last_error = excluded.last_error,
                    scraped_at = excluded.scraped_at,
                    updated_at = excluded.updated_at
                """,
                (domain, company_name, scrape_status, pages_str, last_error, now_utc, now_utc),
            )
            cur = conn.execute("SELECT id FROM accounts WHERE domain = ?", (domain,))
            account_id = cur.fetchone()["id"]
            conn.commit()
            return int(account_id)

    def upsert_research(
        self,
        account_id: int,
        research: WebsiteResearch,
        model_used: str,
        tokens_used: int,
    ):
        """Idempotent upsert of LLM research linked to account_id."""
        conn = self.connect()
        tech_json = json.dumps(research.detected_tech_signals)
        pain_json = json.dumps(research.inferred_pain_points)
        now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")

        if self.is_postgres:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO ai_research (
                        account_id, business_model, target_audience, icp_fit_rating,
                        has_enterprise_pricing, is_hiring_sales_or_gtm,
                        detected_tech_signals, inferred_pain_points,
                        personalized_outreach_hook, confidence_reason,
                        model_used, tokens_used, analyzed_at
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s, %s, %s, %s, NOW())
                    ON CONFLICT (account_id) DO UPDATE SET
                        business_model = EXCLUDED.business_model,
                        target_audience = EXCLUDED.target_audience,
                        icp_fit_rating = EXCLUDED.icp_fit_rating,
                        has_enterprise_pricing = EXCLUDED.has_enterprise_pricing,
                        is_hiring_sales_or_gtm = EXCLUDED.is_hiring_sales_or_gtm,
                        detected_tech_signals = EXCLUDED.detected_tech_signals,
                        inferred_pain_points = EXCLUDED.inferred_pain_points,
                        personalized_outreach_hook = EXCLUDED.personalized_outreach_hook,
                        confidence_reason = EXCLUDED.confidence_reason,
                        model_used = EXCLUDED.model_used,
                        tokens_used = EXCLUDED.tokens_used,
                        analyzed_at = NOW()
                    """,
                    (
                        account_id,
                        research.business_model,
                        research.target_audience,
                        research.icp_fit_rating,
                        research.has_enterprise_pricing,
                        research.is_hiring_sales_or_gtm,
                        tech_json,
                        pain_json,
                        research.personalized_outreach_hook,
                        research.confidence_reason,
                        model_used,
                        tokens_used,
                    ),
                )
            conn.commit()
        else:
            conn.execute(
                """
                INSERT INTO ai_research (
                    account_id, business_model, target_audience, icp_fit_rating,
                    has_enterprise_pricing, is_hiring_sales_or_gtm,
                    detected_tech_signals, inferred_pain_points,
                    personalized_outreach_hook, confidence_reason,
                    model_used, tokens_used, analyzed_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(account_id) DO UPDATE SET
                    business_model = excluded.business_model,
                    target_audience = excluded.target_audience,
                    icp_fit_rating = excluded.icp_fit_rating,
                    has_enterprise_pricing = excluded.has_enterprise_pricing,
                    is_hiring_sales_or_gtm = excluded.is_hiring_sales_or_gtm,
                    detected_tech_signals = excluded.detected_tech_signals,
                    inferred_pain_points = excluded.inferred_pain_points,
                    personalized_outreach_hook = excluded.personalized_outreach_hook,
                    confidence_reason = excluded.confidence_reason,
                    model_used = excluded.model_used,
                    tokens_used = excluded.tokens_used,
                    analyzed_at = excluded.analyzed_at
                """,
                (
                    account_id,
                    research.business_model,
                    research.target_audience,
                    research.icp_fit_rating,
                    int(research.has_enterprise_pricing),
                    int(research.is_hiring_sales_or_gtm),
                    tech_json,
                    pain_json,
                    research.personalized_outreach_hook,
                    research.confidence_reason,
                    model_used,
                    tokens_used,
                    now_utc,
                ),
            )
            conn.commit()

    def log_sync(
        self,
        account_id: int,
        destination: str,
        status: str,
        external_id: Optional[str] = None,
        response_message: Optional[str] = None,
    ):
        conn = self.connect()
        if self.is_postgres:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO sync_logs (account_id, destination, status, external_id, response_message)
                    VALUES (%s, %s, %s, %s, %s)
                    """,
                    (account_id, destination, status, external_id, response_message),
                )
            conn.commit()
        else:
            conn.execute(
                """
                INSERT INTO sync_logs (account_id, destination, status, external_id, response_message)
                VALUES (?, ?, ?, ?, ?)
                """,
                (account_id, destination, status, external_id, response_message),
            )
            conn.commit()

    def get_scored_leads(self) -> List[ScoredLead]:
        """Query deterministic SQL lead scoring view (`v_scored_leads`)."""
        conn = self.connect()
        if self.is_postgres:
            import psycopg2.extras

            with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                cur.execute("SELECT * FROM v_scored_leads")
                rows = cur.fetchall()
        else:
            cur = conn.execute("SELECT * FROM v_scored_leads")
            rows = [dict(r) for r in cur.fetchall()]

        leads: List[ScoredLead] = []
        for row in rows:
            leads.append(
                ScoredLead(
                    account_id=int(row["account_id"]),
                    domain=row["domain"],
                    company_name=row["company_name"],
                    business_model=row["business_model"],
                    target_audience=row.get("target_audience"),
                    icp_fit_rating=int(row["icp_fit_rating"]),
                    has_enterprise_pricing=bool(row["has_enterprise_pricing"]),
                    is_hiring_sales_or_gtm=bool(row["is_hiring_sales_or_gtm"]),
                    icp_score=int(row["icp_score"]),
                    lead_tier=row["lead_tier"],
                    personalized_outreach_hook=row.get("personalized_outreach_hook"),
                    confidence_reason=row.get("confidence_reason"),
                    tokens_used=int(row.get("tokens_used") or 0),
                    analyzed_at=str(row["analyzed_at"]) if row.get("analyzed_at") else None,
                )
            )
        return leads
