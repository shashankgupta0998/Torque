"""
MOD-023A — Individual vehicle document scrapers.

Each scraper extends BaseScraper and implements:
  - parse(html, make, model, year) → dict
  - build_url(make, model, year) → str
"""
