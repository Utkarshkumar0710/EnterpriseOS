"""Thread-safe Prometheus-compatible metrics registry (zero external dependencies)."""

from __future__ import annotations

import re
import threading
from collections import defaultdict
from dataclasses import dataclass

_UUID_SEGMENT_RE = re.compile(
    r"/[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
)
_NUMERIC_SEGMENT_RE = re.compile(r"/\d+(?=/|$)")

LATENCY_BUCKETS: tuple[float, ...] = (
    0.005,
    0.01,
    0.025,
    0.05,
    0.1,
    0.25,
    0.5,
    1.0,
    2.5,
    5.0,
    10.0,
)


def sanitize_path_label(path: str) -> str:
    """Normalize dynamic IDs in URL paths so metrics never expose entity IDs or PII."""
    cleaned = path.split("?", 1)[0]
    cleaned = _UUID_SEGMENT_RE.sub("/{id}", cleaned)
    return _NUMERIC_SEGMENT_RE.sub("/{id}", cleaned)


def _escape_label_value(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def _format_labels(labels: tuple[tuple[str, str], ...]) -> str:
    if not labels:
        return ""
    joined = ",".join(f'{k}="{_escape_label_value(v)}"' for k, v in labels)
    return f"{{{joined}}}"


@dataclass(slots=True)
class _HistogramState:
    bucket_counts: list[int]
    count: int = 0
    total_sum: float = 0.0


class MetricsRegistry:
    """In-process thread-safe metrics collector rendering Prometheus 0.0.4 text."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._counters: dict[str, dict[tuple[tuple[str, str], ...], float]] = defaultdict(dict)
        self._histograms: dict[str, dict[tuple[tuple[str, str], ...], _HistogramState]] = (
            defaultdict(dict)
        )
        self._help: dict[str, tuple[str, str]] = {
            "enterpriseos_http_requests_total": (
                "counter",
                "Total HTTP requests processed by method, route template, and status code.",
            ),
            "enterpriseos_http_errors_total": (
                "counter",
                "Total HTTP error responses (4xx/5xx) by method, route template, and class.",
            ),
            "enterpriseos_http_request_duration_seconds": (
                "histogram",
                "HTTP request latency in seconds by method and route template.",
            ),
            "enterpriseos_worker_batches_total": (
                "counter",
                "Total provisioning worker polling batches by outcome.",
            ),
            "enterpriseos_worker_outbox_events_total": (
                "counter",
                "Total provisioning outbox events processed by status.",
            ),
            "enterpriseos_maintenance_runs_total": (
                "counter",
                "Total maintenance job executions by job name and outcome.",
            ),
            "enterpriseos_rate_limit_decisions_total": (
                "counter",
                "Total rate-limit evaluations by scope and decision.",
            ),
        }

    def reset(self) -> None:
        """Clear all recorded metric samples (intended for isolated unit tests)."""
        with self._lock:
            self._counters.clear()
            self._histograms.clear()

    def inc_counter(
        self, name: str, *, labels: dict[str, str] | None = None, amount: float = 1.0
    ) -> None:
        key = tuple(sorted((labels or {}).items()))
        with self._lock:
            series = self._counters[name]
            series[key] = series.get(key, 0.0) + amount

    def observe_histogram(
        self, name: str, value: float, *, labels: dict[str, str] | None = None
    ) -> None:
        key = tuple(sorted((labels or {}).items()))
        with self._lock:
            series = self._histograms[name]
            state = series.get(key)
            if state is None:
                state = _HistogramState(bucket_counts=[0] * len(LATENCY_BUCKETS))
                series[key] = state
            state.count += 1
            state.total_sum += value
            for idx, bound in enumerate(LATENCY_BUCKETS):
                if value <= bound:
                    state.bucket_counts[idx] += 1

    def record_http_request(
        self, *, method: str, path: str, status_code: int, duration_seconds: float
    ) -> None:
        route_label = sanitize_path_label(path)
        self.inc_counter(
            "enterpriseos_http_requests_total",
            labels={
                "method": method.upper(),
                "path": route_label,
                "status_code": str(status_code),
            },
        )
        self.observe_histogram(
            "enterpriseos_http_request_duration_seconds",
            duration_seconds,
            labels={"method": method.upper(), "path": route_label},
        )
        if status_code >= 400:
            status_class = "5xx" if status_code >= 500 else "4xx"
            self.inc_counter(
                "enterpriseos_http_errors_total",
                labels={
                    "method": method.upper(),
                    "path": route_label,
                    "status_class": status_class,
                },
            )

    def record_worker_batch(
        self,
        *,
        outcome: str,
        claimed: int = 0,
        completed: int = 0,
        retried: int = 0,
        dead_lettered: int = 0,
        cancelled: int = 0,
        stale_fenced: int = 0,
        lease_expired: int = 0,
    ) -> None:
        self.inc_counter("enterpriseos_worker_batches_total", labels={"outcome": outcome})
        for status, count in (
            ("claimed", claimed),
            ("completed", completed),
            ("retried", retried),
            ("dead_lettered", dead_lettered),
            ("cancelled", cancelled),
            ("stale_fenced", stale_fenced),
            ("lease_expired", lease_expired),
        ):
            if count > 0:
                self.inc_counter(
                    "enterpriseos_worker_outbox_events_total",
                    labels={"status": status},
                    amount=float(count),
                )

    def record_maintenance_run(self, *, job: str, outcome: str) -> None:
        self.inc_counter(
            "enterpriseos_maintenance_runs_total",
            labels={"job": job, "outcome": outcome},
        )

    def record_rate_limit_decision(self, *, scope: str, decision: str) -> None:
        self.inc_counter(
            "enterpriseos_rate_limit_decisions_total",
            labels={"scope": scope, "decision": decision},
        )

    def render_prometheus(self) -> str:
        """Render all metrics in Prometheus text exposition format 0.0.4."""
        lines: list[str] = []
        with self._lock:
            for name, (mtype, help_text) in self._help.items():
                lines.append(f"# HELP {name} {help_text}")
                lines.append(f"# TYPE {name} {mtype}")
                if mtype == "counter":
                    for labels, value in sorted(self._counters.get(name, {}).items()):
                        formatted = int(value) if value.is_integer() else value
                        lines.append(f"{name}{_format_labels(labels)} {formatted}")
                elif mtype == "histogram":
                    for labels, state in sorted(self._histograms.get(name, {}).items()):
                        for idx, bound in enumerate(LATENCY_BUCKETS):
                            b_labels = (*labels, ("le", str(bound)))
                            lines.append(
                                f"{name}_bucket{_format_labels(b_labels)} "
                                f"{state.bucket_counts[idx]}"
                            )
                        inf_labels = (*labels, ("le", "+Inf"))
                        lines.append(f"{name}_bucket{_format_labels(inf_labels)} {state.count}")
                        lines.append(f"{name}_sum{_format_labels(labels)} {state.total_sum:.6f}")
                        lines.append(f"{name}_count{_format_labels(labels)} {state.count}")
        return "\n".join(lines) + "\n"


metrics = MetricsRegistry()
