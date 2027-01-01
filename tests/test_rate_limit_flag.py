"""Tests for the --rate CLI flag and sliding-window LLM API rate limiter."""

from __future__ import annotations

import asyncio
import os
import sys
import time

import pytest

from strix.core import hooks
from strix.interface.cli_args import parse_arguments


@pytest.fixture(autouse=True)
def _clean_rate_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("STRIX_RATE_LIMIT_RPM", raising=False)
    hooks._LLM_CALL_TIMESTAMPS.clear()


def test_rate_flag_omitted_leaves_unlimited(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "argv", ["strix", "-t", "https://example.com"])
    args = parse_arguments()
    assert args.rate_limit_rpm is None
    assert "STRIX_RATE_LIMIT_RPM" not in os.environ
    assert hooks._configured_llm_rate_limit_rpm() is None


def test_rate_flag_sets_env_var(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "argv", ["strix", "-t", "https://example.com", "--rate", "30"])
    args = parse_arguments()
    assert args.rate_limit_rpm == 30
    assert os.environ["STRIX_RATE_LIMIT_RPM"] == "30"
    assert hooks._configured_llm_rate_limit_rpm() == 30


def test_rate_flag_rejects_non_positive(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "argv", ["strix", "-t", "https://example.com", "--rate", "0"])
    with pytest.raises(SystemExit):
        parse_arguments()


@pytest.mark.asyncio
async def test_wait_for_llm_rate_limit_sleeps_when_window_full(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("STRIX_RATE_LIMIT_RPM", "2")
    sleeps: list[float] = []
    now = 100.0

    def _fake_monotonic() -> float:
        return now

    async def _fake_sleep(seconds: float) -> None:
        nonlocal now
        sleeps.append(seconds)
        now += seconds

    monkeypatch.setattr(time, "monotonic", _fake_monotonic)
    monkeypatch.setattr(asyncio, "sleep", _fake_sleep)

    await hooks._wait_for_llm_rate_limit()
    await hooks._wait_for_llm_rate_limit()
    assert sleeps == []

    # 3rd LLM call within the same minute waits ~60s for the oldest slot to expire
    await hooks._wait_for_llm_rate_limit()
    assert len(sleeps) == 1
    assert sleeps[0] == pytest.approx(60.0)
