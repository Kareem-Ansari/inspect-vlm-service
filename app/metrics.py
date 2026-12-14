"""Prometheus metrics for the service.

Labels are a small fixed set. Never put question text or file names in a label:
every new value would create a new time series.
"""
from prometheus_client import Counter, Histogram

STATUSES = ("ok", "bad_request", "rejected", "error")  # rejected = turned away by a rate or load limit

ASK_REQUESTS = Counter("ask_requests_total", "Requests to /ask", ["status"])
ASK_LATENCY = Histogram(
    "ask_latency_seconds",
    "Time to answer /ask, including time spent waiting for the model",
    # Finer steps where answers actually land under load; a quantile can only be
    # estimated to the width of the bucket it falls in
    buckets=(0.5, 1, 2, 3, 4, 6, 8, 12, 16, 20, 24, 32, 48),
)

# Create every status series at zero, so dashboards and alert rules have data
# to work with before the first error ever happens
for _status in STATUSES:
    ASK_REQUESTS.labels(status=_status)
