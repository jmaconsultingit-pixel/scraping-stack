"""
Scraping Stack Health Check Server
===================================
Lightweight HTTP endpoint for service-status dashboard integration.
Runs on localhost:5090. Registered in Hermes OS SERVICE_CHECKS.
"""
import json
import sqlite3
import sys
import os
from http.server import HTTPServer, BaseHTTPRequestHandler
from datetime import datetime

# Add firewall to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "phase0-firewall"))

try:
    from phase0_url_firewall import get_firewall
    firewall = get_firewall()
except Exception as e:
    firewall = None
    print(f"[WARN] Firewall not available: {e}")


class HealthHandler(BaseHTTPRequestHandler):
    """Minimal health check endpoint for :5173 dashboard."""

    def do_GET(self):
        if self.path in ("/", "/api/health"):
            status = self._build_status()
            self._send_json(200 if status["status"] == "ok" else 503, status)
        elif self.path == "/api/health/detailed":
            status = self._build_detailed()
            self._send_json(200, status)
        else:
            self._send_json(404, {"error": "not found"})

    def _build_status(self):
        return {
            "status": "ok",
            "service": "scraping-stack",
            "version": "0.1.0",
            "timestamp": datetime.now().isoformat(),
            "firewall": firewall.health_check() if firewall else "unavailable",
        }

    def _build_detailed(self):
        status = self._build_status()

        # Check component availability
        components = {}
        base = os.path.dirname(__file__)

        for name, filename in [
            ("crawl4ai_secure", "crawl4ai_secure.py"),
            ("metasearch", "metasearch.py"),
            ("playwright_antibot", "playwright_antibot.py"),
            ("url_firewall", "phase0-firewall/phase0_url_firewall.py"),
        ]:
            path = os.path.join(base, filename)
            components[name] = {
                "installed": os.path.exists(path),
                "size_bytes": os.path.getsize(path) if os.path.exists(path) else 0,
            }

        # Check deps
        deps = {}
        for mod in ["crawl4ai", "aiohttp", "playwright"]:
            try:
                __import__(mod)
                deps[mod] = "available"
            except ImportError:
                deps[mod] = "missing"

        status["components"] = components
        status["dependencies"] = deps
        return status

    def _send_json(self, code, data):
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(json.dumps(data, indent=2).encode())

    def log_message(self, format, *args):
        pass  # Silent logging


def main():
    port = 5090
    server = HTTPServer(("127.0.0.1", port), HealthHandler)
    print(f"Scraping Stack health check at http://127.0.0.1:{port}")
    print(f"Health endpoint: http://127.0.0.1:{port}/api/health")
    print(f"Detailed:        http://127.0.0.1:{port}/api/health/detailed")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down.")
        server.shutdown()


if __name__ == "__main__":
    main()
