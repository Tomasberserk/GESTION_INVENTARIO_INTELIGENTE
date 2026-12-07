# 13 — Observability

## Structured JSON logs

Every structured application/security log line emitted by Gestión Neiva carries the standard
fields per **NFR-09**:

| Field | Meaning | Example |
|---|---|---|
| `timestamp` | ISO 8601 UTC timestamp | `"2026-11-30T12:00:00Z"` |
| `level` | Log severity level | `"INFO"`, `"WARNING"`, `"ERROR"` |
| `correlationId` | Unique UUID propagated via `X-Correlation-ID` | `"c7a9e1e2-9b2f-4c12-8e6f-123456789abc"` |
| `module` | Owning module logger namespace | `"pos_ventas"`, `"inventario"`, `"platform"` |
| `message` | Human-readable event description | `"Venta registrada exitosamente"` |

Carrying `correlationId` through middleware and facades allows tracing a request from the HTTP
router through stock verification in `inventario` to final commit in `pos_ventas`.

## Real Prometheus metrics (`GET /metrics`)

Instrumented in [`app/platform/metrics.py`](../app/platform/metrics.py) using `prometheus-client`
with a dedicated `CollectorRegistry` and exposed via `GET /metrics` (controlled by
`METRICS_ENABLED=true` by default):

| Metric | Type | Labels | Purpose |
|---|---|---|---|
| `http_requests_total` | Counter | `method`, `route`, `status_code` | Measures real traffic and error rates across all endpoints (including Agent/STT HTTP statuses) |
| `http_request_duration_seconds` | Histogram | `method`, `route` | Measures server middleware latency until response headers are available; external client timing is required for **NFR-01** and end-to-end STT latency, including network |
| `sales_completed_total` | Counter | *(none — global)* | Incremented strictly after `db.commit()` succeeds in `app/pos_ventas/internal/service.py` |
| `checkout_pre_auth_duration_seconds` | Histogram | *(none)* | Canonical checkout: middleware entry to authentication dependency entry; includes request preparation and possible scheduling waits, not an isolated queue measurement |
| `checkout_auth_duration_seconds` | Histogram | *(none)* | Canonical checkout authentication dependency, including JWT validation, user query and active-company validation; records rejected JWTs that enter this dependency too |
| `checkout_phase_duration_seconds` | Histogram | `phase` | Fixed phases: `tenancy`, `sale_initialize`, `stock_lock`, `commit`; intervals include the work and waits inside each phase |
| `checkout_auth_db_duration_seconds` | Histogram | `stage` | Opt-in auth stages: `connection_acquire`, `user_lookup`, `company_check`, `sql_execute_total`; stages overlap and are not additive |

### Checkout diagnostic interpretation

- Authentication and pre-auth samples select only `POST /api/v1/ventas/{empresa_id}`.
  FastAPI may expose `/ventas/{empresa_id}` as the included router template; the
  request path is inspected to distinguish aliases but is never persisted as a label.
  Rejections before the authentication dependency (for example a missing bearer
  header) do not enter these histograms.
- The capacity runner subtracts cumulative buckets before/after each load level
  and saves reconstructed, allowlisted bucket snapshots as `*-metrics-*.prom`.
  Each p95 is a bucket upper bound, not an exact percentile. Bounds cannot be
  added or subtracted to attribute HTTP latency to an unmeasured interval.
- The capacity runner allows up to 45 seconds for pending Locust tasks to
  finish. Final JSON records started/finished/response counts and failures;
  incomplete or failed runs are rejected. A normal stop and active duration
  within ±min(2 seconds, 10%) of the requested duration are required.
  `test_start`/`test_stopping` bound active time; `test_stop` freezes drain
  time before HTML rendering. The profile owns a monotonic deadline instead
  of the CLI timer, closes admission before draining, and shares one 45-second
  budget with Locust's fallback stop. Reentrant stops do not reset that budget.
  Durations are validated before database mutations; a subprocess watchdog
  allows active time + 45 s drain + 120 s startup/reporting, then fails closed.
  With one worker, every histogram's
  delta count must match final HTTP responses. Historical S4-6D/F evidence
  predates this guard and contains explicitly unequal populations. Scrapes are
  not atomic; the new check runs only after client tasks have finished.
