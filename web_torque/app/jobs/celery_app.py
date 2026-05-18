"""
Celery application — shared instance for all background jobs.

Run worker:   celery -A app.jobs.celery_app worker --loglevel=info
Run beat:     celery -A app.jobs.celery_app beat --loglevel=info

Full beat schedule configured in MOD-018.
"""

from __future__ import annotations

from celery import Celery
from celery.schedules import crontab

from app.config import settings

celery_app = Celery(
    "torqe",
    broker=settings.REDIS_URL,
    backend=settings.REDIS_URL,
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
)

# Auto-discover tasks in app.jobs.* modules
celery_app.autodiscover_tasks(["app.jobs"])

# ── Celery Beat schedule (SPECS §9, MOD-018) ────────────────────────
celery_app.conf.beat_schedule = {
    # ── Booking lifecycle ────────────────────────────────────────
    "expire-pending-bookings": {
        "task": "app.jobs.booking_jobs.expire_pending_bookings",
        "schedule": crontab(minute="*/15"),
    },
    "expire-updated-quotes": {
        "task": "app.jobs.booking_jobs.expire_updated_quotes",
        "schedule": crontab(minute="*/15"),
    },
    "expire-quote-requests": {
        "task": "app.jobs.booking_jobs.expire_quote_requests",
        "schedule": crontab(minute="*/30"),
    },
    # ── Invoicing ────────────────────────────────────────────────
    "generate-monthly-invoices": {
        "task": "app.jobs.invoice_jobs.generate_monthly_invoices",
        "schedule": crontab(minute=31, hour=18, day_of_month=1),  # 00:01 IST
    },
    "auto-suspend-providers": {
        "task": "app.jobs.invoice_jobs.auto_suspend_providers",
        "schedule": crontab(minute=30, hour=2),  # 08:00 IST
    },
    # ── Ranking ──────────────────────────────────────────────────
    "recalculate-ranking-scores": {
        "task": "app.jobs.ranking_jobs.recalculate_ranking_scores",
        "schedule": crontab(minute=30, hour=21),  # 03:00 IST
    },
    "reset-cancellation-strikes": {
        "task": "app.jobs.ranking_jobs.reset_cancellation_strikes",
        "schedule": crontab(minute=31, hour=18),  # 00:01 IST
    },
    # ── Driver reminders ────────────────────────────────────────
    "pickup-reminder-driver": {
        "task": "app.jobs.booking_jobs.pickup_reminder_driver",
        "schedule": crontab(minute="*/5"),
    },
    # ── Reconciliation ───────────────────────────────────────────
    "reconciliation-check": {
        "task": "app.jobs.payment_jobs.reconciliation_check",
        "schedule": crontab(minute=30, hour=20),  # 02:00 IST
    },
    # ── RAG / AI Search (MOD-022) ──────────────────────────────
    "index-reviews-for-rag": {
        "task": "app.jobs.rag_jobs.index_reviews_for_rag",
        "schedule": crontab(minute=30, hour=20),  # 02:00 IST (nightly)
    },
    # ── Scraping Pipeline (MOD-023A) ─────────────────────────
    "scrape-vehicle-documents": {
        "task": "app.jobs.scrape_jobs.scrape_vehicle_documents",
        "schedule": crontab(minute=30, hour=18, day_of_week=0),  # Monday 00:00 IST (Sunday 18:30 UTC)
    },
    # ── Proactive Maintenance Companion (MOD-026) ────────────
    "precompute-maintenance-insights": {
        "task": "app.jobs.maintenance_jobs.precompute_maintenance_insights",
        "schedule": crontab(minute=30, hour=22),  # 04:00 IST (daily)
    },
    "email-maintenance-summaries": {
        "task": "app.jobs.maintenance_jobs.email_maintenance_summaries",
        "schedule": crontab(minute=0, hour=3, day_of_week=1),  # Mon 08:30 IST
    },
    # ── Buddy Check-in Agent (MOD-028) ───────────────────────
    "run-monthly-buddy-checkins": {
        "task": "app.jobs.buddy_jobs.run_monthly_buddy_checkins",
        "schedule": crontab(minute=0, hour=4, day_of_month=1),  # 1st, 09:30 IST
    },
}
