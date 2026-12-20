from dataclasses import dataclass
import random
import re
import time
from typing import List, Optional
from urllib.parse import urlparse

from bs4 import BeautifulSoup
import httpx


TARGET_PATHS = ["/", "/pricing", "/about", "/careers"]

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)


@dataclass
class ScrapeResult:
    domain: str
    status: str  # "success" | "failed"
    pages_scraped: List[str]
    combined_text: str
    error: Optional[str] = None


def normalize_domain(raw_input: str) -> str:
    """Normalize any URL or domain string into a clean bare domain (e.g., stripe.com)."""
    value = raw_input.strip().lower()
    if not value:
        raise ValueError("Empty domain input")

    if "://" not in value:
        value = f"https://{value}"

    parsed = urlparse(value)
    host = parsed.netloc or parsed.path.split("/")[0]
    host = host.split(":")[0]  # strip port
    if host.startswith("www."):
        host = host[4:]

    if "." not in host:
        raise ValueError(f"Invalid domain: {raw_input}")
    return host


def clean_html_to_text(html: str) -> str:
    """Strip boilerplate tags (nav, footer, scripts) and collapse whitespace."""
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript", "svg", "iframe", "nav", "footer", "header"]):
        tag.decompose()

    title = soup.title.string.strip() if soup.title and soup.title.string else ""
    meta_desc = ""
    meta_tag = soup.find("meta", attrs={"name": "description"})
    if meta_tag and meta_tag.get("content"):
        meta_desc = str(meta_tag["content"]).strip()

    body_text = soup.get_text(separator=" ", strip=True)
    body_text = re.sub(r"\s+", " ", body_text).strip()

    parts = [p for p in [f"Title: {title}" if title else "", f"Meta: {meta_desc}" if meta_desc else "", body_text] if p]
    return "\n".join(parts)


def fetch_url_with_backoff(
    client: httpx.Client,
    url: str,
    max_retries: int = 3,
    base_delay: float = 1.0,
) -> Optional[str]:
    """Fetch a URL with exponential backoff on 429/5xx/transient network errors."""
    for attempt in range(max_retries):
        try:
            resp = client.get(url, follow_redirects=True)
            if resp.status_code == 200 and "text/html" in resp.headers.get("content-type", ""):
                return resp.text
            if resp.status_code in (404, 403, 410):
                return None
            if resp.status_code in (429, 500, 502, 503, 504):
                raise httpx.HTTPStatusError(
                    f"Retryable status {resp.status_code}",
                    request=resp.request,
                    response=resp,
                )
            return None
        except (httpx.TimeoutException, httpx.TransportError, httpx.HTTPStatusError):
            if attempt == max_retries - 1:
                return None
            sleep_s = base_delay * (2 ** attempt) + random.uniform(0.1, 0.5)
            time.sleep(sleep_s)
    return None


def scrape_company_website(
    domain: str,
    timeout_sec: int = 12,
    max_chars: int = 4000,
) -> ScrapeResult:
    """Scrape high-signal pages (/, /pricing, /about, /careers) with token budgeting."""
    clean_domain = normalize_domain(domain)
    scraped_sections: List[str] = []
    pages_scraped: List[str] = []

    headers = {"User-Agent": USER_AGENT, "Accept-Language": "en-US,en;q=0.9"}
    try:
        with httpx.Client(headers=headers, timeout=timeout_sec) as client:
            for path in TARGET_PATHS:
                url = f"https://{clean_domain}{path}"
                html = fetch_url_with_backoff(client, url)
                if not html:
                    continue
                text = clean_html_to_text(html)
                if len(text) < 80:
                    continue
                pages_scraped.append(path)
                # Cap each individual page slice so homepage does not starve /pricing or /careers
                page_budget = max(600, max_chars // len(TARGET_PATHS))
                scraped_sections.append(f"=== PAGE: {path} ===\n{text[:page_budget]}")
    except Exception as exc:
        return ScrapeResult(
            domain=clean_domain,
            status="failed",
            pages_scraped=pages_scraped,
            combined_text="",
            error=str(exc),
        )

    if not scraped_sections:
        return ScrapeResult(
            domain=clean_domain,
            status="failed",
            pages_scraped=[],
            combined_text="",
            error="No readable HTML content retrieved from target paths",
        )

    combined = "\n\n".join(scraped_sections)[:max_chars]
    return ScrapeResult(
        domain=clean_domain,
        status="success",
        pages_scraped=pages_scraped,
        combined_text=combined,
    )
