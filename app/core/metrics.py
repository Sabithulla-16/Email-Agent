"""Lightweight, low-egress Prometheus-format HTTP and domain metrics collector."""

from collections import defaultdict
from threading import Lock


class MetricsRegistry:
    """In-process Prometheus text-format metrics keyed by safe labels (no PII/raw paths)."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._http_requests: dict[tuple[str, str, int], int] = defaultdict(int)
        self._http_duration_sum: dict[tuple[str, str], float] = defaultdict(float)
        self._http_duration_count: dict[tuple[str, str], int] = defaultdict(int)
        self._redis_health_check_failures: int = 0
        self._db_health_check_failures: int = 0
        self._gmail_sync: dict[str, int] = defaultdict(int)
        self._email_delivery: dict[str, int] = defaultdict(int)
        self._arq_jobs: dict[tuple[str, str], int] = defaultdict(int)
        self._arq_job_duration_sum: dict[str, float] = defaultdict(float)
        self._arq_job_retries: dict[str, int] = defaultdict(int)
        self._llm_requests: dict[str, int] = defaultdict(int)
        self._llm_latency_sum: float = 0.0
        self._telegram_failures: int = 0

    def record_redis_failure(self) -> None:
        with self._lock:
            self._redis_health_check_failures += 1

    def record_db_failure(self) -> None:
        with self._lock:
            self._db_health_check_failures += 1

    def record_gmail_sync(self, status: str) -> None:
        with self._lock:
            self._gmail_sync[status] += 1

    def record_email_delivery(self, status: str) -> None:
        with self._lock:
            self._email_delivery[status] += 1

    def record_arq_job(self, job: str, status: str, duration_s: float = 0.0) -> None:
        with self._lock:
            self._arq_jobs[(job, status)] += 1
            self._arq_job_duration_sum[job] += duration_s

    def record_arq_retry(self, job: str) -> None:
        with self._lock:
            self._arq_job_retries[job] += 1

    def record_llm_call(self, status: str, duration_s: float = 0.0) -> None:
        with self._lock:
            self._llm_requests[status] += 1
            self._llm_latency_sum += duration_s

    def record_telegram_failure(self) -> None:
        with self._lock:
            self._telegram_failures += 1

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
                    "# HELP db_health_check_failures_total Total failed DB health checks.",
                    "# TYPE db_health_check_failures_total counter",
                    f"db_health_check_failures_total {self._db_health_check_failures}",
                    "# HELP telegram_delivery_failures_total Total failed Telegram deliveries.",
                    "# TYPE telegram_delivery_failures_total counter",
                    f"telegram_delivery_failures_total {self._telegram_failures}",
                    "# HELP llm_latency_seconds_sum Total LLM call duration.",
                    "# TYPE llm_latency_seconds_sum counter",
                    f"llm_latency_seconds_sum {self._llm_latency_sum:.6f}",
                ]
            )
            for st, val in sorted(self._gmail_sync.items()):
                lines.append(f'gmail_sync_total{{status="{st}"}} {val}')
            for st, val in sorted(self._email_delivery.items()):
                lines.append(f'email_delivery_total{{status="{st}"}} {val}')
            for (job, st), val in sorted(self._arq_jobs.items()):
                lines.append(f'arq_job_executions_total{{job="{job}",status="{st}"}} {val}')
            for job, dur in sorted(self._arq_job_duration_sum.items()):
                lines.append(f'arq_job_duration_seconds_sum{{job="{job}"}} {dur:.6f}')
            for job, val in sorted(self._arq_job_retries.items()):
                lines.append(f'arq_job_retries_total{{job="{job}"}} {val}')
            for st, val in sorted(self._llm_requests.items()):
                lines.append(f'llm_requests_total{{status="{st}"}} {val}')
        return "\n".join(lines) + "\n"


_metrics_registry = MetricsRegistry()


def get_metrics_registry() -> MetricsRegistry:
    """Return global singleton metrics registry."""
    return _metrics_registry
