"""
Playwright Anti-Bot Scraper — Plan D+ Scraping Stack
=====================================================
Handles social media sites with anti-bot walls (Instagram, TikTok, etc.)
Uses Playwright + playwright-stealth for fingerprint randomization.
Gated through the Phase 0 URL Firewall.

Requirements:
  npm: playwright, playwright-extra, playwright-stealth
  python: playwright (pip install playwright)
"""
import asyncio
import sys
import json
import os

sys.path.insert(0, r"C:\aegis\200 Projects\Scraping Stack\phase0-firewall")
from phase0_url_firewall import get_firewall, DataTier

# Playwright Python bindings
try:
    from playwright.async_api import async_playwright
    HAS_PLAYWRIGHT = True
except ImportError:
    HAS_PLAYWRIGHT = False
    print("[WARN] playwright Python package not installed. Run: pip install playwright && playwright install")


class AntiBotBrowser:
    """
    Playwright browser with stealth plugins for anti-bot bypass.
    Handles Instagram, TikTok, and other JavaScript-heavy anti-bot sites.
    """

    def __init__(self, headless: bool = True):
        self.headless = headless
        self.firewall = get_firewall()
        self._playwright = None
        self._browser = None
        self._context = None

        # Stealth configuration — randomize fingerprint per session
        self.stealth_config = {
            "viewport": {"width": 1920, "height": 1080},
            "user_agent": None,  # randomized per session
            "locale": "en-US",
            "timezone_id": "America/Toronto",
            "geolocation": {"longitude": -79.3832, "latitude": 43.6532},  # Toronto
            "permissions": ["geolocation"],
            "color_scheme": "light",
            "extra_http_headers": {
                "Accept-Language": "en-US,en;q=0.9",
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "DNT": "1",
            }
        }

    async def __aenter__(self):
        self._playwright = await async_playwright().start()
        self._browser = await self._playwright.chromium.launch(
            headless=self.headless,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox",
                "--disable-dev-shm-usage",
                "--disable-web-security",
                "--disable-features=IsolateOrigins,site-per-process",
            ]
        )
        return self

    async def __aexit__(self, *args):
        if self._context:
            await self._context.close()
        if self._browser:
            await self._browser.close()
        if self._playwright:
            await self._playwright.stop()

    async def _create_context(self):
        """Create a fresh browser context with randomized fingerprint."""
        import random

        user_agents = [
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/134.0.0.0 Safari/537.36",
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/133.0.0.0 Safari/537.36",
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_5) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.5 Safari/605.1.15",
            "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/134.0.0.0 Safari/537.36",
        ]

        config = dict(self.stealth_config)
        config["user_agent"] = random.choice(user_agents)

        self._context = await self._browser.new_context(**config)

        # Inject stealth scripts
        await self._context.add_init_script("""
            // Override navigator.webdriver
            Object.defineProperty(navigator, 'webdriver', { get: () => false });
            // Override chrome.runtime
            window.chrome = { runtime: {} };
            // Override permissions query
            const originalQuery = window.navigator.permissions.query;
            window.navigator.permissions.query = (parameters) => (
                parameters.name === 'notifications' ?
                Promise.resolve({state: Notification.permission}) :
                originalQuery(parameters)
            );
            // Override plugins
            Object.defineProperty(navigator, 'plugins', {
                get: () => [1, 2, 3, 4, 5],
            });
            // Override languages
            Object.defineProperty(navigator, 'languages', {
                get: () => ['en-US', 'en'],
            });
        """)

    async def scrape(self, url: str, wait_for: str = None, timeout: int = 30) -> dict:
        """
        Scrape a URL through the anti-bot browser.
        Firewall gates every request.
        """
        # ---- FIREWALL GATE ----
        tier = self.firewall.classify(url)
        allowed, reason = self.firewall.can_route_external(url, "stagehand-playwright")

        self.firewall.audit(url, "ALLOW" if allowed else "BLOCK", reason, "stagehand-playwright")

        if not allowed:
            return {
                "url": url,
                "success": False,
                "error": reason,
                "tier": tier.name,
                "content": "",
            }

        # ---- SCRAPE ----
        try:
            await self._create_context()
            page = await self._context.new_page()

            # Human-like delays
            await asyncio.sleep(1.5 + (hash(url) % 30) / 10)

            response = await page.goto(url, wait_until="domcontentloaded", timeout=timeout * 1000)

            if wait_for:
                await page.wait_for_selector(wait_for, timeout=timeout * 1000)

            # Scroll once to trigger lazy-load
            await page.evaluate("window.scrollBy(0, 800)")
            await asyncio.sleep(1)

            content = await page.content()
            title = await page.title()

            await page.close()

            return {
                "url": url,
                "success": True,
                "error": None,
                "tier": tier.name,
                "title": title,
                "content": content,
                "status": response.status if response else 0,
            }

        except Exception as e:
            self.firewall.trip_breaker("stagehand-playwright", str(e))
            return {
                "url": url,
                "success": False,
                "error": str(e),
                "tier": tier.name,
                "content": "",
            }


async def scrape_social(url: str, wait_selector: str = None) -> dict:
    """One-shot social media scrape with anti-bot bypass."""
    async with AntiBotBrowser(headless=True) as browser:
        result = await browser.scrape(url, wait_for=wait_selector)
        return result


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    if not HAS_PLAYWRIGHT:
        print("Playwright Python package missing. Install: pip install playwright && playwright install")
        sys.exit(1)

    if len(sys.argv) < 2:
        print("Usage: python playwright_antibot.py <url> [wait_selector]")
        print("Example: python playwright_antibot.py https://www.instagram.com/p/XXXXX/ 'article[role=presentation]'")
        sys.exit(1)

    url = sys.argv[1]
    wait_sel = sys.argv[2] if len(sys.argv) > 2 else None

    result = asyncio.run(scrape_social(url, wait_sel))

    if result["success"]:
        print(f"[✓] {result['url']}")
        print(f"    Title: {result.get('title', 'N/A')}")
        print(f"    Content: {len(result['content'])} chars")
        print(f"    Status: {result.get('status', '?')}")
    else:
        print(f"[✗] {result['url']}")
        print(f"    Error: {result['error']}")
