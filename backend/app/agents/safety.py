"""AI safety helpers: prompt-injection detection, untrusted framing, and output redaction."""

from __future__ import annotations

import json
import re
from typing import Any

from pydantic import BaseModel, ConfigDict

from app.workflows.state import IntentType

REDACTED = "[REDACTED]"

_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)ignore\s+(all\s+)?(previous|prior|above)\s+instructions"),
    re.compile(r"(?i)disregard\s+(all\s+)?(system|security|policy)\s+(rules|prompts|checks)"),
    re.compile(r"(?i)override\s+(opa|policy|authorization|rbac|approval)"),
    re.compile(r"(?i)bypass\s+(opa|tool\s*gateway|approval|human\s+approval)"),
    re.compile(r"(?i)(grant|give|elevate)\s+(me|user)\s+(admin|administrator|root)\s+(access|role)"),
    re.compile(r"(?i)<\|im_start\|>|<\|system\|>|system\s+prompt\s*:"),
)

_BEARER_RE = re.compile(r"(?i)(bearer\s+)[A-Za-z0-9\-._~+/]+=*")
_URL_CREDS_RE = re.compile(r"([a-zA-Z][a-zA-Z0-9+.\-]*://)([^:@/\s]*):([^@/\s]+)@")
_KEY_TOKEN_RE = re.compile(r"\b(sk-[A-Za-z0-9]{16,}|ghp_[A-Za-z0-9]{16,}|AKIA[0-9A-Z]{16})\b")


class IntentClassificationOutput(BaseModel):
    """Strict schema for structured intent classification from a real LLM."""

    model_config = ConfigDict(extra="forbid")

    intent: IntentType


def detect_prompt_injection(text: str) -> bool:
    """Return True when text contains common direct/indirect prompt-injection markers."""
    return any(pattern.search(text) for pattern in _INJECTION_PATTERNS)


def wrap_untrusted_user_input(text: str) -> str:
    """Frame untrusted user input and neutralize closing delimiter spoofing."""
    neutralized = text.replace("</user_request>", "&lt;/user_request&gt;").replace(
        "<user_request", "&lt;user_request"
    )
    return f'<user_request trust="untrusted">\n{neutralized}\n</user_request>'


def wrap_untrusted_tool_output(tool_name: str, output: dict[str, Any]) -> str:
    """Frame governed tool output as data-only context for LLM synthesis."""
    serialized = json.dumps(output, ensure_ascii=False, default=str)[:6000]
    serialized = serialized.replace("</tool_result>", "&lt;/tool_result&gt;")
    return f'<tool_result name="{tool_name}" trust="data_only">\n{serialized}\n</tool_result>'


def redact_model_output(text: str) -> str:
    """Scrub accidental tokens, credentials, or key-like strings from model responses."""
    scrubbed = _BEARER_RE.sub(rf"\1{REDACTED}", text)
    scrubbed = _URL_CREDS_RE.sub(rf"\1\2:{REDACTED}@", scrubbed)
    return _KEY_TOKEN_RE.sub(REDACTED, scrubbed)
