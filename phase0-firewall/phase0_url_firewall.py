"""
Phase 0 — URL Classification Firewall
=======================================
Plan D+ — AEGIS Scraping Stack
$0 CAD — 100% OSS, on-premises

Guards every outbound scraping request. Classifies URLs into data tiers and
enforces routing rules: L1/L2 may route externally, L3/L4 must stay on-prem.

Tiers:
  L1 — Public, non-sensitive (news sites, public APIs, RSS feeds)
  L2 — Semi-sensitive (financial data, market data — external OK but logged)
  L3 — Confidential (client data, internal dashboards, proprietary analysis)
  L4 — Sovereign (credentials, council data, auth tokens — NEVER leaves)

Circuit Breaker: if any external dependency fails (e.g., SearXNG, Finnhub),
all L2+ traffic fails closed to on-prem fallback until the breaker resets.
"""
import re
import json
import sqlite3
import logging
from datetime import datetime, timedelta
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional
from urllib.parse import urlparse

# ---------------------------------------------------------------------------
# Data tier enum
# ---------------------------------------------------------------------------

class DataTier(Enum):
    L1 = 1  # Public, non-sensitive
    L2 = 2  # Semi-sensitive, external OK with logging
    L3 = 3  # Confidential — on-prem only
    L4 = 4  # Sovereign — never leaves, block all external

# ---------------------------------------------------------------------------
# Audit record
# ---------------------------------------------------------------------------

@dataclass
class AuditRecord:
    timestamp: str
    url: str
    domain: str
    tier: DataTier
    action: str           # "ALLOW", "BLOCK", "FALLBACK"
    reason: str
    source_component: str  # e.g. "Crawl4AI", "yt-dlp", "SearXNG"

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

# Domains that are ALWAYS on-prem only (L3/L4)
L3_DOMAINS = [
    # Internal LAN
    r"^(.*\.)?192\.168\.105\.\d+$",
    r"^(.*\.)?100\.\d+\.\d+\.\d+$",       # Tailscale
    r"^localhost$",
    r"^127\.0\.0\.1$",
    # AEGIS internal services
    r"^(.*\.)?apex-aegis\.local$",
    r"^(.*\.)?hermes-os\.local$",
    # Client domains (Wesco)
    r"^(.*\.)?wescodist\.com$",
    r"^(.*\.)?wesco\.ca$",
]

L4_DOMAINS = [
    # Credentials, auth, council data — NEVER external
    r"^(.*\.)?aegis-council\.local$",
    r"^192\.168\.105\.248:8005$",           # Hermes OS auth
    r"^192\.168\.105\.248:5010$",           # APEX-NORTH backend
    # Financial execution
    r"^192\.168\.105\.\d+:8002$",           # APRE endpoint
]

# External domains that are TRUSTED (L2 — allowed but logged)
L2_TRUSTED = [
    # Financial data (free tier APIs)
    r"^finnhub\.io$",
    r"^api\.finnhub\.io$",
    r"^www\.sec\.gov$",
    r"^data\.sec\.gov$",
    r"^query1\.finance\.yahoo\.com$",
    r"^query2\.finance\.yahoo\.com$",
    r"^finance\.yahoo\.com$",
    # Social media APIs (read-only)
    r"^oauth\.reddit\.com$",
    r"^www\.reddit\.com$",
    r"^api\.reddit\.com$",
    # YouTube (no auth — yt-dlp reads public pages)
    r"^www\.youtube\.com$",
    r"^m\.youtube\.com$",
    r"^youtu\.be$",
    # Search aggregators (SearXNG federates through these)
    r"^www\.google\.com$",
    r"^www\.bing\.com$",
    r"^duckduckgo\.com$",
    r"^search\.brave\.com$",
    # Package registries (pip/pypi)
    r"^pypi\.org$",
    r"^files\.pythonhosted\.org$",
]

# Domains explicitly BLOCKED (scam, phishing, known-bad)
BLOCKED_DOMAINS = [
    r"^(.*\.)?telegram-prize\.ru$",
    r"^(.*\.)?crypto-giveaway\.xyz$",
    r"^(.*\.)?free-tokens\.click$",
]

# ---------------------------------------------------------------------------
# Circuit breaker
# ---------------------------------------------------------------------------

@dataclass
class CircuitBreaker:
    """Tracks external dependency health. Fails closed (on-prem only) on trip."""
    name: str
    failure_threshold: int = 3
    reset_timeout_seconds: int = 300  # 5 minutes
    failure_count: int = 0
    last_failure: Optional[datetime] = None
    state: str = "CLOSED"  # CLOSED (ok), OPEN (blocked), HALF_OPEN (testing)

    def record_failure(self):
        self.failure_count += 1
        self.last_failure = datetime.now()
        if self.failure_count >= self.failure_threshold:
            self.state = "OPEN"

    def record_success(self):
        self.failure_count = 0
        self.state = "CLOSED"

    def should_attempt(self) -> bool:
        if self.state == "CLOSED":
            return True
        if self.state == "OPEN":
            if self.last_failure and \
               (datetime.now() - self.last_failure).seconds > self.reset_timeout_seconds:
                self.state = "HALF_OPEN"
                return True
            return False
        return True  # HALF_OPEN — let one through

