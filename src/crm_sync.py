import random
import time
from typing import Optional, Tuple

import httpx

from src.models import ScoredLead


HUBSPOT_COMPANIES_BASE = "https://api.hubapi.com/crm/v3/objects/companies"


def _request_with_backoff(
    client: httpx.Client,
    method: str,
    url: str,
    max_retries: int = 3,
    **kwargs,
) -> httpx.Response:
    for attempt in range(max_retries):
        resp = client.request(method, url, **kwargs)
        if resp.status_code in (429, 500, 502, 503, 504) and attempt < max_retries - 1:
            sleep_s = (2 ** attempt) + random.uniform(0.1, 0.5)
            time.sleep(sleep_s)
            continue
        return resp
    return resp


def upsert_hubspot_company(
    lead: ScoredLead,
    access_token: str,
) -> Tuple[str, Optional[str], str]:
    """Idempotent HubSpot Company upsert by domain. Returns (status, external_id, message)."""
    if not access_token:
        return ("skipped_no_token", None, "HUBSPOT_ACCESS_TOKEN not configured")

    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
    }
    properties = {
        "name": lead.company_name,
        "domain": lead.domain,
        "description": (
            f"[GTM Intelligence] Score: {lead.icp_score}/100 ({lead.lead_tier}) | "
            f"Model: {lead.business_model} | Hook: {lead.personalized_outreach_hook}"
        ),
    }

    try:
        with httpx.Client(headers=headers, timeout=12) as client:
            # 1. Search by domain to guarantee idempotency (avoid duplicate companies)
            search_payload = {
                "filterGroups": [
                    {
                        "filters": [
                            {"propertyName": "domain", "operator": "EQ", "value": lead.domain}
                        ]
                    }
                ],
                "limit": 1,
            }
            search_resp = _request_with_backoff(
                client, "POST", f"{HUBSPOT_COMPANIES_BASE}/search", json=search_payload
            )
            search_resp.raise_for_status()
            results = search_resp.json().get("results", [])

            if results:
                company_id = results[0]["id"]
                patch_resp = _request_with_backoff(
                    client,
                    "PATCH",
                    f"{HUBSPOT_COMPANIES_BASE}/{company_id}",
                    json={"properties": properties},
                )
                patch_resp.raise_for_status()
                return ("updated", company_id, "Updated existing HubSpot company")

            create_resp = _request_with_backoff(
                client, "POST", HUBSPOT_COMPANIES_BASE, json={"properties": properties}
            )
            create_resp.raise_for_status()
            company_id = create_resp.json().get("id")
            return ("created", company_id, "Created new HubSpot company")
    except Exception as exc:
        return ("failed", None, str(exc))


def send_slack_tier_a_alert(
    lead: ScoredLead,
    webhook_url: str,
) -> Tuple[str, str]:
    """Send a concise Slack alert for Tier A leads."""
    if not webhook_url:
        return ("skipped_no_webhook", "SLACK_WEBHOOK_URL not configured")

    payload = {
        "text": f"High-Intent Tier A Lead: {lead.company_name} ({lead.icp_score}/100)",
        "blocks": [
            {
                "type": "header",
                "text": {
                    "type": "plain_text",
                    "text": f"Tier A GTM Signal: {lead.company_name} ({lead.icp_score}/100)",
                },
            },
            {
                "type": "section",
                "fields": [
                    {"type": "mrkdwn", "text": f"*Domain:*\n{lead.domain}"},
                    {"type": "mrkdwn", "text": f"*Model:*\n{lead.business_model}"},
                    {"type": "mrkdwn", "text": f"*Enterprise Pricing:*\n{'Yes' if lead.has_enterprise_pricing else 'No'}"},
                    {"type": "mrkdwn", "text": f"*Hiring GTM/Sales:*\n{'Yes' if lead.is_hiring_sales_or_gtm else 'No'}"},
                ],
            },
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f"*Personalized Outreach Hook:*\n>{lead.personalized_outreach_hook}",
                },
            },
        ],
    }

    try:
        with httpx.Client(timeout=10) as client:
            resp = _request_with_backoff(client, "POST", webhook_url, json=payload)
            resp.raise_for_status()
            return ("sent", "Slack notification delivered")
    except Exception as exc:
        return ("failed", str(exc))
