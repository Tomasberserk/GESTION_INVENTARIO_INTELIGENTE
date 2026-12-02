# 10 — Environments

## Environments

| Environment | Purpose | Infrastructure | Deployment trigger |
|---|---|---|---|
| `local` | Development and automated verification | Local workstation (FastAPI port `8000`, Vite SPA port `5173`, local PostgreSQL / optional Redis) | Developer manually |
| `production` | Live commercial service for stores (target architecture) | Render Web Service (FastAPI API, Python 3.12, `autoDeployTrigger: off`) + Vercel (React SPA) + managed PostgreSQL + managed Redis | GitHub Actions `deploy` job exclusively on semantic release tag `vX.Y.Z` (`environment: production`), pinning Render to `ref=${GITHUB_SHA}` |

> **Provisioning status:** Public production URLs, Render/Vercel deploy hooks, and production secrets are **not configured yet** and are intentionally absent from version control.

## Environment variables

### Backend API (Render / Local)

| Variable | Description | Default / Source |
|---|---|---|
| `DATABASE_URL` | PostgreSQL connection string (critical dependency) | Required secret (`sync: false` in `render.yaml`) |
| `REDIS_URL` | Redis connection URL (required fail-closed for Agent IA sessions in `ENVIRONMENT=production`) | Required secret in production (`sync: false`) |
| `SECRET_KEY` | Secret for HS256 JWT signing | Generated in Render (`generateValue: true`) |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | JWT access token lifetime in minutes | `30` (local) / `480` (`render.yaml`) |
| `SUPERADMIN_KEY` | Secret header key for `/superadmin/*` | Required secret (`sync: false`) |
| `ENVIRONMENT` | Runtime mode (`development` or `production`) | `development` locally / `production` in Render |
| `HEALTH_REQUIRE_REDIS` | Strictness toggle for `/health/ready` | `false` recommended in production (degraded 200 without Redis); `true` optional strict 503 mode |
| `METRICS_ENABLED` | Enables Prometheus scrape endpoint `GET /metrics` | `true` |
| `FRONTEND_URL` | Public Vercel SPA URL obtained once the frontend is deployed (added automatically to CORS allowlist) | `http://localhost:5173` locally / Render env var (`sync: false`) |
| `CORS_ORIGINS` | Comma-separated allowed browser origins (must include the final Vercel URL in production) | Local Vite origins / Render env var (`sync: false`) |
| `AI_PROVIDER` | Default LLM provider (`gemini` or `groq`) | `gemini` |
| `GEMINI_API_KEY` | Google Gemini API key | Required secret (`sync: false`) |
| `GROQ_API_KEY` | Groq Cloud LLM & Whisper API key | Required secret (`sync: false`) |

### Frontend SPA (Vercel / Local)

| Variable | Description | Source |
|---|---|---|
| `VITE_API_URL` | Public Render FastAPI API base URL obtained once the backend service is created | Vercel project Environment Variables |

### GitHub Actions (`production` Environment Secrets)

| Secret | Description |
|---|---|
| `RENDER_DEPLOY_HOOK_URL` | Render deploy hook URL triggered only on semantic tag `vX.Y.Z` |
| `VERCEL_DEPLOY_HOOK_URL` | Vercel deploy hook URL triggered only on semantic tag `vX.Y.Z` |

## Secret injection rule

Secrets and deploy hooks are never committed to Git. In `production`, secrets are injected exclusively via Render, Vercel, and GitHub Environment `production` settings per [`security-policy.md`](../00-governance/security-policy.md).

---

**Related:** [`./local-setup.md`](./local-setup.md) · [`./ci-cd.md`](./ci-cd.md)
