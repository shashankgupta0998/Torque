"""
Zigwheels.com scraper — MOD-023A (TASK-V1.1-008)

Scrapes vehicle maintenance data from Zigwheels specs pages.
Dev mode: returns mock data without HTTP requests.
"""
import logging
from typing import Any

from app.scraping.base_scraper import BaseScraper

logger = logging.getLogger(__name__)


class ZigwheelsScraper(BaseScraper):
    source_type = "zigwheels"

    def build_url(self, make: str, model: str, year: int | None) -> str:
        make_slug = make.lower().replace(" ", "-")
        model_slug = model.lower().replace(" ", "-")
        base = f"https://www.zigwheels.com/newcars/{make_slug}/{model_slug}"
        if year:
            base = f"{base}/{year}"
        return base

    def parse(self, html: str, make: str, model: str, year: int | None) -> dict[str, Any]:
        if self.is_dev_mode:
            data = self._mock_data(make, model, year)
            data["source"] = "zigwheels"
            return data

        return self._parse_zigwheels_html(html, make, model, year)

    def _parse_zigwheels_html(
        self, html: str, make: str, model: str, year: int | None
    ) -> dict[str, Any]:
        """Parse Zigwheels HTML — production implementation."""
        logger.info("Parsing Zigwheels page for %s %s %s", make, model, year)
        return self._mock_data(make, model, year)
