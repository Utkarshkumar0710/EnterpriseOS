"""Provider-independent LLM abstraction and deterministic offline MockLLMProvider."""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import AsyncIterator, Sequence
from typing import Any, Literal, Protocol

import httpx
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


def extract_json_object(raw_text: str) -> str:
    """Extract a JSON object from plain or markdown-fenced model output."""
    stripped = raw_text.strip()
    fence_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", stripped, flags=re.DOTALL)
    if fence_match:
        return fence_match.group(1).strip()
    start = stripped.find("{")
    end = stripped.rfind("}")
    if start != -1 and end > start:
        return stripped[start : end + 1]
    return stripped


def parse_structured_output[TModel: BaseModel](
    raw_json: str, schema: type[TModel]
) -> TModel:
    """Strictly validate JSON text from an LLM against a Pydantic model."""
    try:
        return schema.model_validate_json(extract_json_object(raw_json))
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


class OllamaProvider:
    """Local Ollama HTTP inference provider implementing LLMProvider (is_mock=False)."""

    def __init__(
        self,
        *,
        base_url: str = "http://127.0.0.1:11434",
        model: str = "llama3.2",
        timeout_seconds: float = 30.0,
        max_retries: int = 2,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        cleaned_url = base_url.strip().rstrip("/")
        if not (cleaned_url.startswith("http://") or cleaned_url.startswith("https://")):
            raise LLMConfigurationError("ollama_base_url must use http:// or https://.")
        if not model.strip():
            raise LLMConfigurationError("Ollama model name must not be blank.")
        self._base_url = cleaned_url
        self._model = model.strip()
        self._timeout_seconds = timeout_seconds
        self._max_retries = max(0, max_retries)
        self._transport = transport

    @property
    def provider_name(self) -> str:
        """Return provider identifier."""
        return "ollama"

    @property
    def model_name(self) -> str:
        """Return configured Ollama model name."""
        return self._model

    @property
    def is_mock(self) -> bool:
        """Return False because OllamaProvider performs real local inference."""
        return False

    def _build_client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=self._base_url,
            timeout=httpx.Timeout(self._timeout_seconds),
            transport=self._transport,
        )

    @staticmethod
    def _format_tools(tools: Sequence[LLMToolDefinition] | None) -> list[dict[str, Any]]:
        if not tools:
            return []
        return [
            {
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description,
                    "parameters": tool.parameters_schema,
                },
            }
            for tool in tools
        ]

    @staticmethod
    def _parse_tool_calls(raw_calls: Any) -> list[LLMToolCall]:
        if raw_calls is None:
            return []
        if not isinstance(raw_calls, list):
            raise LLMOutputValidationError("Ollama tool_calls payload must be a list.")

        parsed: list[LLMToolCall] = []
        for item in raw_calls:
            if not isinstance(item, dict):
                raise LLMOutputValidationError("Each Ollama tool call must be an object.")
            fn = item.get("function")
            if not isinstance(fn, dict):
                raise LLMOutputValidationError("Ollama tool call missing 'function' object.")
            name = fn.get("name")
            raw_args = fn.get("arguments", {})
            if isinstance(raw_args, str):
                try:
                    raw_args = json.loads(raw_args) if raw_args.strip() else {}
                except json.JSONDecodeError as exc:
                    raise LLMOutputValidationError(
                        "Ollama tool call arguments string is not valid JSON."
                    ) from exc
            if not isinstance(raw_args, dict):
                raise LLMOutputValidationError("Ollama tool call arguments must be an object.")
            try:
                parsed.append(LLMToolCall(name=str(name or ""), arguments=raw_args))
            except ValidationError as exc:
                raise LLMOutputValidationError("Invalid Ollama tool call schema.") from exc
        return parsed

    async def health_check(self) -> bool:
        """Check whether the Ollama server is reachable."""
        try:
            async with self._build_client() as client:
                resp = await client.get("/api/tags")
            return resp.status_code == 200
        except (httpx.HTTPError, OSError):
            return False

    async def generate(
        self,
        *,
        messages: Sequence[LLMMessage],
        tools: Sequence[LLMToolDefinition] | None = None,
        temperature: float = 0.0,
    ) -> LLMResponse:
        """Invoke Ollama /api/chat with bounded retries and strict response validation."""
        if not messages:
            raise ValueError("messages must contain at least one message.")

        payload: dict[str, Any] = {
            "model": self._model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "stream": False,
            "options": {"temperature": temperature},
        }
        formatted_tools = self._format_tools(tools)
        if formatted_tools:
            payload["tools"] = formatted_tools

        last_exc: Exception | None = None
        for attempt in range(self._max_retries + 1):
            try:
                async with self._build_client() as client:
                    resp = await client.post("/api/chat", json=payload)
                if resp.status_code >= 500:
                    raise RuntimeError(f"Ollama server error: HTTP {resp.status_code}")
                if resp.status_code >= 400:
                    raise LLMConfigurationError(
                        f"Ollama rejected request with HTTP {resp.status_code}."
                    )
                data = resp.json()
                if not isinstance(data, dict):
                    raise LLMOutputValidationError("Ollama response payload must be a JSON object.")
                msg = data.get("message")
                if not isinstance(msg, dict):
                    raise LLMOutputValidationError("Ollama response missing 'message' object.")
                content = str(msg.get("content") or "")
                tool_calls = self._parse_tool_calls(msg.get("tool_calls"))
                prompt_tokens = max(0, int(data.get("prompt_eval_count") or 0))
                completion_tokens = max(0, int(data.get("eval_count") or 0))
                return LLMResponse(
                    content=content,
                    tool_calls=tool_calls,
                    model=str(data.get("model") or self._model),
                    provider="ollama",
                    usage=LLMUsage(
                        prompt_tokens=prompt_tokens,
                        completion_tokens=completion_tokens,
                        total_tokens=prompt_tokens + completion_tokens,
                    ),
                    is_mock=False,
                )
            except httpx.TimeoutException as exc:
                last_exc = exc
                if attempt < self._max_retries:
                    await asyncio.sleep(0.1 * (attempt + 1))
                    continue
                raise TimeoutError("Ollama inference request timed out.") from exc
            except (httpx.ConnectError, httpx.NetworkError, RuntimeError) as exc:
                last_exc = exc
                if attempt < self._max_retries:
                    await asyncio.sleep(0.1 * (attempt + 1))
                    continue
                raise RuntimeError("Ollama server connection failed.") from exc
            except json.JSONDecodeError as exc:
                raise LLMOutputValidationError("Ollama returned invalid JSON.") from exc

        raise RuntimeError("Ollama inference failed.") from last_exc

    async def stream(
        self,
        *,
        messages: Sequence[LLMMessage],
        temperature: float = 0.0,
    ) -> AsyncIterator[str]:
        """Stream assistant text chunks from Ollama /api/chat (stream=True)."""
        if not messages:
            raise ValueError("messages must contain at least one message.")
        payload: dict[str, Any] = {
            "model": self._model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "stream": True,
            "options": {"temperature": temperature},
        }
        async with self._build_client() as client, client.stream(
            "POST", "/api/chat", json=payload
        ) as resp:
            if resp.status_code >= 400:
                raise RuntimeError(f"Ollama streaming failed with HTTP {resp.status_code}.")
            async for line in resp.aiter_lines():
                if not line.strip():
                    continue
                try:
                    chunk = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise LLMOutputValidationError("Malformed Ollama stream chunk.") from exc
                msg = chunk.get("message")
                if isinstance(msg, dict) and msg.get("content"):
                    yield str(msg["content"])
                if chunk.get("done") is True:
                    break


def get_llm_provider(settings: Settings | None = None) -> LLMProvider:
    """Construct the configured LLMProvider, failing explicitly for unsupported providers."""
    cfg = settings or get_settings()
    provider = cfg.llm_provider.strip().lower()
    if provider == "mock":
        return MockLLMProvider(model=cfg.llm_model)
    if provider == "ollama":
        return OllamaProvider(
            base_url=cfg.ollama_base_url,
            model=cfg.llm_model,
            timeout_seconds=cfg.llm_timeout_seconds,
            max_retries=cfg.llm_max_retries,
        )
    raise LLMConfigurationError(
        f"LLM provider '{cfg.llm_provider}' is not supported or configured in this environment."
    )