- These registries are process-local. The one-worker diagnostic can use their
  deltas; the two-worker diagnostic reports internal timings as `N/D` because
  independent registries are not aggregated. HTTP timings still come from Locust.
- `CHECKOUT_AUTH_DIAGNOSTICS` is off by default and enabled in the isolated
  capacity Compose and in the Uvicorn child owned by the local runner. The
  SQLAlchemy listeners remain registered when off (dispatch overhead only,
  without collecting timing or SQL). After valid JWT decoding, it times acquisition on the same
  session just before the user lookup. This includes pool wait, connection
  opening/pre-ping and transaction preparation, not pure pool queue time.
- SQLAlchemy cursor events accumulate DBAPI execution time only inside the
  authentication ContextVar. No SQL text or parameters are retained. This
  includes driver/network/server time and excludes ORM compilation/materialization
  and some fetching; it is not PostgreSQL CPU time. User/company wall timings
  include their ORM work. SQL overlaps these stages, so neither durations nor
  percentile bounds should be added. Error and normal paths clear the context.
- Thread scheduling and host pressure remain unisolated. Instrumentation adds
  overhead and enables earlier connection acquisition in the diagnostic only;
  comparisons with previous runs are not a controlled performance improvement.

### Cardinality and privacy guarantees

- Labels use **only templated FastAPI routes** (e.g. `/api/v1/ventas/{empresa_id}`, `/api/agente/mensaje`, or `unmatched` for unknown paths).
- Never attach `empresa_id`, UUIDs, emails, products, JWT tokens, request bodies, or user messages as labels.
- `/metrics` never exposes credentials, tokens, tenant identifiers, or personal data.

## Health probes and dependency isolation

Availability is separated into three distinct layers so a Redis outage never takes down core POS
sales or inventory operations:

1. **Process liveness — `GET /health/live`:**
   - Verifies that the FastAPI process is alive and answering HTTP traffic.
   - **Never** queries PostgreSQL or pings Redis; always returns `200 OK` (`{"status": "ok", "version": "2.0.0"}`).
2. **Global service readiness (Sales & Inventory availability) — `GET /health/ready`** *(aliases: `GET /health`, `GET /api/health`, `GET /api/v1/health`)*:
   - Evaluates **PostgreSQL** (`SELECT 1`) and **Redis** (`PING` if `REDIS_URL` is configured).
   - **PostgreSQL** is the critical dependency blocking global availability (`503` when disconnected).
   - **Redis** degrades global status without taking down POS/inventory under the recommended production default (`HEALTH_REQUIRE_REDIS=false`).

| PostgreSQL | Redis | `HEALTH_REQUIRE_REDIS` | HTTP Status | `status` field | Operational meaning |
|---|---|---|---|---|---|
| `disconnected` | any | `false` or `true` | **`503`** | `"degraded"` | Critical outage — POS/inventory cannot operate |
| `connected` | `connected` | `false` or `true` | **`200`** | `"ok"` | Fully healthy (POS/inventory + Agent IA ready) |
| `connected` | `not_configured` / `disconnected` | **`false`** *(default)* | **`200`** | `"degraded"` | POS/inventory operational; Redis state preserved in JSON |
| `connected` | `not_configured` / `disconnected` | **`true`** *(strict optional)* | **`503`** | `"degraded"` | Strict opt-in readiness gate blocks traffic without Redis |

3. **AI Agent module availability (`/api/agente/*`):**
   - Controlled independently by [`app/services/agente/session_store.py`](../app/services/agente/session_store.py) and [`app/agente_ia/`](../app/agente_ia/).
   - When `ENVIRONMENT=production`, Redis is **strictly mandatory (fail-closed)** for multi-worker conversational sessions: if Redis is missing or unreachable, `/api/agente/mensaje` returns HTTP `503` with the Spanish session-unavailable detail while `/health/ready`, sales, and inventory continue operating.

---

**Related:** [`./runbook.md`](./runbook.md) · [`../04-requirements/non-functional.md`](../04-requirements/non-functional.md) · [`../10-devops/ci-cd.md`](../10-devops/ci-cd.md)
