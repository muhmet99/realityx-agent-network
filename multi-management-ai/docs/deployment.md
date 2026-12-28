# Deployment notes

No server purchase or installation is required for repository development. This guide is for the final Linux + Docker host after the project is ready.

## Services
- PostgreSQL 16: persistent application and n8n database.
- FastAPI backend: internal management and learning API.
- n8n: workflow automation.
- Nginx dashboard: Persian RTL interface preview.

The published ports bind to host loopback only by default:
- Dashboard: `127.0.0.1:8080`
- Backend API: `127.0.0.1:8000`
- n8n: `127.0.0.1:5678`

Do not expose these ports directly to the public internet. Put a TLS reverse proxy and access control in front of the dashboard and n8n when deploying remotely.

## First start on a fresh host

1. Copy `config/.env.example` to `.env`.
2. Replace all placeholder secrets. Use long random hexadecimal values for `POSTGRES_PASSWORD`, `N8N_ENCRYPTION_KEY`, and `INTERNAL_API_TOKEN`; keep the real Groq API key only in this local environment file.
3. Build and start services:

```bash
docker compose up -d --build
```

4. Check service health and logs:

```bash
docker compose ps
docker compose logs --tail=100 backend n8n dashboard
```

5. Open the dashboard and n8n through a local browser or SSH tunnel. The dashboard is a visual preview and is not yet connected to live API data.

## Database initialization

On a brand-new PostgreSQL volume, scripts in `database/` are executed in filename order by the official PostgreSQL image. The schema migration creates the core tables and the next migration seeds the 24 lesson curriculum.

Initialization scripts do not automatically rerun on an existing non-empty database volume. Back up the database and apply any new migration explicitly before upgrading an existing deployment.

## n8n setup

Import:
- `workflows/professor-max-v1.json`
- `workflows/ceo-multi-agent-v1.json`

The n8n container receives `GROQ_API_KEY`, `GROQ_MODEL`, `BACKEND_URL`, and `INTERNAL_API_TOKEN` from the host environment. Create a first user and a Professor Max conversation through the protected backend API as described in the API and Professor Max docs.

## Important production gaps

Before using real organization data:
- Replace the shared internal bearer token with proper user authentication and role-based authorization.
- Add HTTPS, reverse proxy, rate limits, secure cookie/session handling and backup automation.
- Review n8n environment-variable access and restrict editor access to trusted administrators.
- Test restore procedures and workflow retries.
- Connect the dashboard to authenticated backend endpoints.
- Run database migrations with a controlled migration process.
