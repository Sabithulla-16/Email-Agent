"""Lightweight, low-egress Prometheus-format HTTP metrics collector."""

from collections import defaultdict
from threading import Lock


class MetricsRegistry:
    """In-process Prometheus text-format metrics keyed by route template (no raw paths/IDs)."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._http_requests: dict[tuple[str, str, int], int] = defaultdict(int)
        self._http_duration_sum: dict[tuple[str, str], float] = defaultdict(float)
        self._http_duration_count: dict[tuple[str, str], int] = defaultdict(int)
        self._redis_health_check_failures: int = 0

    def record_redis_failure(self) -> None:
        with self._lock:
            self._redis_health_check_failures += 1

    def record_http(
        self, method: str, route_template: str, status_code: int, duration_s: float
    ) -> None:
        with self._lock:
            self._http_requests[(method, route_template, status_code)] += 1
            self._http_duration_sum[(method, route_template)] += duration_s
            self._http_duration_count[(method, route_template)] += 1

    def render_prometheus(self) -> str:
        lines = [
            "# HELP http_requests_total Total HTTP requests by method, route template, and status.",
            "# TYPE http_requests_total counter",
        ]
        with self._lock:
            for (method, route, code), val in sorted(self._http_requests.items()):
                lines.append(
                    f'http_requests_total{{method="{method}",'
                    f'route="{route}",status="{code}"}} {val}'
                )
            lines.extend(
                [
                    "# HELP http_request_duration_seconds_sum Total HTTP request duration.",
                    "# TYPE http_request_duration_seconds_sum counter",
                ]
            )
            for (method, route), dur_val in sorted(self._http_duration_sum.items()):
                lines.append(
                    f'http_request_duration_seconds_sum{{method="{method}",'
                    f'route="{route}"}} {dur_val:.6f}'
                )
            lines.extend(
                [
                    "# HELP http_request_duration_seconds_count Total timed HTTP requests.",
                    "# TYPE http_request_duration_seconds_count counter",
                ]
            )
            for (method, route), val in sorted(self._http_duration_count.items()):
                lines.append(
                    f'http_request_duration_seconds_count{{method="{method}",'
                    f'route="{route}"}} {val}'
                )
            lines.extend(
                [
                    "# HELP redis_health_check_failures_total Total failed Redis health checks.",
                    "# TYPE redis_health_check_failures_total counter",
                    f"redis_health_check_failures_total {self._redis_health_check_failures}",
                ]
            )
        return "\n".join(lines) + "\n"


_metrics_registry = MetricsRegistry()


def get_metrics_registry() -> MetricsRegistry:
    """Return global singleton metrics registry."""
    return _metrics_registry
