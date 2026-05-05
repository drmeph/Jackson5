# Add a `/healthz` endpoint

Add a `GET /healthz` endpoint to the existing FastAPI service. It should return
HTTP 200 with the JSON body `{"status": "ok"}`.

## Why

Container orchestrators (k8s, Fly, Cloud Run) need a liveness probe target.
We currently rely on `GET /` which also serves the homepage and is too
expensive for a high-frequency health check.

## Constraints

- Must not require authentication.
- Must respond in under 50ms p95.
- Must not touch the database, cache, or any external dependency.
- Must be covered by both an API-level test and a unit test.

## Out of scope

- A separate `/readyz` endpoint that checks downstream deps. (Future ticket.)
- Prometheus metrics. (Future ticket.)
