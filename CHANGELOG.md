# Scraping Stack Changelog

## v0.1.0 (2026-07-25) — "Plan D+ Foundation"

### Phase 0 — URL Classification Firewall
- **Full URL firewall implementation** (`phase0_url_firewall.py`, 437 lines)
  - Four-tier data classification: L1 (public) → L4 (sovereign)
  - Regex-based domain matching with compiled patterns for performance
  - `can_route_external()` decision engine — L3/L4 never leave the machine
  - SQLite audit database with `audit_log` and `circuit_breaker_state` tables
  - Singleton pattern — one shared firewall instance across all engines
- **Circuit breakers** for 4 external dependencies:
  - searxng, finnhub, reddit, yfinance
  - Three-state model: CLOSED → OPEN (3 failures) → HALF_OPEN (5 min timeout) → CLOSED
  - Fails closed — L2+ traffic blocked until breaker resets
- **CLI tooling:**
  - `--status` — health check with breaker states and blocks-today count
  - `--audit [limit]` — query audit log with formatted output

### Crawl4AI Secure Wrapper
- **SecureCrawler** class wrapping Crawl4AI with mandatory firewall gating
- Async context manager pattern (`async with SecureCrawler() as crawler:`)
- Every URL classified before any network I/O — L3/L4 rejected at the gate
- Circuit breaker trips on scrape failures
- Structured output: `{url, success, error, tier, markdown, metadata}`
- CLI: `python crawl4ai_secure.py <url>`

### MetaSearch Engine
- **Python-native federated search** — replaces SearXNG Docker (failed on Windows-only containers)
- Three search backends: DuckDuckGo (HTML), Brave Search (HTML), Google (HTML scrape)
- Parallel async queries via aiohttp with 15s timeout per engine
- MD5-based URL deduplication and cross-engine ranking boost
- Firewall-gated — each backend query passes through `can_route_external()`
- Rate-limit handling: DDG 202 responses trigger retry with 2s backoff
- CLI: `python metasearch.py "query string"`

### Playwright Anti-Bot Browser
- **AntiBotBrowser** class for JavaScript-heavy anti-bot sites (Instagram, TikTok)
- Stealth configuration:
  - 4 rotating User-Agent profiles (Windows Chrome, macOS Safari, Linux Chrome)
  - `navigator.webdriver` → `false`, `chrome.runtime` injection
  - Permissions query spoofing, plugin array faking
  - Anti-detection Chromium flags
- Human-like delays: random 1.5–4.5s initial delay + scroll simulation
- Stagehand (Node.js) integration via `@browserbasehq/stagehand ^3.7.1`
- Firewall-gated — classified as `stagehand-playwright` component
- CLI: `python playwright_antibot.py <url> [wait_selector]`

### SearXNG Configuration
- **`servers/searxng/settings.yml`** — LAN-only private instance on port 8888
- Engines: duckduckgo, google, brave, wikipedia (bing/qwant/yahoo disabled)
- No Redis required for single-instance
- Custom AEGIS user agent string

### Security & Governance
- **APRE Score:** 89.5 / 100 — Tier 1 (full auto-proceed)
- **Council Vote:** 8 approve / 1 abstain / 0 reject — passed
- **Code Review:** 9.07/10 across 7 lenses (security, architecture, performance, readability, testing, maintainability, integration)
- **Data sovereignty:** L3/L4 data never routes externally — enforced at the firewall layer
- **Zero cloud services** — all data and processing on-premises
- **$0 CAD/month** — uninstalled Tavily, replaced with MetaSearch

### Architecture Decisions
- **No Docker for search** — MetaSearch is pure Python (aiohttp), no containers needed
- **Firewall-first design** — every engine inherits protection, no bypass possible
- **Singleton firewall** — consistent audit trail across all scraping engines
- **HTML scraping over API keys** — avoids billing, avoids third-party dependency
- **Circuit breaker pattern** — borrowed from APEX-NORTH trading pipeline

### Deployment Context
- **Host:** Windows 10, this machine
- **Path:** `C:\aegis\200 Projects\Scraping Stack\`
- **GitHub:** [github.com/jmaconsultingit-pixel/scraping-stack](https://github.com/jmaconsultingit-pixel/scraping-stack)
- **Hermes integration:** Health check API → `:5173` dashboard

### Known Limitations
- Google HTML scraping is unreliable (frequent blocks) — DuckDuckGo is primary
- SearXNG Docker requires Linux containers (WSL2) — MetaSearch is the recommended path
- Playwright anti-bot requires Chromium install (`playwright install chromium`)
- No Redis caching layer yet — single-instance SQLite only

### Notes
- Plan D+ architecture spec at `plan-d-plus-architecture.md`
- Hermes skill created at `~/AppData/Local/hermes/skills/scraping-stack/SKILL.md`
- Part of the standardized 9-stage AEGIS Build Pipeline
