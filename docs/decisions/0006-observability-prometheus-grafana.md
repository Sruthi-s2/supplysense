# 0006. Observability: Prometheus metrics, a Grafana dashboard, and audit log lines

- **Status:** Accepted
- **Date:** 2026-12-02

## Context

With several services (gateway, core API, agents, ML service) and AI models that can be slow or fail over from the
cloud to the local model, we must see whether the system is healthy: request rates, errors, response times, and what
the agents do (runs, approvals, actions). The data must not leak company names or questions.

## Options considered

1. **Prometheus + Grafana (chosen):** each service exposes `/metrics`; Prometheus scrapes; Grafana draws. Open source,
   runs locally in Compose, and the same metrics work in the cloud (Amazon Managed Prometheus / Grafana, or in-cluster).
2. **CloudWatch only:** natural on AWS, but nothing to show locally and ties the code to one cloud.
3. **OpenTelemetry tracing everywhere:** the most detail (one trace across services), but more setup than this project
   needs now; the agents already keep a step-by-step trace of each run in Agent Studio.

## Decision

Option 1. Every service counts requests per **endpoint pattern** (not the real URL, so no company aliases) with status
and duration; the agents also count runs, steps, approvals, actions, documents read and cloud→local fallbacks.
Prometheus and Grafana run in Docker Compose with a provisioned "SupplySense · Operations & AI agents" dashboard. Logs stay one line
per request plus one audit line per agent run (who, which model, which steps; never the question or answer).

## Consequences

- Health and agent activity are visible at a glance; slow endpoints and model failures stand out.
- In the cloud, the same `/metrics` are scraped by a managed Prometheus; logs go to CloudWatch. The load balancer only
  passes everything to the gateway, which answers `/metrics` only to requests from inside the network.
- Future work: OpenTelemetry traces across gateway → core API → agents, and alerts (error rate, model fallbacks).
