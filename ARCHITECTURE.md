# Scraping Stack — Architecture

## High-Level Data Flow

```
                              ┌─────────────────────────────────────────────┐
                              │          AEGIS ECOSYSTEM                    │
                              │                                             │
  ┌──────────┐                │  ┌───────────────────────────────────────┐  │
  │ External │                │  │        Plan D+ Scraping Stack         │  │
  │  World   │                │  │                                       │  │
  │          │                │  │  ┌───────────────────────────────┐    │  │
  │  News    │◀─── HTTP ──────│──│▶│      PHASE 0 URL FIREWALL      │    │  │
  │  APIs    │                │  │  │                               │    │  │
  │  Social  │                │  │  │  · classify(url) → L1–L4      │    │  │
  │  Finance │                │  │  │  · can_route_external()       │    │  │
  │  Search  │                │  │  │  · audit() → SQLite           │    │  │
  │          │                │  │  │  · health_check() → :5173     │    │  │
  └──────────┘                │  │  └───────────┬───────────────────┘    │  │
                              │  │              │                        │  │
                              │  │    ┌─────────┼─────────┐              │  │
                              │  │    │         │         │              │  │
                              │  │    ▼         ▼         ▼              │  │
                              │  │ ┌──────┐ ┌──────┐ ┌──────────┐       │  │
                              │  │ │Crawl │ │Meta  │ │Playwright│       │  │
                              │  │ │ 4AI  │ │Search│ │Anti-Bot  │       │  │
                              │  │ │      │ │      │ │          │       │  │
                              │  │ │ MD   │ │ JSON │ │ HTML     │       │  │
                              │  │ └──┬───┘ └──┬───┘ └────┬─────┘       │  │
                              │  │    │        │          │             │  │
                              │  │    └────────┼──────────┘             │  │
                              │  │             ▼                        │  │
                              │  │    ┌────────────────┐                │  │
                              │  │    │  Local Storage  │               │  │
                              │  │    │  · Markdown     │               │  │
                              │  │    │  · JSON         │               │  │
                              │  │    │  · SQLite       │               │  │
                              │  │    └────────────────┘                │  │
                              │  └───────────────────────────────────────┘  │
                              │                    │                        │
                              │                    ▼                        │
                              │  ┌───────────────────────────────────────┐  │
                              │  │        AEGIS CONTENT ROUTER           │  │
                              │  │  · Message Bus                        │  │
                              │  │  · Schema Manager                     │  │
                              │  │  · RSS Ingest                         │  │
                              │  └───────────────────────────────────────┘  │
                              │                    │                        │
                              │                    ▼                        │
                              │  ┌───────────────────────────────────────┐  │
                              │  │           APEX-NORTH v5               │  │
                              │  │  · SAGE Pipeline                      │  │
                              │  │  · Kronos Ensemble (76.4% accuracy)   │  │
                              │  │  · OHLC Data Store                    │  │
                              │  └───────────────────────────────────────┘  │
                              └─────────────────────────────────────────────┘
```

---

## Component Architecture

### 1. Phase 0 — URL Firewall

```
                          ┌────────────────────┐
                          │   get_firewall()    │
                          │   (Singleton)       │
                          └─────────┬──────────┘
                                    │
                    ┌───────────────┼───────────────┐
                    │               │               │
                    ▼               ▼               ▼
          ┌──────────────┐ ┌──────────────┐ ┌──────────────┐
          │  Classify     │ │  Route       │ │  Audit       │
          │              │ │              │ │              │
          │ L4 patterns  │ │ L4 → BLOCK   │ │ SQLite DB    │
          │ L3 patterns  │ │ L3 → BLOCK   │ │ audit_log    │
          │ Blocked      │ │ L2 → BREAKER │ │ breaker_state│
          │ L2 trusted   │ │ L1 → ALLOW   │ │              │
          │ Fallback→L1  │ │              │ │              │
          └──────────────┘ └──────────────┘ └──────────────┘
                                    │
                    ┌───────────────┼───────────────┐
                    │               │               │
                    ▼               ▼               ▼
          ┌──────────────┐ ┌──────────────┐ ┌──────────────┐
          │  Circuit     │ │  Health      │ │  Logging     │
          │  Breakers    │ │  Check       │ │              │
          │              │ │              │ │  firewall.log│
          │ searxng      │ │ breakers{}   │ │  INFO/WARN   │
          │ finnhub      │ │ blocks_today │ │              │
          │ reddit       │ │              │ │              │
          │ yfinance     │ │              │ │              │
          └──────────────┘ └──────────────┘ └──────────────┘
```

#### Classification Flow

```
   URL Input: "https://api.finnhub.io/v1/quote?symbol=TSLA"
                         │
                         ▼
            ┌─────────────────────────┐
            │  Extract domain:         │
            │  api.finnhub.io          │
            └────────────┬────────────┘
                         │
            ┌────────────▼────────────┐
            │  L4 patterns?  → NO     │
            │  L3 patterns?  → NO     │
            │  Blocked?      → NO     │
            │  L2 trusted?   → YES!   │
            │  Fallback?     → NOT YET│
            └────────────┬────────────┘
                         │
                         ▼
              Return: DataTier.L2
              Route:  ALLOW (breaker CLOSED)
              Audit:  logged to SQLite
```

