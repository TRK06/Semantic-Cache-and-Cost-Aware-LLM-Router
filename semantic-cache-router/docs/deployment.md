# Deployment guide

This guide covers three targets:

1. [Single server with Docker Compose](#1-single-server-with-docker-compose): one VM, everything in containers. The quickest path to a shared demo or internal tool.
2. [Managed cloud services](#2-managed-cloud-services): API and dashboard as containers on a platform of your choice, managed PostgreSQL and Redis.
3. [Kubernetes](#3-kubernetes): outline and manifest snippets.

Start with the [pre-deployment checklist](#pre-deployment-checklist) whichever you choose. [Operational caveats](#operational-caveats) lists what the current code does **not** coordinate across instances.

## Build artefacts

| Image | Built from | Listens on | Health check |
| --- | --- | --- | --- |
| API | `semantic-cache-router/Dockerfile` | `8000` | `GET /health` |
| Dashboard | `semantic-cache-router/dashboard/Dockerfile` (static build served by nginx) | `8080` | `GET /healthz` |

```bash
# API: INSTALL_EMBEDDINGS=true adds PyTorch + Sentence Transformers (~2 GB image)
docker build --build-arg INSTALL_EMBEDDINGS=false -t scr-api:latest semantic-cache-router

# Dashboard: VITE_* values are baked in at build time
docker build --build-arg VITE_API_BASE_URL=https://api.example.com -t scr-dashboard:latest semantic-cache-router/dashboard
```

Both images run as non-root users. CI builds both on every push and smoke-tests the API container.

## Pre-deployment checklist

- [ ] **Authentication.** Set `API_KEYS` (see `scripts/generate_api_key.py`) or put the API behind a gateway that authenticates users and sets `X-Tenant-ID` itself. Without one of these, anyone can claim any tenant.
- [ ] **Secrets.** `LLM_API_KEY`, `API_KEYS` and database passwords come from a secret manager or an untracked `.env`, never from the image or Git.
- [ ] **Database.** PostgreSQL (`DATABASE_URL=postgresql+asyncpg://...`). Run `alembic upgrade head` as a release step before the new API version starts.
- [ ] **Cache.** Redis Stack (RediSearch) for a shared cache across instances: `REDIS_ENABLED=true`, `REDIS_URL=...`. Plain Redis is not enough. Treat Redis as sensitive: it stores cached answers.
- [ ] **Environment.** `ENVIRONMENT=production` (disables the permissive localhost CORS rule). `CORS_ORIGINS=["https://dashboard.example.com"]` listing the exact dashboard origin(s).
- [ ] **Prices.** `SMALL_MODEL`, `LARGE_MODEL`, the four `*_PRICE_PER_MILLION` values and `PRICING_VERSION` match your provider's current prices, identical on every instance.
- [ ] **Budgets.** `MONTHLY_BUDGET_USD` set to a sensible default; per-tenant overrides via `PUT /api/v1/budget/config`.
- [ ] **TLS** terminates at a reverse proxy or load balancer in front of both services.
- [ ] **Metrics.** `/metrics` is public by design for Prometheus; block it at the proxy or network level.
- [ ] **Semantic reuse** stays off (`SEMANTIC_CACHE_EXPERIMENTAL_ENABLED=false`) unless you have evaluated it on your own data.

## 1. Single server with Docker Compose

Tested layout: one Linux VM (2 vCPU, 4 GB RAM is enough without embeddings) with Docker Engine and Compose v2.24 or later.

### Steps

1. Install Docker and clone the repository on the server.

   ```bash
   git clone https://github.com/TRK06/Semantic-Cache-and-Cost-Aware-LLM-Router.git
   cd Semantic-Cache-and-Cost-Aware-LLM-Router/semantic-cache-router
   cp .env.example .env
   ```

2. Edit `.env`:

   ```dotenv
   POSTGRES_PASSWORD=<long random value>
   PUBLIC_API_URL=https://api.example.com        # what browsers use to reach the API
   CORS_ORIGINS=["https://app.example.com"]      # where the dashboard is served
   API_KEYS={"<sha256 digest>":"acme"}           # from scripts/generate_api_key.py
   LLM_PROVIDER=openai
   LLM_API_KEY=<provider key>
   INSTALL_EMBEDDINGS=false
   EMBEDDING_PROVIDER=hash
   ```

   Generate a password with `openssl rand -base64 32`.

3. Start the stack with the production override:

   ```bash
   docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build
   ```

   What the override changes (see comments in [`docker-compose.prod.yml`](../docker-compose.prod.yml)):
   - requires `POSTGRES_PASSWORD` and uses it for the API connection string;
   - runs a one-shot `migrate` service (`alembic upgrade head`) and starts the API only after it succeeds;
   - stops publishing Redis on the host;
   - serves the dashboard as a static nginx build on host port `5173`;
   - sets `ENVIRONMENT=production`, restart policies and a memory limit for the API.

4. Check it:

   ```bash
   docker compose -f docker-compose.yml -f docker-compose.prod.yml ps
   curl -fsS http://localhost:8000/health
   curl -fsS http://localhost:5173/healthz
   ```

5. Put TLS in front. Example [Caddy](https://caddyserver.com) config (automatic HTTPS certificates):

   ```caddyfile
   api.example.com {
       @metrics path /metrics
       respond @metrics 404
       reverse_proxy localhost:8000
   }
   app.example.com {
       reverse_proxy localhost:5173
   }
   ```

   Then allow only ports 80 and 443 through the server firewall.

### Updating

```bash
git pull
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build
```

The `migrate` service runs again before the new API starts. Migrations are forward-only; take a database backup first (below).

### Backups

```bash
# back up
docker compose exec -T postgres pg_dump -U scr -d scr | gzip > scr-$(date +%F).sql.gz
# restore into an empty database
gunzip -c scr-2027-01-02.sql.gz | docker compose exec -T postgres psql -U scr -d scr
```

Redis holds only cache entries with a TTL; losing it costs cache hits, not data.

## 2. Managed cloud services

The same two images run on any container platform (AWS ECS/Fargate or App Runner, Google Cloud Run, Azure Container Apps, Fly.io, Render, Railway, …). The platform-specific steps differ, but the shape is always:

1. **Provision state**
   - Managed PostgreSQL 14+ with TLS and automated backups.
   - Redis Stack / RediSearch. Many managed "Redis" products do not include the search module; check for vector search support (e.g. Redis Cloud). Without it, set `REDIS_ENABLED=false` and accept a per-instance cache.
2. **Push images** to your registry (ECR, Artifact Registry, ACR, GHCR).
3. **Run migrations** as a one-off job or release command with the API image:

   ```bash
   python -m alembic upgrade head
   ```

4. **Deploy the API** container:
   - port `8000`, health check `GET /health`;
   - environment from the checklist above, secrets injected by the platform's secret store;
   - at least 512 MB memory without embeddings, about 2 GB with `INSTALL_EMBEDDINGS=true`.
5. **Deploy the dashboard**, either:
   - the dashboard image (port `8080`, health check `GET /healthz`), built with `VITE_API_BASE_URL=https://<api host>`; or
   - the static files from `npm run build` (`dashboard/dist/`) on any static host or CDN.
6. **Point DNS and TLS** at both, add the dashboard origin to `CORS_ORIGINS`, and restrict `/metrics`.
7. **Scrape metrics** with Prometheus (or the platform's Prometheus-compatible agent) and alert on error rate, p95 latency and `scr_budget_reconciliation_failures_total`.

Serverless platforms that scale to zero work, but the first request after idle pays the cold start (seconds without embeddings, much longer with them).

## 3. Kubernetes

Minimal shape: a `Deployment` + `Service` for each image, a `Job` for migrations, `Secret`s for credentials and an `Ingress` for TLS. Core of the API deployment:

```yaml
apiVersion: apps/v1
kind: Deployment
metadata: {name: scr-api}
spec:
  replicas: 2
  selector: {matchLabels: {app: scr-api}}
  template:
    metadata: {labels: {app: scr-api}}
    spec:
      containers:
        - name: api
          image: ghcr.io/<you>/scr-api:1.0.0
          ports: [{containerPort: 8000}]
          envFrom:
            - configMapRef: {name: scr-config}   # non-secret settings
            - secretRef: {name: scr-secrets}     # DATABASE_URL, LLM_API_KEY, API_KEYS
          readinessProbe: {httpGet: {path: /health, port: 8000}, periodSeconds: 10}
          livenessProbe: {httpGet: {path: /health, port: 8000}, initialDelaySeconds: 20, periodSeconds: 20}
          resources:
            requests: {cpu: 250m, memory: 512Mi}
            limits: {memory: 1Gi}
---
apiVersion: batch/v1
kind: Job
metadata: {name: scr-migrate}
spec:
  template:
    spec:
      restartPolicy: Never
      containers:
        - name: migrate
          image: ghcr.io/<you>/scr-api:1.0.0
          command: ["python", "-m", "alembic", "upgrade", "head"]
          envFrom: [{secretRef: {name: scr-secrets}}]
```

Run the migration `Job` (or a Helm pre-upgrade hook) before rolling out a new API version.

## Configuration reference

All settings are environment variables; [`.env.example`](../.env.example) lists them with defaults. The ones that matter most in deployment:

| Variable | Production value |
| --- | --- |
| `ENVIRONMENT` | `production` |
| `DATABASE_URL` | `postgresql+asyncpg://user:pass@host:5432/db` |
| `REDIS_ENABLED`, `REDIS_URL` | `true`, `redis://` or `rediss://` URL of Redis Stack |
| `API_KEYS` | JSON map of SHA-256 digest → tenant |
| `CORS_ORIGINS` | JSON list of exact dashboard origins |
| `LLM_PROVIDER`, `LLM_API_BASE`, `LLM_API_KEY` | `openai`, provider URL, key from a secret store |
| `SMALL_MODEL`, `LARGE_MODEL`, `*_PRICE_PER_MILLION`, `PRICING_VERSION` | your models and their current prices |
| `MONTHLY_BUDGET_USD` | default monthly cap per tenant |
| `RATE_LIMIT_PER_MINUTE` | per tenant (auth on) or per IP (auth off), per process |
| `CACHE_TTL_SECONDS` | how long answers may be reused |
| `INSTALL_EMBEDDINGS` (build arg), `EMBEDDING_PROVIDER` | `false` + `hash` for small images; `true` + `sentence-transformers` for semantic experiments |
| `VITE_API_BASE_URL` (dashboard build arg) | public URL of the API |

## Operational caveats

- **Process-local pieces.** The rate limiter and cache-miss coalescing are per process. With several API instances, identical misses may each call the provider, and each instance enforces its own rate limit. Use a gateway rate limiter for a hard global limit.
- **Budgets are estimates.** The SQL ledger atomically reserves and settles estimated costs per tenant and month across all instances, but it cannot see spend from other callers of the same provider account, and it is not reconciled against invoices. `actual_cost_usd` is only set when the provider reports a USD amount.
- **Data stored.** SQL keeps request metadata and a short query preview, plus full chat messages for conversations. Redis keeps cached answers and embeddings. Apply your retention and deletion rules to both.
- **Provider timeouts.** After a network timeout the provider may still bill the request; the ledger cannot know.
- **Semantic reuse** remains experimental; see [semantic_cache_evaluation.md](semantic_cache_evaluation.md).
