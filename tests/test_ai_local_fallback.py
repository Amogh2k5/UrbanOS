"""Local Ollama fallback for when OpenRouter gives no answer."""
from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from backend.app.ai.service import UrbanOSAIService


def service(monkeypatch, model="local-model"):
    monkeypatch.setenv("URBANOS_OLLAMA_MODEL", model)
    svc = UrbanOSAIService(api_key="test-key", provider="openrouter")
    svc._generate_remote = AsyncMock(return_value=None)
    svc._chat_tools_remote = AsyncMock(return_value=None)
    svc._local_chat_spy = AsyncMock(return_value={"content": "local answer"})
    return svc


@pytest.mark.asyncio
async def test_local_model_answers_when_openrouter_does_not(monkeypatch):
    svc = service(monkeypatch)
    svc._local_chat = svc._local_chat_spy
    assert await svc._generate("question") == "local answer"
    assert await svc.chat_tools([], []) == {"content": "local answer"}


@pytest.mark.asyncio
async def test_openrouter_answer_is_preferred(monkeypatch):
    svc = service(monkeypatch)
    svc._local_chat = svc._local_chat_spy
    svc._generate_remote = AsyncMock(return_value="remote answer")
    assert await svc._generate("question") == "remote answer"
    svc._local_chat_spy.assert_not_awaited()


@pytest.mark.asyncio
async def test_off_without_a_configured_model(monkeypatch):
    svc = service(monkeypatch, model="")
    assert await svc._generate("question") is None
