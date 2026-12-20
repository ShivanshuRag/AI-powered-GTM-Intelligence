import random
import time
from typing import Dict, Optional, Tuple

from src.models import WebsiteResearch


SYSTEM_PROMPT = """You are a senior B2B GTM Engineer and RevOps analyst.
Analyze the provided website text for a company and extract accurate, evidence-backed GTM intelligence.
Our Ideal Customer Profile (ICP) is fast-growing B2B SaaS companies with Enterprise or mid-market sales motion,
active GTM/Sales hiring, and complex outbound/CRM enrichment needs.

Rules:
- Base every field strictly on the provided website text.
- Keep `personalized_outreach_hook` specific, natural, and under 35 words (no generic fluff like 'I hope this email finds you well').
- Rate `icp_fit_rating` from 1 (non-ICP / local B2C) to 5 (strong B2B SaaS ICP match).
"""


# Deterministic offline demo dataset so the entire pipeline can be tested without an API key
DEMO_RESEARCH_PROFILES: Dict[str, dict] = {
    "linear.app": {
        "company_name": "Linear",
        "business_model": "B2B SaaS",
        "target_audience": "Software engineering and product teams at startups and enterprises",
        "icp_fit_rating": 5,
        "has_enterprise_pricing": True,
        "is_hiring_sales_or_gtm": True,
        "detected_tech_signals": ["SSO/SAML", "API/GraphQL", "SOC2", "Enterprise Security"],
        "inferred_pain_points": [
            "Converting high-velocity PLG workspaces into multi-year Enterprise contracts",
            "Enriching inbound product signups with firmographic and buying-committee data",
        ],
        "personalized_outreach_hook": (
            "Noticed Linear's Enterprise push alongside open GTM roles—curious how your team is "
            "routing high-usage PLG workspaces to AEs with enriched account context?"
        ),
        "confidence_reason": "Clear B2B SaaS product with Enterprise tier and active commercial expansion.",
    },
    "clay.com": {
        "company_name": "Clay",
        "business_model": "B2B SaaS",
        "target_audience": "GTM Engineers, RevOps, and Growth teams",
        "icp_fit_rating": 5,
        "has_enterprise_pricing": True,
        "is_hiring_sales_or_gtm": True,
        "detected_tech_signals": ["Webhooks", "CRM Integrations", "Enterprise Plan", "SOC2"],
        "inferred_pain_points": [
            "Scaling onboarding and technical enablement for Enterprise GTM teams",
            "Prioritizing agency vs. mid-market inbound demand",
        ],
        "personalized_outreach_hook": (
            "Saw Clay scaling Enterprise adoption and GTM hiring—are you automating account-level "
            "intent scoring before routing agency vs. enterprise leads?"
        ),
        "confidence_reason": "Category-defining B2B SaaS with Enterprise pricing and rapid GTM hiring.",
    },
    "vercel.com": {
        "company_name": "Vercel",
        "business_model": "B2B SaaS",
        "target_audience": "Frontend developers and enterprise digital teams",
        "icp_fit_rating": 5,
        "has_enterprise_pricing": True,
        "is_hiring_sales_or_gtm": True,
        "detected_tech_signals": ["Enterprise Cloud", "SSO", "Next.js Ecosystem", "Custom SLA"],
        "inferred_pain_points": [
            "Identifying enterprise accounts hidden inside developer free-tier signups",
            "Aligning product usage signals with outbound AE territory plans",
        ],
        "personalized_outreach_hook": (
            "With Vercel bridging developer adoption and Enterprise SLAs, how are you surfacing "
            "high-intent enterprise domains from self-serve signups automatically?"
        ),
        "confidence_reason": "B2B SaaS developer platform with Enterprise sales motion and GTM hiring.",
    },
    "apollo.io": {
        "company_name": "Apollo.io",
        "business_model": "B2B SaaS",
        "target_audience": "Sales reps, SDRs, and RevOps leaders",
        "icp_fit_rating": 4,
        "has_enterprise_pricing": True,
        "is_hiring_sales_or_gtm": True,
        "detected_tech_signals": ["CRM Sync", "API", "Enterprise Security"],
        "inferred_pain_points": [
            "Differentiating data accuracy and workflow automation in upmarket accounts",
            "Reducing churn among SMB teams scaling into multi-tool RevOps stacks",
        ],
        "personalized_outreach_hook": (
            "Noticed Apollo expanding upmarket Enterprise tiers—curious how your RevOps team "
            "tracks competitive stack signals across target accounts?"
        ),
        "confidence_reason": "B2B SaaS sales intelligence platform with Enterprise pricing and active sales hiring.",
    },
    "posthog.com": {
        "company_name": "PostHog",
        "business_model": "B2B SaaS",
        "target_audience": "Product engineers and startup growth teams",
        "icp_fit_rating": 4,
        "has_enterprise_pricing": True,
        "is_hiring_sales_or_gtm": False,
        "detected_tech_signals": ["Open Source", "Usage-Based Pricing", "Data Warehouse Sync"],
        "inferred_pain_points": [
            "Qualifying high-volume usage accounts without a heavy traditional SDR layer",
            "Automating personalized lifecycle touchpoints for scaling engineering teams",
        ],
        "personalized_outreach_hook": (
            "Love PostHog's transparent usage-based model—are you using automated website and "
            "product signals to flag accounts ready for Enterprise plans?"
        ),
        "confidence_reason": "Strong B2B SaaS PLG motion with Enterprise add-ons; leaner traditional sales hiring.",
    },
    "retool.com": {
        "company_name": "Retool",
        "business_model": "B2B SaaS",
        "target_audience": "Internal tools engineers and enterprise IT/Ops teams",
        "icp_fit_rating": 5,
        "has_enterprise_pricing": True,
        "is_hiring_sales_or_gtm": True,
        "detected_tech_signals": ["Self-Hosted", "SAML/SSO", "Audit Logs", "SQL Connectors"],
        "inferred_pain_points": [
            "Tracking expansion opportunities across large multi-department enterprises",
            "Personalizing outbound around specific internal-ops bottlenecks",
        ],
        "personalized_outreach_hook": (
            "Saw Retool highlighting self-hosted Enterprise deployments—curious how your GTM team "
            "prioritizes accounts showing active ops and engineering hiring?"
        ),
        "confidence_reason": "Enterprise B2B SaaS with strong commercial hiring and clear upmarket positioning.",
    },
    "acmerevops.example.io": {
        "company_name": "Acme RevOps Agency",
        "business_model": "B2B Services",
        "target_audience": "Seed to Series B B2B startups needing CRM setup",
        "icp_fit_rating": 3,
        "has_enterprise_pricing": False,
        "is_hiring_sales_or_gtm": True,
        "detected_tech_signals": ["HubSpot Partner", "Clay", "n8n"],
        "inferred_pain_points": [
            "Manual client prospect research eating into delivery margins",
            "Standardizing repeatable enrichment pipelines across client accounts",
        ],
        "personalized_outreach_hook": (
            "Saw Acme RevOps helps Series A/B teams scale HubSpot—have you automated website-based "
            "ICP research to cut manual prep time for client outbound?"
        ),
        "confidence_reason": "B2B Services agency; moderate ICP fit (Tier B nurture candidate).",
    },
    "freshcrustbakery.example.com": {
        "company_name": "Local Bakery Co",
        "business_model": "B2C",
        "target_audience": "Local walk-in retail bakery customers",
        "icp_fit_rating": 1,
        "has_enterprise_pricing": False,
        "is_hiring_sales_or_gtm": False,
        "detected_tech_signals": ["Local Storefront"],
        "inferred_pain_points": ["Local foot traffic and seasonal menu promotion"],
        "personalized_outreach_hook": "Not applicable — outside B2B SaaS ICP.",
        "confidence_reason": "Local B2C retail business with no B2B SaaS or enterprise sales signals.",
    },
}


