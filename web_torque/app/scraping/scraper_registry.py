"""
Scraper registry — MOD-023A (TASK-V1.1-007)

Maps source_type strings to scraper classes.
Used by the scraping job to look up the right scraper for each source.
"""
from app.scraping.base_scraper import BaseScraper
from app.scraping.scrapers.manufacturer import ManufacturerScraper
from app.scraping.scrapers.carwale import CarwaleScraper
from app.scraping.scrapers.zigwheels import ZigwheelsScraper
from app.scraping.scrapers.teambhp import TeamBHPScraper


_REGISTRY: dict[str, type[BaseScraper]] = {
    "manufacturer": ManufacturerScraper,
    "carwale": CarwaleScraper,
    "zigwheels": ZigwheelsScraper,
    "teambhp": TeamBHPScraper,
}


def get_scraper(source_type: str) -> BaseScraper:
    """
    Get an instantiated scraper by source type.

    Raises KeyError if source_type is not registered.
    """
    cls = _REGISTRY.get(source_type)
    if cls is None:
        raise KeyError(f"Unknown scraper source_type: {source_type}")
    return cls()


def all_source_types() -> list[str]:
    """Return all registered source type keys."""
    return list(_REGISTRY.keys())
