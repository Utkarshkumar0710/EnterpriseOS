"""Typed LangGraph state schema and payload sanitization helpers."""

from __future__ import annotations

from typing import Any, Literal, TypedDict

from app.security.context import ActorContext

IntentType = Literal["knowledge", "it_support", "access_request", "clarify", "unknown"]
AgentType = Literal["knowledge_agent", "it_support_agent", "access_request_agent"]
WorkflowStatusType = Literal["pending", "running", "completed", "failed", "cancelled"]


class AssistantGraphState(TypedDict, total=False):
    """Typed, checkpoint-safe state for the EnterpriseOS multi-agent StateGraph.

    Never stores passwords, JWTs, refresh tokens, API keys, or session secrets.
    """

    conversation_id: str
    workflow_execution_id: str
    actor_snapshot: dict[str, Any]
    user_message: str
    conversation_history: list[dict[str, str]]
    detected_intent: IntentType
    selected_agent: AgentType | None
    pending_tool_calls: list[dict[str, Any]]
    tool_results: list[dict[str, Any]]
    final_answer: str | None
    citations: list[dict[str, Any]]
    execution_status: WorkflowStatusType
    step_count: int
    error_code: str | None
    error_message: str | None


def build_sanitized_actor_snapshot(actor: ActorContext) -> dict[str, Any]:
    """Build a non-authoritative, secret-free actor summary for graph observability."""
    return {
        "user_id": str(actor.user_id),
        "role_names": sorted(actor.role_names),
        "department_ids": sorted(str(d) for d in actor.department_ids),
        "is_service_account": actor.is_service_account,
        "must_change_password": actor.must_change_password,
    }


def compact_tool_output(tool_name: str, output: dict[str, Any]) -> dict[str, Any]:
    """Bound checkpoint payload size by keeping essential tool result fields only."""
    if tool_name == "knowledge.query":
        citations = [
            {
                "chunk_id": c.get("chunk_id"),
                "document_id": c.get("document_id"),
                "document_title": c.get("document_title"),
                "version": c.get("version"),
                "page_number": c.get("page_number"),
                "score": c.get("score"),
                "snippet": str(c.get("snippet", ""))[:300],
            }
            for c in output.get("citations", [])[:5]
            if isinstance(c, dict)
        ]
        return {
            "answer": str(output.get("answer", ""))[:2000],
            "citations": citations,
            "confidence": output.get("confidence", 0.0),
            "is_fallback": bool(output.get("is_fallback", False)),
        }
    if tool_name == "tickets.create":
        return {
            "id": output.get("id"),
            "ticket_number": output.get("ticket_number"),
            "title": str(output.get("title", ""))[:200],
            "status": output.get("status"),
            "priority": output.get("priority"),
            "category": output.get("category"),
        }
    if tool_name == "tickets.list_own":
        items = [
            {
                "id": t.get("id"),
                "ticket_number": t.get("ticket_number"),
                "title": str(t.get("title", ""))[:120],
                "status": t.get("status"),
                "priority": t.get("priority"),
            }
            for t in output.get("items", [])[:10]
            if isinstance(t, dict)
        ]
        return {"total": output.get("total", len(items)), "items": items}
    if tool_name == "tickets.get_own":
        return {
            "id": output.get("id"),
            "ticket_number": output.get("ticket_number"),
            "title": str(output.get("title", ""))[:200],
            "status": output.get("status"),
            "priority": output.get("priority"),
            "category": output.get("category"),
            "comment_count": len(output.get("comments", [])),
        }
    if tool_name == "access.list_resources":
        items = [
            {
                "resource_id": r.get("resource_id"),
                "name": r.get("name"),
                "allowed_access_levels": r.get("allowed_access_levels", []),
            }
            for r in output.get("items", [])[:20]
            if isinstance(r, dict)
        ]
        return {"total": output.get("total", len(items)), "items": items}
    if tool_name == "access.create_request":
        return {
            "id": output.get("id"),
            "resource_identifier": output.get("resource_identifier"),
            "requested_access_level": output.get("requested_access_level"),
            "status": output.get("status"),
        }
    return {}
