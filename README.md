# Plan D+ Scraping Stack

**$0 CAD / month — 100% Open Source, On-Premises**

The AEGIS ecosystem's unified scraping infrastructure. A multi-engine scraping pipeline guarded by a tiered URL classification firewall. All outbound requests are classified before any network call leaves the machine. L3/L4 (confidential/sovereign) data never routes externally.

> **APRE Score:** 89.5 — Tier 1 · **Council Vote:** 8/1/0 · **Code Review:** 9.07/10 across 7 lenses

---

## Overview

The Scraping Stack replaces costly SaaS scraping services (Tavily, ScrapingBee, BrightData) with a self-hosted alternative that costs $0/month. It integrates directly with the AEGIS ecosystem — Hermes OS, APEX-NORTH, and the Aegis Content Router — providing:

- **URL Classification Firewall** — Every URL is classified into L1–L4 data tiers before any network I/O
- **Circuit Breakers** — External dependency failures trip breakers; L2+ traffic fails closed to on-prem fallback
- **Federated Meta-Search** — DuckDuckGo + Brave + Google aggregation (replaces SearXNG Docker)
- **AI-Ready Crawling** — Crawl4AI integration for structured markdown extraction
- **Anti-Bot Browser** — Playwright + stealth fingerprint randomization for social media

| Component | Role | Cost |
|-----------|------|------|
| **Phase 0 Firewall** | Tiered URL classification (L1–L4), audit logging, circuit breakers | $0 |
| **Crawl4AI Wrapper** | AI-optimized web crawling with markdown extraction | $0 |
| **MetaSearch Engine** | Federated search across DuckDuckGo, Brave, Google | $0 |
| **Playwright Anti-Bot** | JavaScript-heavy sites, anti-bot bypass, fingerprint randomization | $0 |
| **SearXNG (optional)** | Self-hosted search aggregator (Docker fallback) | $0 |

---

## Architecture

```
                        ┌─────────────────────────────────────┐
                        │         AEGIS Scraping Stack         │
                        └─────────────────────────────────────┘

   External World              Phase 0 Firewall             Scraping Engines
  ┌──────────────┐         ┌─────────────────────┐         ┌──────────────────┐
  │  Public APIs  │────────▶│  L1: Allow External  │────────▶│  Crawl4AI        │
  │  RSS Feeds    │         │  L2: Allow + Log     │         │  (AI-structured)  │
  │  News Sites   │         │  L3: On-Prem Only    │────────▶│                  │
  └──────────────┘         │  L4: Block Always    │         │  MetaSearch      │
                            │                      │────────▶│  (DuckDuckGo +    │
  ┌──────────────┐         │  Circuit Breakers    │         │   Brave + Google) │
  │  Social Media │────────▶│  · searxng           │────────▶│                  │
  │  (Instagram,  │         │  · finnhub           │         │  Playwright      │
  │   TikTok)     │         │  · reddit            │────────▶│  (Anti-Bot)      │
  └──────────────┘         │  · yfinance          │         └────────┬─────────┘
                            └──────────┬──────────┘                  │
                                       │                             │
                                       ▼                             ▼
                            ┌──────────────────┐         ┌──────────────────┐
                            │   Audit Log DB   │         │   Local Storage  │
                            │  (SQLite, on-prem)│         │  (Markdown/JSON) │
                            └──────────────────┘         └──────────────────┘

   Monitoring
  ┌──────────────────────────────────────────────────────────────────────┐
  │  Hermes :5173 Dashboard  ◀──  Health Check API  ◀──  Firewall Status │
  │  Breaker State · Tiers Blocked Today · Component Health · Audit Log  │
  └──────────────────────────────────────────────────────────────────────┘
```

### Data Tiers

| Tier | Classification | Routing Rule |
|------|---------------|--------------|
| **L1** | Public, non-sensitive (news, RSS, public APIs) | External allowed |
| **L2** | Semi-sensitive (financial data, market APIs) | External allowed, logged |
| **L3** | Confidential (internal services, client data) | On-prem only — blocked externally |
| **L4** | Sovereign (credentials, council data, auth) | NEVER routes externally |