#### Circuit Breaker State Machine

```
                    ┌──────────┐
           ┌───────▶│  CLOSED  │◀──────────┐
           │        │ (normal) │           │
           │        └────┬─────┘           │
           │             │                │
           │     3 failures               │
           │             │        success │
           │             ▼                │
           │        ┌──────────┐    ┌────┴─────────┐
           │        │   OPEN   │    │  HALF_OPEN   │
           │        │ (blocked)│───▶│ (1 probe OK) │
           │        └──────────┘    └──────────────┘
           │             5 min timeout
           │
           └─── on_component_success(): reset()
```

---

### 2. Crawl4AI Wrapper

```
  ┌─────────────────────────────────────────────────────┐
  │                  SecureCrawler                       │
  │                                                     │
  │  async with SecureCrawler() as crawler:             │
  │    result, allowed, tier = await crawler.scrape(url)│
  │                                                     │
  │  ┌─────────────────────────────────────────────┐    │
  │  │  1. Firewall.classify(url)                  │    │
  │  │  2. Firewall.can_route_external(url, ...)   │    │
  │  │  3. Firewall.audit(url, action, reason, ...)│    │
  │  │     └─ if BLOCKED: return early             │    │
  │  │                                             │    │
  │  │  4. AsyncWebCrawler.arun(url, config)       │    │
  │  │     └─ headless Chromium                    │    │
  │  │     └─ markdown extraction                  │    │
  │  │     └─ metadata collection                  │    │
  │  │                                             │    │
  │  │  5. On failure: firewall.trip_breaker()     │    │
  │  │  6. Return structured result dict           │    │
  │  └─────────────────────────────────────────────┘    │
  └─────────────────────────────────────────────────────┘
```

---

### 3. MetaSearch Engine

```
  ┌─────────────────────────────────────────────────────┐
  │                MetaSearchEngine                      │
  │                                                     │
  │  async with MetaSearchEngine() as engine:           │
  │    result = await engine.search(query, num=10)      │
  │                                                     │
  │  ┌─────────────────────────────────────────────┐    │
  │  │  Parallel Search (aiohttp)                  │    │
  │  │                                             │    │
  │  │  ┌───────────────┐  Firewall Gate           │    │
  │  │  │ DuckDuckGo     │──── can_route_external() │    │
  │  │  │ html.duckduckgo│                          │    │
  │  │  │ .com/html/     │  202 → retry (2s)       │    │
  │  │  └───────┬───────┘                          │    │
  │  │          │                                   │    │
  │  │  ┌───────▼───────┐                          │    │
  │  │  │ Brave Search   │──── can_route_external() │    │
  │  │  │ search.brave   │                          │    │
  │  │  │ .com/search    │                          │    │
  │  │  └───────┬───────┘                          │    │
  │  │          │                                   │    │
  │  │  ┌───────▼───────┐                          │    │
  │  │  │ Google         │──── can_route_external() │    │
  │  │  │ www.google.com │                          │    │
  │  │  │ /search        │  Low reliability         │    │
  │  │  └───────┬───────┘                          │    │
  │  │          │                                   │    │
  │  │          ▼                                   │    │
  │  │  ┌─────────────────┐                        │    │
  │  │  │  Merge + Dedupe  │                        │    │
  │  │  │  · MD5 URL hash  │                        │    │
  │  │  │  · Cross-engine   │                        │    │
  │  │  │    count boost    │                        │    │
  │  │  └────────┬────────┘                        │    │
  │  │           │                                   │    │
  │  │           ▼                                   │    │
  │  │  {query, total, engines[],                   │    │
  │  │   results[{title,url,snippet,engine,cross}]} │    │
  │  └─────────────────────────────────────────────┘    │
  └─────────────────────────────────────────────────────┘
```

---

### 4. Playwright Anti-Bot Browser

