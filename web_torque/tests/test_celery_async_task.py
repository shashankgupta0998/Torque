"""Tests for the celery_async_task seam (architecture refactor — Candidate 1)."""
import pytest

from app.jobs.celery_app import celery_async_task


def test_async_task_runs_the_coroutine_and_returns_its_value():
    @celery_async_task(name="test.celery_async.double", retry=False)
    async def double(x):
        return x * 2

    assert double.apply(args=(21,)).get() == 42


def test_async_task_forwards_keyword_arguments():
    @celery_async_task(name="test.celery_async.join", retry=False)
    async def join(a, b="!"):
        return f"{a}{b}"

    assert join.apply(args=("hi",), kwargs={"b": "?"}).get() == "hi?"


def test_async_task_without_retry_propagates_the_exception():
    @celery_async_task(name="test.celery_async.boom", retry=False)
    async def boom():
        raise ValueError("kaboom")

    with pytest.raises(ValueError, match="kaboom"):
        boom.apply().get()