def analyze_demo(domain: str, company_name: Optional[str] = None) -> Tuple[WebsiteResearch, int]:
    """Return deterministic structured research for offline demo & testing."""
    profile = DEMO_RESEARCH_PROFILES.get(domain)
    if profile:
        return WebsiteResearch(**profile), 850

    fallback = WebsiteResearch(
        company_name=company_name or domain.split(".")[0].capitalize(),
        business_model="B2B SaaS",
        target_audience="Mid-market B2B operations and revenue teams",
        icp_fit_rating=3,
        has_enterprise_pricing=False,
        is_hiring_sales_or_gtm=False,
        detected_tech_signals=["Web App"],
        inferred_pain_points=["Scaling repeatable lead qualification and outbound personalization"],
        personalized_outreach_hook=(
            f"Noticed {company_name or domain} growing its product footprint—curious how your "
            f"team currently automates ICP research before outbound?"
        ),
        confidence_reason="Fallback demo profile for custom domain.",
    )
    return fallback, 720


def analyze_with_gemini(
    domain: str,
    website_text: str,
    api_key: str,
    model: str = "gemini-2.5-flash",
    max_retries: int = 3,
) -> Tuple[WebsiteResearch, int]:
    """Call Google Gemini API with Pydantic Structured Output and exponential backoff."""
    if not api_key:
        raise ValueError("GEMINI_API_KEY is missing. Set it in .env or run with --demo.")

    from google import genai
    from google.genai import types

    client = genai.Client(api_key=api_key)
    prompt = (
        f"Company Domain: {domain}\n\n"
        f"Extracted Website Content:\n{website_text}\n\n"
        f"Return the structured GTM intelligence JSON."
    )

    for attempt in range(max_retries):
        try:
            response = client.models.generate_content(
                model=model,
                contents=prompt,
                config=types.GenerateContentConfig(
                    system_instruction=SYSTEM_PROMPT,
                    response_mime_type="application/json",
                    response_schema=WebsiteResearch,
                    temperature=0.2,
                ),
            )
            tokens_used = 0
            if getattr(response, "usage_metadata", None):
                tokens_used = getattr(response.usage_metadata, "total_token_count", 0) or 0

            parsed = WebsiteResearch.model_validate_json(response.text)
            return parsed, tokens_used
        except Exception:
            if attempt == max_retries - 1:
                raise
            sleep_s = (2 ** attempt) + random.uniform(0.2, 0.8)
            time.sleep(sleep_s)

    raise RuntimeError("Unreachable retry state")
