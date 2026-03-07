"""
Abstract base scraper — MOD-023A (TASK-V1.1-007)

All source-specific scrapers extend this class and implement:
  - parse(html: str) -> dict  — extract vehicle data from HTML
  - build_url(make, model, year) -> str  — build source-specific URL

Dev mode: when SCRAPING_USER_AGENT is empty, returns mock data
instead of making real HTTP requests.
"""
import hashlib
import logging
from abc import ABC, abstractmethod
from typing import Any

import httpx

from app.config import settings

logger = logging.getLogger(__name__)


class BaseScraper(ABC):
    """Abstract base for all vehicle document scrapers."""

    source_type: str  # Override in subclass: manufacturer | carwale | zigwheels | teambhp

    def __init__(self) -> None:
        self._timeout = getattr(settings, "SCRAPING_REQUEST_TIMEOUT", 30)
        self._user_agent = getattr(settings, "SCRAPING_USER_AGENT", "")

    @property
    def is_dev_mode(self) -> bool:
        """Dev mode when no user agent configured — return mock data."""
        return not self._user_agent

    @abstractmethod
    def parse(self, html: str, make: str, model: str, year: int | None) -> dict[str, Any]:
        """
        Parse HTML content into structured vehicle document data.

        Returns dict with keys like:
          service_intervals, fluid_specs, known_issues,
          warning_lights, maintenance_notes, common_problems
        """
        ...

    @abstractmethod
    def build_url(self, make: str, model: str, year: int | None) -> str:
        """Build the source-specific URL for a vehicle."""
        ...

    async def fetch(self, url: str) -> str | None:
        """
        Fetch HTML content from URL.
        Returns None on failure (logged, not raised).
        In dev mode, returns mock HTML.
        """
        if self.is_dev_mode:
            logger.info("[DEV] Mock fetch for %s", url)
            return self._mock_html()

        try:
            async with httpx.AsyncClient(
                timeout=self._timeout,
                headers={
                    "User-Agent": self._user_agent,
                    "Accept": "text/html,application/xhtml+xml",
                    "Accept-Language": "en-IN,en;q=0.9",
                },
                follow_redirects=True,
            ) as client:
                resp = await client.get(url)
                resp.raise_for_status()
                return resp.text
        except httpx.HTTPError as e:
            logger.warning("Scrape failed for %s: %s", url, str(e))
            return None

    async def scrape(
        self, url: str, make: str, model: str, year: int | None
    ) -> tuple[dict[str, Any] | None, str | None]:
        """
        Full scrape pipeline: fetch → parse → hash.

        Returns:
          (parsed_data, content_hash) on success
          (None, None) on failure
        """
        html = await self.fetch(url)
        if html is None:
            return None, None

        try:
            data = self.parse(html, make, model, year)
            content_hash = self.compute_hash(html)
            return data, content_hash
        except Exception as e:
            logger.error("Parse failed for %s [%s]: %s", url, self.source_type, str(e))
            return None, None

    @staticmethod
    def compute_hash(content: str) -> str:
        """SHA-256 hash of content for deduplication."""
        return hashlib.sha256(content.encode("utf-8")).hexdigest()

    def _mock_html(self) -> str:
        """Return minimal mock HTML for dev mode."""
        return "<html><body><div class='vehicle-data'>Mock data</div></body></html>"

    def _mock_data(self, make: str, model: str, year: int | None) -> dict[str, Any]:
        """Return mock parsed data for dev mode."""
        return {
            "make": make,
            "model": model,
            "year": year,
            "source": self.source_type,
            "service_intervals": {
                "oil_change": {"km": 5000, "months": 6},
                "air_filter": {"km": 15000, "months": 12},
                "timing_belt": {"km": 60000, "months": 48},
                "brake_pads": {"km": 30000, "months": 24},
                "tyre_rotation": {"km": 10000, "months": 12},
                "coolant_flush": {"km": 40000, "months": 36},
                "spark_plugs": {"km": 30000, "months": 24},
                "transmission_fluid": {"km": 40000, "months": 36},
            },
            "fluid_specs": {
                "engine_oil": "0W-20 Synthetic",
                "coolant": "50/50 premixed",
                "brake_fluid": "DOT 4",
                "transmission_fluid": "ATF Type IV",
            },
            "known_issues": [
                {
                    "issue": "Engine knocking at cold start",
                    "severity": "low",
                    "description": "Common in first 1-2 minutes of cold start. Usually resolves after engine warms up.",
                },
                {
                    "issue": "AC compressor noise",
                    "severity": "medium",
                    "description": "May develop clicking noise after 50,000 km. Compressor clutch may need replacement.",
                },
            ],
            "warning_lights": [
                {
                    "name": "Check Engine Light",
                    "icon": "engine",
                    "color": "yellow",
                    "urgency": "medium",
                    "meaning": "Engine management system has detected an issue.",
                    "action": "Check fuel cap first. If persists, run diagnostic.",
                    "can_drive": True,
                },
                {
                    "name": "Oil Pressure Warning",
                    "icon": "oil",
                    "color": "red",
                    "urgency": "high",
                    "meaning": "Engine oil pressure is critically low.",
                    "action": "Stop driving immediately. Check oil level.",
                    "can_drive": False,
                },
            ],
            "maintenance_notes": f"Standard maintenance schedule for {make} {model}"
            + (f" {year}" if year else "")
            + ". Follow manufacturer recommendations.",
            "common_problems": [
                {
                    "problem": "Suspension noise over bumps",
                    "typical_km": 40000,
                    "fix": "Replace stabilizer link bushings",
                    "cost_range": "₹2,000 – ₹4,000",
                },
            ],
        }
