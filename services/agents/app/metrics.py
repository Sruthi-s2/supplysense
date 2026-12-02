"""Prometheus metrics: how many requests this service handles, how fast, and how many fail.

GET /metrics returns them in Prometheus' text format; Prometheus scrapes it every 15 seconds (deploy/local/observability)
and Grafana draws the dashboard. The route label is the endpoint pattern (/companies/{company_alias}/...), never the
real URL, so no company names or ids end up in the metrics.
"""

import ipaddress
import time

from fastapi import FastAPI, HTTPException, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

REQUESTS = Counter("http_requests_total", "HTTP requests handled", ["service", "method", "route", "status"])
LATENCY = Histogram("http_request_duration_seconds", "Time to answer an HTTP request", ["service", "method", "route"],
                    buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30, 60, 120))


def _internal(request: Request) -> bool:
    """A request from inside the network: a private address, not passed on by a load balancer."""
    if "x-forwarded-for" in request.headers:
        return False
    try:
        return ipaddress.ip_address(request.client.host).is_private if request.client else False
    except ValueError:
        return request.client.host == "testclient"


def instrument(app: FastAPI, service: str, internal_only: bool = False) -> None:
    """Measure every request and add GET /metrics. Call it right after creating the app.
    internal_only: for the public gateway, answer /metrics only inside the network."""

    @app.middleware("http")
    async def measure(request: Request, call_next):
        started = time.perf_counter()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            return response
        finally:
            route = getattr(request.scope.get("route"), "path", "unmatched")
            if route not in ("/metrics", "/health"):
                REQUESTS.labels(service, request.method, route, str(status)).inc()
                LATENCY.labels(service, request.method, route).observe(time.perf_counter() - started)

    @app.get("/metrics", include_in_schema=False)
    def metrics(request: Request):
        if internal_only and not _internal(request):
            raise HTTPException(404, "Not found")
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


# What the agents do (Agent Studio numbers on the dashboard).
AGENT_RUNS = Counter("agent_runs_total", "Agent runs (a question, a workflow, or a resume after an approval)",
                     ["kind", "status", "model"])
AGENT_RUN_SECONDS = Histogram("agent_run_duration_seconds", "Time an agent run took", ["kind"],
                              buckets=(1, 2.5, 5, 10, 20, 40, 60, 120, 300))
AGENT_STEPS = Counter("agent_steps_total", "Steps in agent runs: delegations, tool calls, approvals, actions",
                      ["agent", "kind"])
DOCUMENTS = Counter("documents_read_total", "Invoices read by the Document agent", ["model", "matched"])
MODEL_FALLBACKS = Counter("model_fallbacks_total", "Cloud model failed and the local model answered instead")