```
  ┌─────────────────────────────────────────────────────┐
  │                AntiBotBrowser                        │
  │                                                     │
  │  async with AntiBotBrowser(headless=True) as browser:│
  │    result = await browser.scrape(url, wait_for)     │
  │                                                     │
  │  ┌─────────────────────────────────────────────┐    │
  │  │  1. Firewall Gate (same as all engines)     │    │
  │  │     · classify → route → audit              │    │
  │  │                                             │    │
  │  │  2. Browser Launch                          │    │
  │  │     · Chromium headless                     │    │
  │  │     · --disable-blink-features=             │    │
  │  │       AutomationControlled                  │    │
  │  │     · --no-sandbox                          │    │
  │  │                                             │    │
  │  │  3. Stealth Context Creation                │    │
  │  │     · Random UA from 4 profiles             │    │
  │  │     · Toronto geolocation                   │    │
  │  │     · DNT: 1 header                         │    │
  │  │     · navigator.webdriver → false           │    │
  │  │     · chrome.runtime injection              │    │
  │  │     · plugin array spoofing                 │    │
  │  │     · permission query override             │    │
  │  │                                             │    │
  │  │  4. Human-Like Navigation                   │    │
  │  │     · Random delay 1.5–4.5s                 │    │
  │  │     · domcontentloaded wait                 │    │
  │  │     · Optional wait_for selector            │    │
  │  │     · Scroll simulation (800px)             │    │
  │  │                                             │    │
  │  │  5. Content Extraction                      │    │
  │  │     · page.content() → full HTML            │    │
  │  │     · page.title() → title                  │    │
  │  │     · response.status → HTTP code           │    │
  │  │                                             │    │
  │  │  6. On Failure: trip breaker                │    │
  │  └─────────────────────────────────────────────┘    │
  └─────────────────────────────────────────────────────┘
```

---

## Integration Points

### Hermes OS Dashboard (`:5173`)

```
  ┌─────────────────────────────────────────────────────┐
  │                 Hermes OS :5173                      │
  │                                                     │
  │  ┌─────────────────────────────────────────────┐    │
  │  │  Service Status Panel                        │    │
  │  │  ┌─────────────────────────────────────────┐│    │
  │  │  │  Scraping Stack  ● operational          ││    │
  │  │  │  · searxng:      CLOSED                 ││    │
  │  │  │  · finnhub:      CLOSED                 ││    │
  │  │  │  · reddit:       CLOSED                 ││    │
  │  │  │  · yfinance:     CLOSED                 ││    │
  │  │  │  · Blocks today: 0                      ││    │
  │  │  └─────────────────────────────────────────┘│    │
  │  └─────────────────────────────────────────────┘    │
  └─────────────────────────────────────────────────────┘
```

The firewall's `health_check()` method returns a dict compatible with the Hermes dashboard's service status API. Integration is pending — wire `GET /api/dashboard/scraping-stack` to call `get_firewall().health_check()`.

### APEX-NORTH v5 (`:5010`)

Scraped data (financial news, SEC filings, social sentiment) feeds into:
- **SAGE Pipeline** — Signal Aggregation & Generation Engine
- **Kronos Ensemble** — 6-factor stacked model (76.4% directional accuracy)
- **OHLC Data Store** — Price data enrichment

### Aegis Content Router (ACR)

- **Message Bus** — Scraping results published as events
- **Schema Manager** — Validates structured output against schemas
- **RSS Ingest** — RSS feed scraping via firewall-gated routes

---

## Security Model

```
  ┌─────────────────────────────────────────────────────┐
  │                 Security Boundaries                   │
  │                                                     │
  │   TRUSTED ZONE (On-Prem)          UNTRUSTED ZONE    │
  │  ┌──────────────────────┐       ┌──────────────────┐│
  │  │  L4: Sovereign       │       │                  ││
  │  │  · Council data      │  ✗───▶│  Internet        ││
  │  │  · Auth tokens       │       │                  ││
  │  │  · APRE endpoint     │       │                  ││
  │  │                      │       │                  ││
  │  │  L3: Confidential    │       │                  ││
  │  │  · Internal services │  ✗───▶│  Internet        ││
  │  │  · Client data       │       │                  ││
  │  │  · Wesco domains     │       │                  ││
  │  │                      │       │                  ││
  │  │  L2: Semi-sensitive  │       │                  ││
  │  │  · Financial APIs    │  ✓───▶│  finnhub.io      ││
  │  │  · Social media      │  ✓───▶│  reddit.com      ││
  │  │                      │       │                  ││
  │  │  L1: Public          │       │                  ││
  │  │  · News sites        │  ✓───▶│  example.com     ││
  │  │  · RSS feeds         │       │                  ││
  │  └──────────────────────┘       └──────────────────┘│
  └─────────────────────────────────────────────────────┘
```

- **No API keys** for paid services — all scraping is via public HTML endpoints
- **No cloud egress** for L3/L4 data — enforced at the firewall, not the application layer
- **All audit trails** stored in on-prem SQLite — never leaves the machine
- **Circuit breakers** prevent cascading failures from external dependency outages

---

## Technology Stack

| Layer | Technology | Purpose |
|-------|-----------|---------|
| **Firewall** | Python 3.11, re (stdlib), sqlite3 (stdlib) | URL classification, audit, breakers |
| **AI Crawling** | Crawl4AI, Playwright (Chromium) | Structured markdown extraction |
| **Search** | aiohttp, Python stdlib | Federated search aggregation |
| **Anti-Bot** | Playwright, Stagehand (Node.js) | Social media scraping |
| **Storage** | SQLite, Markdown, JSON | Audit logs, scraped content |
| **Monitoring** | Hermes :5173 dashboard | Health checks, breaker status |
| **Deployment** | Windows 10, WSL2 (optional SearXNG) | On-premises, $0/month |
