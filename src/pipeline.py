import argparse
import csv
from pathlib import Path
from typing import List

import pandas as pd

from src.analyzer import analyze_demo, analyze_with_gemini
from src.config import get_settings
from src.crm_sync import send_slack_tier_a_alert, upsert_hubspot_company
from src.database import GTMDatabase
from src.models import CompanyInput, PipelineRunStats
from src.scraper import normalize_domain, scrape_company_website


def load_companies_csv(csv_path: Path) -> List[CompanyInput]:
    companies: List[CompanyInput] = []
    with csv_path.open("r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            raw_domain = (row.get("domain") or "").strip()
            if not raw_domain:
                continue
            companies.append(
                CompanyInput(
                    domain=normalize_domain(raw_domain),
                    company_name=(row.get("company_name") or "").strip() or None,
                )
            )
    return companies


def run_pipeline(
    input_csv: Path,
    demo: bool = False,
    force_refresh: bool = False,
    sync_crm: bool = False,
    export_csv: Path | None = None,
) -> PipelineRunStats:
    settings = get_settings()
    db = GTMDatabase(settings)
    db.init_schema()

    companies = load_companies_csv(input_csv)
    stats = PipelineRunStats(total_input=len(companies))

    print(f"\n[GTM Intelligence] Loaded {len(companies)} companies from {input_csv}")
    print(
        f"[GTM Intelligence] Mode: {'DEMO (Offline)' if demo else f'LIVE ({settings.gemini_model})'} | "
        f"DB: {'PostgreSQL' if settings.is_postgres else f'SQLite ({settings.sqlite_path.name})'}"
    )

    for comp in companies:
        domain = comp.domain
        if not force_refresh and db.is_fresh_in_cache(domain, settings.cache_ttl_days):
            print(f"  [CACHE HIT] {domain} (analyzed within {settings.cache_ttl_days}d) -> skipped")
            stats.cache_hits += 1
            continue

        if demo:
            research, tokens = analyze_demo(domain, comp.company_name)
            account_id = db.upsert_account(
                domain=domain,
                company_name=research.company_name,
                scrape_status="success",
                pages_scraped=["/", "/pricing", "/about", "/careers"],
            )
            db.upsert_research(account_id, research, model_used="demo-offline", tokens_used=tokens)
            stats.processed_fresh += 1
            stats.total_tokens += tokens
            print(f"  [ANALYZED]  {domain} -> {research.business_model} (ICP {research.icp_fit_rating}/5)")
        else:
            scrape_res = scrape_company_website(
                domain=domain,
                timeout_sec=settings.request_timeout_sec,
                max_chars=settings.max_chars_per_company,
            )
            if scrape_res.status != "success":
                db.upsert_account(
                    domain=domain,
                    company_name=comp.company_name,
                    scrape_status="failed",
                    pages_scraped=scrape_res.pages_scraped,
                    last_error=scrape_res.error,
                )
                stats.scrape_failed += 1
                print(f"  [FAILED]    {domain} -> {scrape_res.error}")
                continue

            research, tokens = analyze_with_gemini(
                domain=domain,
                website_text=scrape_res.combined_text,
                api_key=settings.gemini_api_key,
                model=settings.gemini_model,
            )
            account_id = db.upsert_account(
                domain=domain,
                company_name=research.company_name or comp.company_name,
                scrape_status="success",
                pages_scraped=scrape_res.pages_scraped,
            )
            db.upsert_research(
                account_id, research, model_used=settings.gemini_model, tokens_used=tokens
            )
            stats.processed_fresh += 1
            stats.total_tokens += tokens
            print(
                f"  [ANALYZED]  {domain} ({len(scrape_res.pages_scraped)} pages, {tokens} tok) "
                f"-> {research.business_model} (ICP {research.icp_fit_rating}/5)"
            )

    # Fetch deterministic SQL-scored leads from v_scored_leads
    scored_leads = db.get_scored_leads()

    if sync_crm:
        print("\n[CRM & Alerts] Syncing Tier A / Tier B leads...")
        for lead in scored_leads:
            if lead.lead_tier.startswith(("Tier A", "Tier B")):
                hs_status, hs_id, hs_msg = upsert_hubspot_company(lead, settings.hubspot_access_token)
                db.log_sync(lead.account_id, "hubspot", hs_status, hs_id, hs_msg)
                if hs_status in ("created", "updated"):
                    stats.crm_synced += 1

            if lead.lead_tier.startswith("Tier A"):
                sl_status, sl_msg = send_slack_tier_a_alert(lead, settings.slack_webhook_url)
                db.log_sync(lead.account_id, "slack", sl_status, None, sl_msg)
                if sl_status == "sent":
                    stats.slack_alerted += 1

    if export_csv and scored_leads:
        df = pd.DataFrame([lead.model_dump() for lead in scored_leads])
        df.to_csv(export_csv, index=False)
        print(f"\n[Export] Saved {len(df)} scored leads to {export_csv}")

    # Console leaderboard
    print("\n=== SQL-SCORED LEAD LEADERBOARD (v_scored_leads) ===")
    for lead in scored_leads:
        print(
            f"  {lead.icp_score:>3}/100 | {lead.lead_tier:<27} | "
            f"{lead.company_name:<18} ({lead.domain})"
        )

    print(
        f"\n=== RUN SUMMARY ===\n"
        f"  Input: {stats.total_input} | Fresh: {stats.processed_fresh} | "
        f"Cache Hits: {stats.cache_hits} | Failed: {stats.scrape_failed}\n"
        f"  Tokens: {stats.total_tokens:,} | Est. Gemini Cost: ${stats.estimated_cost_usd:.5f} | "
        f"CRM Synced: {stats.crm_synced} | Slack Alerts: {stats.slack_alerted}\n"
    )
    db.close()
    return stats


def main():
    parser = argparse.ArgumentParser(description="AI-Powered GTM Intelligence Pipeline")
    parser.add_argument(
        "--input",
        type=Path,
        default=Path("data/sample_companies.csv"),
        help="Path to input CSV with 'domain' column",
    )
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Run in offline demo mode (no API key or internet required)",
    )
    parser.add_argument(
        "--force-refresh",
        action="store_true",
        help="Bypass 30-day freshness cache and re-analyze all domains",
    )
    parser.add_argument(
        "--sync-crm",
        action="store_true",
        help="Push Tier A/B leads to HubSpot and Tier A alerts to Slack",
    )
    parser.add_argument(
        "--export-csv",
        type=Path,
        default=None,
        help="Optional path to export scored leads CSV",
    )
    args = parser.parse_args()
    run_pipeline(
        input_csv=args.input,
        demo=args.demo,
        force_refresh=args.force_refresh,
        sync_crm=args.sync_crm,
        export_csv=args.export_csv,
    )


if __name__ == "__main__":
    main()
