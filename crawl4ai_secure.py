"""
Crawl4AI Integration — Plan D+ Scraping Stack
==============================================
Wraps Crawl4AI with the Phase 0 URL Firewall.
All outbound requests pass through firewall classification.
L3/L4 URLs are blocked before any network request leaves the machine.
"""
import asyncio
import sys
import os

# Add firewall to path
sys.path.insert(0, r"C:\aegis\200 Projects\Scraping Stack\phase0-firewall")
from phase0_url_firewall import get_firewall, DataTier

from crawl4ai import AsyncWebCrawler, CacheMode
from crawl4ai.async_configs import BrowserConfig, CrawlerRunConfig


class SecureCrawler:
    """
    Crawl4AI wrapper with mandatory firewall gating.
    Every URL is classified before scraping. L3/L4 URLs are rejected.
    """

    def __init__(self):
        self.firewall = get_firewall()
        self._crawler: AsyncWebCrawler = None

    async def __aenter__(self):
        self._crawler = AsyncWebCrawler(
            config=BrowserConfig(
                headless=True,
                verbose=False,
            )
        )
        await self._crawler.__aenter__()
        return self

    async def __aexit__(self, *args):
        if self._crawler:
            await self._crawler.__aexit__(*args)

    async def scrape(self, url: str, cache_mode: CacheMode = CacheMode.BYPASS):
        """
        Scrape a URL. Firewall gates every request.
        Returns (result_dict, firewall_allowed, tier).
        """
        # ---- FIREWALL GATE ----
        tier = self.firewall.classify(url)
        allowed, reason = self.firewall.can_route_external(url, "crawl4ai")

        self.firewall.audit(url, "ALLOW" if allowed else "BLOCK", reason, "crawl4ai")

        if not allowed:
            return {
                "url": url,
                "success": False,
                "error": reason,
                "tier": tier.name,
                "markdown": "",
                "metadata": {},
            }, False, tier

        # ---- SCRAPE ----
        try:
            config = CrawlerRunConfig(cache_mode=cache_mode)
            result = await self._crawler.arun(url=url, config=config)

            if not result.success:
                self.firewall.trip_breaker("crawl4ai", f"Scrape failed: {url}")
                return {
                    "url": url,
                    "success": False,
                    "error": result.error_message or "Unknown crawl error",
                    "tier": tier.name,
                    "markdown": "",
                    "metadata": result.metadata or {},
                }, True, tier

            return {
                "url": result.url or url,
                "success": True,
                "error": None,
                "tier": tier.name,
                "markdown": result.markdown or "",
                "metadata": result.metadata or {},
            }, True, tier

        except Exception as e:
            self.firewall.trip_breaker("crawl4ai", str(e))
            return {
                "url": url,
                "success": False,
                "error": str(e),
                "tier": tier.name,
                "markdown": "",
                "metadata": {},
            }, True, tier


async def scrape_url(url: str) -> dict:
    """Quick one-shot scrape with firewall gating."""
    async with SecureCrawler() as crawler:
        result, allowed, tier = await crawler.scrape(url)
        return result


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python crawl4ai_secure.py <url>")
        print("Example: python crawl4ai_secure.py https://example.com")
        sys.exit(1)

    url = sys.argv[1]
    result = asyncio.run(scrape_url(url))

    if result["success"]:
        print(f"[✓] {result['url']}")
        print(f"    Tier: {result['tier']}")
        print(f"    Content: {len(result['markdown'])} chars")
        print(f"    Title: {result['metadata'].get('title', 'N/A')}")
    else:
        print(f"[✗] {result['url']}")
        print(f"    Error: {result['error']}")
