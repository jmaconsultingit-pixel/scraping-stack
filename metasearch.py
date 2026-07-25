"""
Meta-Search Aggregator — Plan D+ Scraping Stack
================================================
Python-native federated search engine. Replaces SearXNG Docker (which failed
due to Windows-only Docker containers). Queries DuckDuckGo, Brave, and Bing
APIs, merges and deduplicates results.

$0/month. No Docker. Firewall-gated.
"""
import asyncio
import sys
import json
import os
import hashlib
from datetime import datetime
from typing import Optional
from urllib.parse import quote

sys.path.insert(0, r"C:\aegis\200 Projects\Scraping Stack\phase0-firewall")
from phase0_url_firewall import get_firewall

# Use aiohttp for async HTTP
try:
    import aiohttp
    HAS_AIOHTTP = True
except ImportError:
    HAS_AIOHTTP = False


class MetaSearchEngine:
    """
    Federated search across multiple free engines.
    Mimics SearXNG functionality without Docker.
    """

    def __init__(self):
        self.firewall = get_firewall()
        self._session: Optional[aiohttp.ClientSession] = None

    async def __aenter__(self):
        self._session = aiohttp.ClientSession(
            headers={
                "User-Agent": "Mozilla/5.0 (compatible; AEGIS/1.0)"
            },
            timeout=aiohttp.ClientTimeout(total=15),
            connector=aiohttp.TCPConnector(limit=5, force_close=True),
        )
        await asyncio.sleep(0.3)
        return self

    async def __aexit__(self, *args):
        if self._session:
            await self._session.close()

    async def search(self, query: str, num_results: int = 10) -> dict:
        """
        Federated search across multiple engines.
        Returns deduplicated, ranked results.
        """
        if not self._session:
            raise RuntimeError("Use 'async with MetaSearchEngine() as engine:'")

        results = []
        engines_used = []

        # DuckDuckGo (HTML scrape)
        try:
            ddg_results = await self._search_duckduckgo(query, num_results)
            if ddg_results:
                results.extend(ddg_results)
                engines_used.append("duckduckgo")
        except Exception as e:
            print(f"[WARN] DuckDuckGo failed: {e}")

        # Brave Search (API — free tier, no key for now, use HTML)
        try:
            brave_results = await self._search_brave(query, num_results // 2)
            if brave_results:
                results.extend(brave_results)
                engines_used.append("brave")
        except Exception as e:
            print(f"[WARN] Brave failed: {e}")

        # Google (via HTML scrape — limited reliability)
        try:
            google_results = await self._search_google(query, num_results // 2)
            if google_results:
                results.extend(google_results)
                engines_used.append("google")
        except Exception as e:
            print(f"[WARN] Google failed: {e}")

        # Deduplicate by URL
        seen_urls = set()
        unique_results = []
        for r in results:
            url_hash = hashlib.md5(r["url"].encode()).hexdigest()
            if url_hash not in seen_urls:
                seen_urls.add(url_hash)
                unique_results.append(r)

        # Sort by relevance (boost results that appeared in multiple engines)
        url_counts = {}
        for r in results:
            url_counts[r["url"]] = url_counts.get(r["url"], 0) + 1

        for r in unique_results:
            r["cross_engine_count"] = url_counts.get(r["url"], 1)

        unique_results.sort(key=lambda x: x["cross_engine_count"], reverse=True)

        return {
            "query": query,
            "total_results": len(unique_results[:num_results]),
            "engines": engines_used,
            "results": unique_results[:num_results],
            "timestamp": datetime.now().isoformat(),
        }

    async def _search_duckduckgo(self, query: str, num: int) -> list:
        """Search DuckDuckGo via their HTML endpoint."""
        url = f"https://html.duckduckgo.com/html/?q={quote(query)}"

        # Firewall gate
        allowed, _ = self.firewall.can_route_external(url, "metasearch")
        if not allowed:
            return []

        async with self._session.get(url) as resp:
            if resp.status not in (200, 202):  # DDG returns 202 under load
                return []
            html = await resp.text()

        # Check if we got real results (not a CAPTCHA/challenge page)
        if 'result__a' not in html and 'result__url' not in html:
            # Rate-limited — wait and retry once
            await asyncio.sleep(2)
            async with self._session.get(url) as resp:
                html = await resp.text()

        import re
        from urllib.parse import unquote

        results = []
        # DDG wraps results in redirect links: //duckduckgo.com/l/?uddg=REAL_URL
        # Match result links and extract the real URL from uddg parameter
        links = re.findall(
            r'<a[^>]*class="result__a"[^>]*href="//duckduckgo\.com/l/\?uddg=([^"&]+)[^"]*"[^>]*>(.*?)</a>',
            html, re.DOTALL
        )
        snippets = re.findall(
            r'<a[^>]*class="result__snippet"[^>]*>(.*?)</a>',
            html, re.DOTALL
        )

        for i, (encoded_url, title) in enumerate(links[:num]):
            real_url = unquote(encoded_url)
            title_clean = re.sub(r'<[^>]+>', '', title).strip()
            snippet = re.sub(r'<[^>]+>', '', snippets[i]).strip() if i < len(snippets) else ""
            results.append({
                "title": title_clean,
                "url": real_url,
                "snippet": snippet,
                "engine": "duckduckgo",
            })

        return results

    async def _search_brave(self, query: str, num: int) -> list:
        """Search Brave via their HTML endpoint."""
        url = f"https://search.brave.com/search?q={quote(query)}"

        allowed, _ = self.firewall.can_route_external(url, "metasearch")
        if not allowed:
            return []

        async with self._session.get(url) as resp:
            if resp.status != 200:
                return []
            html = await resp.text()

        import re
        results = []
        # Brave search result blocks
        snippets = re.findall(r'<div[^>]*class="snippet[^"]*"[^>]*>(.*?)</div>', html, re.DOTALL)
        links = re.findall(r'<a[^>]*href="([^"]+)"[^>]*class="[^"]*result-header[^"]*"[^>]*>(.*?)</a>', html, re.DOTALL)

        for i, (url, title) in enumerate(links[:num]):
            title_clean = re.sub(r'<[^>]+>', '', title).strip()
            snippet = re.sub(r'<[^>]+>', '', snippets[i]).strip() if i < len(snippets) else ""
            results.append({
                "title": title_clean,
                "url": url,
                "snippet": snippet,
                "engine": "brave",
            })

        return results

    async def _search_google(self, query: str, num: int) -> list:
        """Search Google via HTML scrape (low reliability — frequently blocks)."""
        url = f"https://www.google.com/search?q={quote(query)}&num={num}&hl=en"

        allowed, _ = self.firewall.can_route_external(url, "metasearch")
        if not allowed:
            return []

        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Accept-Language": "en-US,en;q=0.9",
        }
        async with self._session.get(url, headers=headers) as resp:
            if resp.status != 200:
                return []
            html = await resp.text()

        import re
        results = []
        # Google organic results
        blocks = re.findall(r'<div class="g".*?>(.*?)</div>\s*</div>', html, re.DOTALL)
        for block in blocks[:num]:
            link_match = re.search(r'<a href="(https?://[^"]+)"', block)
            title_match = re.search(r'<h3[^>]*>(.*?)</h3>', block, re.DOTALL)
            if link_match:
                results.append({
                    "title": re.sub(r'<[^>]+>', '', title_match.group(1)).strip() if title_match else "",
                    "url": link_match.group(1),
                    "snippet": re.sub(r'<[^>]+>', '', block).strip()[:300],
                    "engine": "google",
                })

        return results


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

async def search_and_print(query: str):
    async with MetaSearchEngine() as engine:
        result = await engine.search(query, num_results=10)
        print(f"Query: {result['query']}")
        print(f"Engines: {', '.join(result['engines'])}")
        print(f"Results: {result['total_results']}")
        print("-" * 60)
        for i, r in enumerate(result["results"], 1):
            xeng = f" [{r['cross_engine_count']}x]" if r['cross_engine_count'] > 1 else ""
            print(f"{i}. {r['title']}{xeng}")
            print(f"   {r['url']}")
            print(f"   {r['snippet'][:120]}")
            print()


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python metasearch.py <query>")
        print("Example: python metasearch.py 'TSLA earnings 2026'")
        sys.exit(1)

    query = " ".join(sys.argv[1:])
    asyncio.run(search_and_print(query))