### Circuit Breaker Flow

```
   Normal Operation                    Dependency Failure
  ┌─────────────────┐              ┌─────────────────────────┐
  │  CLOSED          │    3 fails   │  OPEN                    │
  │  (all traffic    │─────────────▶│  (L2+ blocked,           │
  │   flows)         │              │   on-prem fallback only) │
  └─────────────────┘              └───────────┬─────────────┘
        ▲                                      │
        │        success                       │ 5 min timeout
        │                                      ▼
  ┌─────────────────┐              ┌─────────────────────────┐
  │  CLOSED          │◀────────────│  HALF_OPEN               │
  │  (normal)        │   success   │  (one probe allowed)     │
  └─────────────────┘              └─────────────────────────┘
```

---

## Component Reference

### Phase 0 — URL Firewall (`phase0-firewall/phase0_url_firewall.py`)

The gatekeeper. Every outbound scraping request passes through this first.

```bash
# Classify a single URL
python phase0-firewall/phase0_url_firewall.py https://finnhub.io/api/v1/quote

# Check firewall status (breakers, blocks today)
python phase0-firewall/phase0_url_firewall.py --status

# View audit log
python phase0-firewall/phase0_url_firewall.py --audit 20
```

**Key features:**
- Regex-based domain classification into L1–L4 tiers
- Circuit breakers for searxng, finnhub, reddit, yfinance
- SQLite audit log with full request history
- Singleton pattern — one firewall instance across all engines

### Crawl4AI Secure Wrapper (`crawl4ai_secure.py`)

AI-optimized web crawler producing structured markdown output. Every request is firewall-gated.

```bash
# Scrape a single URL
python crawl4ai_secure.py https://example.com
```

```python
# Programmatic usage
from crawl4ai_secure import scrape_url
import asyncio

result = asyncio.run(scrape_url("https://example.com"))
# result = {"url": "...", "success": True, "markdown": "...", "tier": "L1", ...}
```

### MetaSearch Engine (`metasearch.py`)

Python-native federated search — replaces SearXNG Docker. Queries DuckDuckGo, Brave, and Google in parallel, deduplicates, and ranks results.

```bash
# Search across all engines
python metasearch.py "TSLA earnings 2026"
```

```python
# Programmatic usage
from metasearch import MetaSearchEngine
import asyncio

async def search():
    async with MetaSearchEngine() as engine:
        result = await engine.search("AI stocks 2026", num_results=10)
        for r in result["results"]:
            print(f"{r['title']} — {r['url']} [{r['cross_engine_count']}x]")

asyncio.run(search())
```

### Playwright Anti-Bot Browser (`playwright_antibot.py`)

Handles JavaScript-heavy anti-bot sites (Instagram, TikTok). Browser fingerprint randomization, human-like delays, stealth script injection.

```bash
# Scrape a social media page
python playwright_antibot.py https://www.instagram.com/p/XXXXX/ "article[role=presentation]"
```

**Stealth features:**
- Randomized User-Agent per session (4 rotating profiles)
- `navigator.webdriver` override → `false`
- `chrome.runtime` injection
- Permissions query spoofing
- Anti-detection Chromium flags (`--disable-blink-features=AutomationControlled`)

### SearXNG (Optional) — `servers/searxng/settings.yml`

Self-hosted search aggregator via Docker. Configured as a LAN-only private instance on port 8888. The MetaSearch engine (`metasearch.py`) is the primary search backend; SearXNG is a fallback if Docker is available.

---

## Quick Start

### Prerequisites

- Python 3.11+
- Node.js 18+ (for Playwright/stagehand)
- Git

### Installation

```bash
# Clone the repo
git clone https://github.com/jmaconsultingit-pixel/scraping-stack.git
cd scraping-stack

# Python dependencies
pip install crawl4ai aiohttp playwright

# Playwright browsers
playwright install chromium

# Node.js dependencies (stagehand for advanced anti-bot)
npm install
```

