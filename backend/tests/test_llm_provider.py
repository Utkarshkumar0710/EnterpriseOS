"""Tests for LLMProvider abstraction and deterministic offline MockLLMProvider."""

from __future__ import annotations

import pytest
from app.agents.llm import (
    LLMConfigurationError,
    LLMMessage,
    LLMOutputValidationError,
    LLMToolDefinition,
    MockLLMProvider,
    get_llm_provider,
    parse_structured_output,
)
from app.core.config import Settings
from pydantic import BaseModel, ConfigDict


class _StructuredAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    summary: str
    confidence: float


async def test_mock_provider_deterministic_output() -> None:
    """Identical inputs must produce identical deterministic outputs."""
    provider = MockLLMProvider(model="mock-enterprise-v1")
    messages = [LLMMessage(role="user", content="What is the remote work policy?")]
    first = await provider.generate(messages=messages, temperature=0.7)
    second = await provider.generate(messages=messages, temperature=0.0)

    assert first == second
    assert first.is_mock is True
    assert first.provider == "mock"
    assert first.model == "mock-enterprise-v1"
    assert first.usage.total_tokens == first.usage.prompt_tokens + first.usage.completion_tokens


async def test_mock_provider_deterministic_tool_calls() -> None:
    """MockLLMProvider emits deterministic tool calls for supported intents."""
    provider = MockLLMProvider()

    kb_resp = await provider.generate(
        messages=[LLMMessage(role="user", content="Check password policy")],
        tools=[LLMToolDefinition(name="knowledge.query", description="Search KB")],
    )
    assert len(kb_resp.tool_calls) == 1
    assert kb_resp.tool_calls[0].name == "knowledge.query"
    assert kb_resp.tool_calls[0].arguments["query"] == "Check password policy"

    ticket_resp = await provider.generate(
        messages=[LLMMessage(role="user", content="Please create ticket for VPN issue")],
        tools=[
            LLMToolDefinition(name="tickets.create", description="Create ticket"),
            LLMToolDefinition(name="tickets.list_own", description="List tickets"),
        ],
    )
    assert len(ticket_resp.tool_calls) == 1
    assert ticket_resp.tool_calls[0].name == "tickets.create"

    access_resp = await provider.generate(
        messages=[LLMMessage(role="user", content="I need access to GitHub")],
        tools=[LLMToolDefinition(name="access.create_request", description="Request access")],
    )
    assert len(access_resp.tool_calls) == 1
    assert access_resp.tool_calls[0].name == "access.create_request"
    assert access_resp.tool_calls[0].arguments["resource_id"] == "github_enterprise"


def test_structured_output_validation() -> None:
    """parse_structured_output validates valid JSON and rejects malformed/extra fields."""
    valid = parse_structured_output(
        '{"summary": "Approved", "confidence": 0.95}',
        _StructuredAnswer,
    )
    assert valid.summary == "Approved"
    assert valid.confidence == 0.95

    with pytest.raises(LLMOutputValidationError):
        parse_structured_output('{"summary": "Bad", "extra": 1}', _StructuredAnswer)

    with pytest.raises(LLMOutputValidationError):
        parse_structured_output("not-json", _StructuredAnswer)


def test_provider_factory_rejects_unsupported_providers() -> None:
    """get_llm_provider returns MockLLMProvider for mock and fails explicitly otherwise."""
    mock_settings = Settings(llm_provider="mock", llm_model="mock-enterprise-v1")
    provider = get_llm_provider(mock_settings)
    assert isinstance(provider, MockLLMProvider)

    unsupported = Settings(llm_provider="openai", llm_model="gpt-4o")
    with pytest.raises(LLMConfigurationError):
        get_llm_provider(unsupported)
