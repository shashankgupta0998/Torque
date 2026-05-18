# Refactor: LLM-call seam

> Architecture audit, Candidate 2 — give "call the model, or degrade
> gracefully" a single home.

**Goal:** Replace the model-call boilerplate duplicated across seven modules
with one deep seam — `app/ai_platform/model_client.py`.

**Architecture:** Today every LLM-calling module re-implements the same three
parts: (a) `if not ANTHROPIC_API_KEY:` → fallback, (b) build
`anthropic.AsyncAnthropic(api_key=...)`, (c) `try` the call / `except` →
fallback. The "AI features never hard-fail" rule (ARCH-025, §17.10) is
load-bearing but scattered. The new module owns the client lifecycle and the
degradation contract:

- `complete(*, model, messages, max_tokens, system=None) -> str` — the raw
  call: cached client + `.content[0].text` extraction. Raises on error.
- `with_fallback(work, fallback, *, on_error=None) -> T` — runs the
  model-dependent operation, returning `fallback()` when no model is
  configured and `(on_error or fallback)()` when `work` raises.

Each call site keeps its own prompt-building, response parsing, and fallback
— it just stops re-implementing the wrapper.

---

## Task 1: The model_client seam

**Files:**
- Create: `app/ai_platform/model_client.py`
- Test: `tests/test_model_client.py`

## Task 2: Migrate the maintenance + buddy call sites

**Files:** `app/maintenance/insight_renderer.py`, `app/buddy/llm.py`

`_client_and_model()` in `buddy/llm.py` is deleted — the seam owns the client.

## Task 3: Migrate the agent call sites

**Files:** `app/agent/agent_service.py` (`_call_llm` — distinct no-key vs
error fallbacks, handled by `on_error`), `app/jobs/agent_jobs.py`
(`_get_summary` — its now-unused `api_key` parameter is dropped).

## Task 4: Migrate the RAG call sites

**Files:** `app/rag/intent_parser.py`, `app/rag/web_searcher.py`
(distinct error fallback), `app/rag/search_service.py`.

## Task 5: Verify

Run the full suite — all sites run with no API key in tests, so the suite
exercises every fallback path.