# ---------------------------------------------------------------------------
# Main firewall class
# ---------------------------------------------------------------------------

class URLFirewall:
    """Classifies URLs, enforces tier-based routing, logs audits."""

    def __init__(self, db_path: str = None, log_path: str = None):
        self.db_path = db_path or r"C:\aegis\200 Projects\Scraping Stack\phase0-firewall\firewall_audit.db"
        self.log_path = log_path or r"C:\aegis\200 Projects\Scraping Stack\phase0-firewall\firewall.log"

        # Compile regex patterns
        self.l3_patterns = [re.compile(p, re.IGNORECASE) for p in L3_DOMAINS]
        self.l4_patterns = [re.compile(p, re.IGNORECASE) for p in L4_DOMAINS]
        self.l2_patterns = [re.compile(p, re.IGNORECASE) for p in L2_TRUSTED]
        self.blocked_patterns = [re.compile(p, re.IGNORECASE) for p in BLOCKED_DOMAINS]

        # Circuit breakers for each external dependency
        self.breakers = {
            "searxng": CircuitBreaker(name="searxng"),
            "finnhub": CircuitBreaker(name="finnhub"),
            "reddit": CircuitBreaker(name="reddit"),
            "yfinance": CircuitBreaker(name="yfinance"),
        }

        # Setup logging
        logging.basicConfig(
            filename=self.log_path,
            level=logging.INFO,
            format="%(asctime)s | %(levelname)s | %(message)s"
        )
        self.logger = logging.getLogger("URLFirewall")

        # Setup audit DB
        self._init_db()

    def _init_db(self):
        conn = sqlite3.connect(self.db_path)
        c = conn.cursor()
        c.execute("""
            CREATE TABLE IF NOT EXISTS audit_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                url TEXT NOT NULL,
                domain TEXT NOT NULL,
                tier TEXT NOT NULL,
                action TEXT NOT NULL,
                reason TEXT,
                source_component TEXT,
                circuit_breaker_state TEXT
            )
        """)
        c.execute("""
            CREATE TABLE IF NOT EXISTS circuit_breaker_state (
                name TEXT PRIMARY KEY,
                state TEXT NOT NULL,
                failure_count INTEGER DEFAULT 0,
                last_failure TEXT,
                updated_at TEXT
            )
        """)
        conn.commit()
        conn.close()

    # ------------------------------------------------------------------
    # Classification
    # ------------------------------------------------------------------

    def classify(self, url: str) -> DataTier:
        """Classify a URL into its data tier."""
        if not url:
            return DataTier.L1

        domain = self._extract_domain(url)

        # Check L4 first (highest sensitivity)
        for pattern in self.l4_patterns:
            if pattern.search(domain) or pattern.search(url):
                return DataTier.L4

        # Check L3
        for pattern in self.l3_patterns:
            if pattern.search(domain) or pattern.search(url):
                return DataTier.L3

        # Check blocked
        for pattern in self.blocked_patterns:
            if pattern.search(domain):
                return DataTier.L4  # Treat blocked as L4 = never route

        # Check trusted L2
        for pattern in self.l2_patterns:
            if pattern.search(domain):
                return DataTier.L2

        # Everything else is L1 (public)
        return DataTier.L1

    def _extract_domain(self, url: str) -> str:
        """Extract domain from URL."""
        try:
            parsed = urlparse(url)
            return parsed.netloc or parsed.path.split("/")[0]
        except Exception:
            return url

    # ------------------------------------------------------------------
    # Routing decision
    # ------------------------------------------------------------------

    def can_route_external(self, url: str, source_component: str = "unknown") -> tuple[bool, str]:
        """
        Decide if a URL can be routed externally.
        Returns (allowed, reason).
        """
        tier = self.classify(url)
        domain = self._extract_domain(url)

        if tier == DataTier.L4:
            return False, f"L4 SOVEREIGN — '{domain}' never routes externally"

        if tier == DataTier.L3:
            return False, f"L3 CONFIDENTIAL — '{domain}' must stay on-prem"

        # L2: check circuit breaker for this component
        if tier == DataTier.L2:
            breaker = self.breakers.get(source_component)
            if breaker and breaker.state == "OPEN":
                return False, f"Circuit breaker OPEN for {source_component} — routing to fallback"

        # L1 or L2 with healthy breaker
        return True, f"Allowed — {tier.name} tier"

    # ------------------------------------------------------------------
    # Audit logging
    # ------------------------------------------------------------------

    def audit(self, url: str, action: str, reason: str,
              source_component: str = "unknown") -> AuditRecord:
        """Log an audit record and return it."""
        tier = self.classify(url)
        domain = self._extract_domain(url)
        timestamp = datetime.now().isoformat()

        record = AuditRecord(
            timestamp=timestamp,
            url=url,
            domain=domain,
            tier=tier,
            action=action,
            reason=reason,
            source_component=source_component
        )

        # Write to DB
        conn = sqlite3.connect(self.db_path)
        c = conn.cursor()
        c.execute("""
            INSERT INTO audit_log (timestamp, url, domain, tier, action, reason, source_component, circuit_breaker_state)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (record.timestamp, record.url, record.domain, record.tier.name,
              record.action, record.reason, record.source_component,
              self.breakers.get(source_component, CircuitBreaker(name="none")).state))
        conn.commit()
        conn.close()

        # Log
        self.logger.info(
            f"TIER={record.tier.name} ACTION={record.action} "
            f"COMPONENT={record.source_component} DOMAIN={record.domain} "
            f"REASON={record.reason}"
        )

        return record

    # ------------------------------------------------------------------
    # Circuit breaker control
    # ------------------------------------------------------------------

    def trip_breaker(self, component: str, reason: str = ""):
        """Trip a circuit breaker (called when external dependency fails)."""
        if component in self.breakers:
            self.breakers[component].record_failure()
            self.logger.warning(
                f"CIRCUIT BREAKER: {component} failure #{self.breakers[component].failure_count} "
                f"— state={self.breakers[component].state} — {reason}"
            )

    def reset_breaker(self, component: str):
        """Reset a circuit breaker (called on successful recovery)."""
        if component in self.breakers:
            self.breakers[component].record_success()
            self.logger.info(f"CIRCUIT BREAKER: {component} reset to CLOSED")

    def breaker_status(self, component: str) -> str:
        """Get circuit breaker state."""
        if component in self.breakers:
            return self.breakers[component].state
        return "UNKNOWN"

    # ------------------------------------------------------------------
    # Health check (for :5173 dashboard)
    # ------------------------------------------------------------------

    def health_check(self) -> dict:
        """Return health status for dashboard integration."""
        return {
            "firewall": "operational",
            "breakers": {
                name: b.state for name, b in self.breakers.items()
            },
            "tiers_blocked_today": self._count_blocks_today(),
        }

    def _count_blocks_today(self) -> int:
        """Count blocked requests in the last 24 hours."""
        try:
            conn = sqlite3.connect(self.db_path)
            c = conn.cursor()
            cutoff = (datetime.now() - timedelta(hours=24)).isoformat()
            c.execute(
                "SELECT COUNT(*) FROM audit_log WHERE action='BLOCK' AND timestamp >= ?",
                (cutoff,)
            )
            count = c.fetchone()[0]
            conn.close()
            return count
        except Exception:
            return -1


# ---------------------------------------------------------------------------
# Singleton
# ---------------------------------------------------------------------------

_firewall_instance: Optional[URLFirewall] = None

def get_firewall() -> URLFirewall:
    """Get or create the singleton firewall instance."""
    global _firewall_instance
    if _firewall_instance is None:
        _firewall_instance = URLFirewall()
    return _firewall_instance


# ---------------------------------------------------------------------------
# CLI for testing
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import sys

    fw = get_firewall()

    if len(sys.argv) < 2:
        print("Usage: python phase0_url_firewall.py <url> [source_component]")
        print("       python phase0_url_firewall.py --status")
        print("       python phase0_url_firewall.py --audit [limit]")
        sys.exit(0)

    if sys.argv[1] == "--status":
        status = fw.health_check()
        print(json.dumps(status, indent=2))
        sys.exit(0)

    if sys.argv[1] == "--audit":
        limit = int(sys.argv[2]) if len(sys.argv) > 2 else 20
        conn = sqlite3.connect(fw.db_path)
        c = conn.cursor()
        c.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,))
        for row in c.fetchall():
            print(f"[{row[1][:19]}] {row[3]:20s} TIER={row[4]} ACTION={row[5]} "
                  f"COMPONENT={row[7]} REASON={row[6]}")
        conn.close()
        sys.exit(0)

    url = sys.argv[1]
    source = sys.argv[2] if len(sys.argv) > 2 else "cli-test"

    tier = fw.classify(url)
    allowed, reason = fw.can_route_external(url, source)
    fw.audit(url, "ALLOW" if allowed else "BLOCK", reason, source)

    print(f"URL:      {url}")
    print(f"Tier:     {tier.name}")
    print(f"External: {'YES' if allowed else 'NO — ' + reason}")
    print(f"Breakers: {json.dumps(fw.health_check()['breakers'])}")
