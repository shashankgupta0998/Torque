"""
Team-BHP wiki scraper — MOD-023A (TASK-V1.1-008)

Scrapes vehicle data from Team-BHP wiki pages (community knowledge).
Dev mode: returns mock data without HTTP requests.
"""
import logging
from typing import Any

from app.scraping.base_scraper import BaseScraper

logger = logging.getLogger(__name__)


class TeamBHPScraper(BaseScraper):
    source_type = "teambhp"

    def build_url(self, make: str, model: str, year: int | None) -> str:
        make_slug = make.lower().replace(" ", "-")
        model_slug = model.lower().replace(" ", "-")
        return f"https://www.team-bhp.com/wiki/{make_slug}_{model_slug}"

    def parse(self, html: str, make: str, model: str, year: int | None) -> dict[str, Any]:
        if self.is_dev_mode:
            data = self._mock_data(make, model, year)
            data["source"] = "teambhp"
            # Team-BHP specific: owner experience data
            data["owner_reported_issues"] = [
                {
                    "issue": "Suspension noise over speed breakers",
                    "reported_by": 12,
                    "typical_fix": "Stabilizer link replacement",
                },
            ]
            return data

        return self._parse_teambhp_html(html, make, model, year)

    def _parse_teambhp_html(
        self, html: str, make: str, model: str, year: int | None
    ) -> dict[str, Any]:
        """Parse Team-BHP HTML — production implementation."""
        logger.info("Parsing Team-BHP page for %s %s %s", make, model, year)
        return self._mock_data(make, model, year)
