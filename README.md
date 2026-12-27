# REALITYX — Prompt-driven Automation Platform

REALITYX is an independent, extensible automation platform hosted initially on the user's Android phone. Users describe an outcome in natural language; REALITYX turns the request into a versioned plan, selects permitted agents and tools, orchestrates work through n8n, applies approval and safety controls, and reports verified results.

**This repository is separate from MAHDYAR. No MAHDYAR modules or business data belong here.**

## Product direction
- General-purpose prompt-driven scenario builder; not limited to a fixed catalogue.
- n8n as the orchestration and integration engine, behind a versioned adapter.
- FastAPI application API and agent runtime boundaries.
- SQLite for the first single-user phone milestone; PostgreSQL is the later multi-user target after compatibility testing.
- Provider-neutral model gateway; local inference only after device benchmarking.
- Persian-first web interface and later native Android client.
- Voice and telephony are mandatory product capabilities, staged after core phone-host stability.
- Agent registry and marketplace architecture with review and permission controls.

## Current implementation status

This branch is an early scaffold, not a production-ready platform:
- FastAPI provides the original simulation/session API and a new generic automation scenario-definition API.
- Automation scenarios have a versioned JSON contract, immutable version history, dependency-graph validation, export and safe revalidated import.
- High/critical-risk scenario definitions cannot disable human approval.
- A durable run control plane records step state, approval decisions, idempotency keys and append-only audit events. A fail-closed worker lease API can atomically claim approved queued runs, renew bounded leases and record dependency-checked step status reports; it still does not execute workflow steps.
- A persistent agent registry provides ten Persian role templates, configurable agent records, bounded budgets, validated tool allowlists and append-only change history. Registry mutations fail closed unless a server-side admin secret is configured.
- Run lifecycle API tests cover approval/rejection, pre-execution and cooperative cancellation, concurrent worker claims, expired lease handling, duplicate-request protection and audit immutability.
- Unit and HTTP-level API tests cover dependency ordering, unknown dependencies, cycles, critical-risk approval policy, persistence/version history, and safe import/export.
- The API does not execute generic scenarios yet; n8n dispatch, prompt-to-plan generation, authenticated approver identities and executor integration remain future work. Keep the API loopback-only.
- The current web UI is still a starter simulation interface.
- Two n8n workflow exports handle simulation intake and turns; they are inactive until imported and activated in a running n8n instance.
- Independent multi-agent runtime, persistent semantic memory, real PBX/SIP calls, marketplace installation and native Android app are not yet implemented.

## Agent registry

See [docs/AGENT_REGISTRY.md](docs/AGENT_REGISTRY.md) for role templates, registry APIs, permission declarations and the non-executable status of registered agents.

## Run control plane

See [docs/RUN_CONTROL.md](docs/RUN_CONTROL.md) for run lifecycle and [docs/WORKER_CONTRACT.md](docs/WORKER_CONTRACT.md) for worker lease, step-reporting and cooperative cancellation contracts.

## Android hosting constraint

The phone-host plan uses Termux plus Debian ARM64 under PRoot-Distro. PRoot is not Docker and does not provide real container isolation. Current n8n 3.x deployment is Docker-only; npm installs remain on n8n 2.x and require Node.js 20.19–24.x. The phone-only track therefore needs a pinned n8n 2.x compatibility test and does not claim n8n 3.x feature parity. Android may also stop background processes, so 24/7 availability is not guaranteed.

See [Android hosting guide](docs/ANDROID_HOSTING.md), [platform architecture](docs/ARCHITECTURE.md) and [implementation roadmap](docs/ROADMAP.md).

## Existing desktop/server Compose

docker-compose.yml remains available for development or a future supported Linux host. It is not the Android phone runtime. Do not expose n8n, API or PBX publicly without TLS, authentication, firewall rules and a reviewed security configuration.

## Runtime boundaries

Repository files and workflow exports are not evidence of deployment. Do not consider a feature complete until the relevant service has been run and tested. Keep all phone-host services loopback-only until authenticated remote access is designed.