### Verify

```bash
# Test the firewall
python phase0-firewall/phase0_url_firewall.py --status

# Test a search
python metasearch.py "test query"

# Test a scrape
python crawl4ai_secure.py https://example.com
```

---

## Configuration

### Firewall Domain Lists

Edit `phase0-firewall/phase0_url_firewall.py` to add or remove domains from:

| Variable | Purpose |
|----------|---------|
| `L2_TRUSTED` | External domains allowed with logging (financial APIs, social media) |
| `L3_DOMAINS` | Internal/LAN domains — on-prem only |
| `L4_DOMAINS` | Sovereign domains — never route externally |
| `BLOCKED_DOMAINS` | Known-malicious domains — blocked outright |

### Circuit Breaker Tuning

```python
# In phase0_url_firewall.py, per-breaker:
CircuitBreaker(
    name="searxng",
    failure_threshold=3,        # failures before trip
    reset_timeout_seconds=300   # seconds before HALF_OPEN
)
```

### Database Paths

| Database | Default Path |
|----------|-------------|
| Firewall Audit DB | `phase0-firewall/firewall_audit.db` |
| Firewall Log | `phase0-firewall/firewall.log` |

---

## Integration with Hermes

The scraping stack reports health to the Hermes OS dashboard at `:5173`:

```python
from phase0_url_firewall import get_firewall

fw = get_firewall()
health = fw.health_check()
# {
#   "firewall": "operational",
#   "breakers": {"searxng": "CLOSED", "finnhub": "CLOSED", ...},
#   "tiers_blocked_today": 0
# }
```

### Hermes Skill

A Hermes skill (`scraping-stack`) is available at `~/AppData/Local/hermes/skills/scraping-stack/SKILL.md` providing usage patterns, CLI examples, and troubleshooting guidance for all four components.

### AEGIS Build Pipeline

This project follows the standardized 9-stage AEGIS Build Pipeline (see `aegis-build-pipeline` skill):
1. S0 VERIFY → 2. S1 INSTALL → ... → 8. S8 DOCUMENT → 9. S9 COMMIT

Stage gating uses the APRE scoring framework — this project scored 89.5 (Tier 1, full auto-proceed).

---

## Costs

| Line Item | Monthly Cost |
|-----------|-------------|
| Scraping SaaS (Tavily/ScrapingBee/BrightData) | **$0** (replaced) |
| SearXNG (self-hosted) | **$0** |
| Crawl4AI (OSS) | **$0** |
| Playwright (OSS) | **$0** |
| Compute (on-prem, existing infra) | **$0** |
| **Total** | **$0 CAD / month** |

---

## License

MIT License — see [LICENSE](LICENSE) file.

---

## Project Structure

```
Scraping Stack/
├── README.md                          # This file
├── ARCHITECTURE.md                    # Architecture diagrams and data flow
├── CHANGELOG.md                       # Version history
├── .gitignore                         # Git ignore rules
├── plan-d-plus-architecture.md        # Original Plan D+ architecture spec
│
├── phase0-firewall/
│   ├── phase0_url_firewall.py         # URL classification, audit, circuit breakers
│   ├── firewall_audit.db              # SQLite audit database
│   └── firewall.log                   # Firewall activity log
│
├── crawl4ai_secure.py                 # Crawl4AI wrapper with firewall gating
├── metasearch.py                      # Federated search engine (DDG + Brave + Google)
├── playwright_antibot.py              # Playwright anti-bot browser with stealth
│
├── servers/
│   └── searxng/
│       └── settings.yml               # SearXNG configuration (Docker optional)
│
├── package.json                       # Node.js deps (stagehand)
└── package-lock.json
```

---

*Part of the AEGIS Ecosystem — [APEX-NORTH](https://github.com/jmaconsultingit-pixel/apex-north) · [Hermes OS](https://github.com/jmaconsultingit-pixel/hermes-os)*
