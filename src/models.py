from typing import List, Literal, Optional
from pydantic import BaseModel, Field


BusinessModelType = Literal[
    "B2B SaaS",
    "B2B Services",
    "Marketplace",
    "B2C",
    "Other",
]


class CompanyInput(BaseModel):
    domain: str
    company_name: Optional[str] = None


class WebsiteResearch(BaseModel):
    """Structured GTM research payload extracted by Gemini."""

    company_name: str = Field(..., description="Official company name")
    business_model: BusinessModelType = Field(
        ..., description="Primary business model classification"
    )
    target_audience: str = Field(
        ..., description="Primary buyer persona or target market segment"
    )
    icp_fit_rating: int = Field(
        ..., ge=1, le=5, description="Qualitative ICP fit score from 1 (poor) to 5 (ideal)"
    )
    has_enterprise_pricing: bool = Field(
        ..., description="True if website mentions Enterprise tier, custom pricing, SSO, or Book a Demo"
    )
    is_hiring_sales_or_gtm: bool = Field(
        ..., description="True if careers/site indicates active Sales, SDR, AE, RevOps, or GTM hiring"
    )
    detected_tech_signals: List[str] = Field(
        default_factory=list,
        description="Observed product/tech stack clues (e.g., HubSpot, Salesforce, API, SOC2)",
    )
    inferred_pain_points: List[str] = Field(
        default_factory=list,
        description="Top 2-3 likely GTM or operational pain points based on positioning",
    )
    personalized_outreach_hook: str = Field(
        ..., description="Concise 1-2 sentence personalized cold email opening line"
    )
    confidence_reason: str = Field(
        ..., description="Short rationale explaining the ICP rating based on site evidence"
    )


class ScoredLead(BaseModel):
    account_id: int
    domain: str
    company_name: str
    business_model: str
    target_audience: Optional[str] = None
    icp_fit_rating: int
    has_enterprise_pricing: bool
    is_hiring_sales_or_gtm: bool
    icp_score: int
    lead_tier: str
    personalized_outreach_hook: Optional[str] = None
    confidence_reason: Optional[str] = None
    tokens_used: int = 0
    analyzed_at: Optional[str] = None


class PipelineRunStats(BaseModel):
    total_input: int = 0
    cache_hits: int = 0
    processed_fresh: int = 0
    scrape_failed: int = 0
    total_tokens: int = 0
    crm_synced: int = 0
    slack_alerted: int = 0

    @property
    def estimated_cost_usd(self) -> float:
        # Approximate blended rate for Gemini 2.5 Flash (~$0.30 / 1M tokens)
        return round((self.total_tokens / 1_000_000) * 0.30, 6)
