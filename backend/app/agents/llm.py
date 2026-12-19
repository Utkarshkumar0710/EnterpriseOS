"""Provider-independent LLM abstraction and deterministic offline MockLLMProvider."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.core.config import Settings, get_settings


class LLMConfigurationError(ValueError):
    """Raised when an unsupported or unconfigured LLM provider is requested."""


class LLMOutputValidationError(ValueError):
    """Raised when structured LLM output fails strict schema validation."""


class LLMMessage(BaseModel):
    """Typed chat message passed to an LLM provider."""

    model_config = ConfigDict(extra="forbid")

    role: Literal["system", "user", "assistant", "tool"]
    content: str = Field(min_length=1, max_length=32000)


class LLMToolDefinition(BaseModel):
    """Tool specification exposed to an LLM provider."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=128)
    description: str = Field(min_length=1, max_length=1000)
    parameters_schema: dict[str, Any] = Field(default_factory=dict)


class LLMToolCall(BaseModel):
    """Structured tool call emitted by an LLM provider."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=128)
    arguments: dict[str, Any] = Field(default_factory=dict)


class LLMUsage(BaseModel):
    """Token accounting metadata for an LLM generation call."""

    model_config = ConfigDict(extra="forbid")

    prompt_tokens: int = Field(ge=0)
    completion_tokens: int = Field(ge=0)
    total_tokens: int = Field(ge=0)


class LLMResponse(BaseModel):
    """Validated response returned by an LLMProvider."""

    model_config = ConfigDict(extra="forbid")

    content: str
    tool_calls: list[LLMToolCall] = Field(default_factory=list)
    model: str
    provider: str
    usage: LLMUsage
    is_mock: bool = True


class LLMProvider(Protocol):
    """Provider-independent async LLM interface."""

    async def generate(
        self,
        *,
        messages: Sequence[LLMMessage],
        tools: Sequence[LLMToolDefinition] | None = None,
        temperature: float = 0.0,
    ) -> LLMResponse:
        """Generate a response and optional structured tool calls."""
        ...


def parse_structured_output[TModel: BaseModel](
    raw_json: str, schema: type[TModel]
) -> TModel:
    """Strictly validate JSON text from an LLM against a Pydantic model."""
    try:
        return schema.model_validate_json(raw_json)
    except ValidationError as exc:
        raise LLMOutputValidationError(
            f"Structured LLM output failed validation for {schema.__name__}."
        ) from exc


class MockLLMProvider:
    """Deterministic offline mock LLM provider for local development and testing.

    This provider makes zero network calls and produces repeatable rule-based
    responses and tool calls; it is not a semantic reasoning engine.
    """

    def __init__(self, *, model: str = "mock-enterprise-v1") -> None:
        self._model = model

    @property
    def provider_name(self) -> str:
        """Return provider identifier."""
        return "mock"

    @property
    def model_name(self) -> str:
        """Return configured mock model identifier."""
        return self._model

    async def generate(
        self,
        *,
        messages: Sequence[LLMMessage],
        tools: Sequence[LLMToolDefinition] | None = None,
        temperature: float = 0.0,
    ) -> LLMResponse:
        """Return deterministic content and optional tool calls with zero network calls."""
        del temperature  # Deterministic regardless of requested sampling temperature.
        if not messages:
            raise ValueError("messages must contain at least one message.")

        user_messages = [m.content.strip() for m in messages if m.role == "user"]
        last_user = user_messages[-1] if user_messages else messages[-1].content.strip()
        lowered = last_user.lower()
        available_tools = {tool.name for tool in (tools or ())}

        tool_calls: list[LLMToolCall] = []
        if available_tools:
            if "tickets.create" in available_tools and any(
                kw in lowered
                for kw in ("create ticket", "open ticket", "submit ticket", "file ticket")
            ):
                tool_calls.append(
                    LLMToolCall(
                        name="tickets.create",
                        arguments={
                            "title": (
                                last_user[:120]
                                if len(last_user) >= 5
                                else "IT Support Request"
                            ),
                            "description": (
                                last_user
                                if len(last_user) >= 10
                                else f"Support request: {last_user}"
                            ),
                            "category": "other",
                            "priority": "medium",
                        },
                    )
                )
            elif "tickets.list_own" in available_tools and any(
                kw in lowered for kw in ("list ticket", "my ticket", "show ticket", "check ticket")
            ):
                tool_calls.append(
                    LLMToolCall(
                        name="tickets.list_own",
                        arguments={"limit": 20, "offset": 0},
                    )
                )
            elif "access.list_resources" in available_tools and any(
                kw in lowered
                for kw in ("list resource", "available access", "what access", "catalog")
            ):
                tool_calls.append(
                    LLMToolCall(
                        name="access.list_resources",
                        arguments={},
                    )
                )
            elif "access.create_request" in available_tools and any(
                kw in lowered for kw in ("request access", "need access", "vpn", "github")
            ):
                resource_id = (
                    "github_enterprise"
                    if "github" in lowered
                    else "vpn_corporate"
                )
                access_level = "read"
                tool_calls.append(
                    LLMToolCall(
                        name="access.create_request",
                        arguments={
                            "resource_id": resource_id,
                            "requested_access_level": access_level,
                            "justification": (
                                last_user
                                if len(last_user) >= 10
                                else f"Access requested: {last_user}"
                            ),
                        },
                    )
                )
            elif "knowledge.query" in available_tools:
                tool_calls.append(
                    LLMToolCall(
                        name="knowledge.query",
                        arguments={"query": last_user[:1000], "top_k": 5},
                    )
                )

        if tool_calls:
            content = (
                f"[mock:{self._model}] Selected tool '{tool_calls[0].name}' "
                "for deterministic execution."
            )
        else:
            content = f"[mock:{self._model}] Deterministic offline response for: {last_user[:200]}"

        prompt_tokens = sum(max(1, len(m.content) // 4) for m in messages)
        completion_tokens = max(1, len(content) // 4)
        return LLMResponse(
            content=content,
            tool_calls=tool_calls,
            model=self._model,
            provider="mock",
            usage=LLMUsage(
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                total_tokens=prompt_tokens + completion_tokens,
            ),
            is_mock=True,
        )


def get_llm_provider(settings: Settings | None = None) -> LLMProvider:
    """Construct the configured LLMProvider, failing explicitly for unsupported providers."""
    cfg = settings or get_settings()
    provider = cfg.llm_provider.strip().lower()
    if provider == "mock":
        return MockLLMProvider(model=cfg.llm_model)
    raise LLMConfigurationError(
        f"LLM provider '{cfg.llm_provider}' is not supported or configured in this environment."
    )
