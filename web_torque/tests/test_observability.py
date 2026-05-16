"""Tests for Sentry observability initialization."""
import sentry_sdk

from app.core.observability import init_sentry

_FAKE_DSN = "https://examplePublicKey@o0.ingest.sentry.io/0"


def test_init_sentry_is_noop_without_dsn(monkeypatch):
    calls = []
    monkeypatch.setattr(sentry_sdk, "init", lambda **kw: calls.append(kw))
    init_sentry(dsn="")
    assert calls == []


def test_init_sentry_initializes_with_dsn(monkeypatch):
    calls = []
    monkeypatch.setattr(sentry_sdk, "init", lambda **kw: calls.append(kw))
    init_sentry(dsn=_FAKE_DSN)
    assert len(calls) == 1
    assert calls[0]["dsn"] == _FAKE_DSN
    assert calls[0]["send_default_pii"] is False
