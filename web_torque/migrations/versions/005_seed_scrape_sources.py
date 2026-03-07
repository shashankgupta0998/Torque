"""
005 — Seed scrape_sources with URLs for top 20 Indian vehicles (TASK-V1.1-006)

Seeds scrape_sources with representative URLs for all 4 source types
(manufacturer, carwale, zigwheels, teambhp) for the top 20 Indian vehicles.

Years: 2019–2024 for each model where applicable.
This seed is idempotent — re-running will not create duplicate rows
because we check for existing data first.

Revision ID: 005
"""

from alembic import op
import sqlalchemy as sa


revision = "005"
down_revision = "004"
branch_labels = None
depends_on = None


# ── Top 20 Indian vehicles + URL templates per source ────────────────

VEHICLES = [
    ("Honda", "City"),
    ("Maruti", "Swift"),
    ("Hyundai", "Creta"),
    ("Tata", "Nexon"),
    ("Kia", "Seltos"),
    ("Maruti", "Baleno"),
    ("Hyundai", "i20"),
    ("Toyota", "Fortuner"),
    ("Mahindra", "XUV700"),
    ("Tata", "Tiago"),
    ("Maruti", "Ertiga"),
    ("Honda", "Amaze"),
    ("Hyundai", "Venue"),
    ("Tata", "Punch"),
    ("Maruti", "Brezza"),
    ("Renault", "Kwid"),
    ("Volkswagen", "Taigun"),
    ("Skoda", "Slavia"),
    ("MG", "Hector"),
    ("Mahindra", "Scorpio-N"),
]

YEARS = list(range(2019, 2025))  # 2019–2024

# URL patterns per source type — {make_lower}, {model_lower}, {year} placeholders
URL_TEMPLATES = {
    "manufacturer": "https://www.{make_domain}.co.in/cars/{model_lower}",
    "carwale": "https://www.carwale.com/{make_lower}-{model_lower}",
    "zigwheels": "https://www.zigwheels.com/newcars/{make_lower}/{model_lower}",
    "teambhp": "https://www.team-bhp.com/wiki/{make_lower}_{model_lower}",
}

# Manufacturer domain mapping
MAKE_DOMAINS = {
    "Honda": "hondacarindia",
    "Maruti": "marutisuzuki",
    "Hyundai": "hyundai",
    "Tata": "tatamotors",
    "Kia": "kia",
    "Toyota": "toyotabharat",
    "Mahindra": "mahindra",
    "Renault": "renaultindia",
    "Volkswagen": "volkswagen",
    "Skoda": "skoda-auto",
    "MG": "mgmotor",
}


def _build_url(source_type: str, make: str, model: str) -> str:
    """Build a scraping URL from template."""
    make_lower = make.lower().replace(" ", "-")
    model_lower = model.lower().replace(" ", "-")
    make_domain = MAKE_DOMAINS.get(make, make_lower)

    template = URL_TEMPLATES[source_type]
    return template.format(
        make_lower=make_lower,
        model_lower=model_lower,
        make_domain=make_domain,
    )


def upgrade() -> None:
    # Check if data already exists (idempotent)
    connection = op.get_bind()
    result = connection.execute(
        sa.text("SELECT COUNT(*) FROM scrape_sources")
    )
    if result.scalar() > 0:
        return  # Already seeded

    rows = []
    for make, model in VEHICLES:
        for year in YEARS:
            for source_type in URL_TEMPLATES:
                url = _build_url(source_type, make, model)
                # Append year to URL for year-specific pages
                if source_type in ("carwale", "zigwheels"):
                    url = f"{url}/{year}"
                rows.append(
                    {
                        "make": make,
                        "model": model,
                        "year": year,
                        "source_type": source_type,
                        "url": url,
                    }
                )

    if rows:
        connection.execute(
            sa.text(
                "INSERT INTO scrape_sources (make, model, year, source_type, url) "
                "VALUES (:make, :model, :year, :source_type, :url)"
            ),
            rows,
        )


def downgrade() -> None:
    op.execute(sa.text("DELETE FROM scrape_sources"))
