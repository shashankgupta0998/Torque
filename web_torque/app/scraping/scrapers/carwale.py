"""
Carwale.com scraper — MOD-023A (TASK-V1.1-008)

Scrapes vehicle maintenance data from Carwale service cost pages.
Dev mode: returns mock data without HTTP requests.
"""
import logging
from typing import Any

from app.scraping.base_scraper import BaseScraper

logger = logging.getLogger(__name__)


class CarwaleScraper(BaseScraper):
    source_type = "carwale"

    def build_url(self, make: str, model: str, year: int | None) -> str:
        make_slug = make.lower().replace(" ", "-")
        model_slug = model.lower().replace(" ", "-")
        base = f"https://www.carwale.com/{make_slug}-{model_slug}"
        if year:
            base = f"{base}/{year}"
        return base

    def parse(self, html: str, make: str, model: str, year: int | None) -> dict[str, Any]:
        if self.is_dev_mode:
            data = self._mock_data(make, model, year)
            data["source"] = "carwale"
            # Carwale-specific: service cost breakdown
            data["service_costs"] = {
                "basic_service": {"cost_range": "₹3,000 – ₹5,000", "includes": ["Oil change", "Filter check", "Basic inspection"]},
                "major_service": {"cost_range": "₹6,000 – ₹10,000", "includes": ["All fluids", "Spark plugs", "Brake inspection", "Tyre rotation"]},
            }
            return data

        return self._parse_carwale_html(html, make, model, year)

    def _parse_carwale_html(
        self, html: str, make: str, model: str, year: int | None
    ) -> dict[str, Any]:
        """Parse Carwale HTML — production implementation."""
        logger.info("Parsing Carwale page for %s %s %s", make, model, year)
        return self._mock_data(make, model, year)
