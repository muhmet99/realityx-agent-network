# REALITYX Platform Architecture

## Product boundary

REALITYX is a prompt-driven, general-purpose automation platform. A user describes an outcome in natural language; the platform converts the request into a versioned, reviewable plan, selects permitted agents and tools, orchestrates execution through n8n, and reports verified results.

The existing conversation-simulation experience is retained as an example domain module, not as the product boundary. New scenarios must be data- and prompt-driven rather than restricted to a hard-coded catalogue.

## Core components and ownership

| Component | Responsibility | Must not become |
|---|---|---|
| Web / Android clients | User interaction, approvals, live status and reports | Workflow execution engines |
| FastAPI application API | Identity, projects, scenario definitions, agent registry, permissions, run state and audit APIs | A replacement for n8n |
| n8n | Event-driven orchestration, schedules, integrations, retries and workflow execution | The system of record for business data |
| Agent Runtime | Agent lifecycle, prompt assembly, tool mediation, context and model calls | An unrestricted shell or credential store |
| LLM Gateway | Provider/model abstraction, routing, usage limits and telemetry | A provider-specific dependency |
| PostgreSQL | Durable application records, workflow metadata and audit events | A shared unpartitioned tenant store |
| Vector extension/store | Permission-filtered semantic retrieval | The authoritative store for structured records |
| Voice/Telephony Gateway | Streaming audio, STT/TTS, SIP/PBX integration and call lifecycle | A bypass around authorization and approvals |
| Observability | Logs, metrics, traces, execution history and alerts | A place to store secrets or raw sensitive content by default |

## Request lifecycle

1. Authenticate the user and resolve tenant, project and permissions.
2. Accept the natural-language request and attached context.
3. Analyse intent, goals, inputs, outputs, constraints, risk and ambiguities.
4. Ask a concise clarification only when a missing fact blocks safe execution.
5. Produce a versioned Scenario Specification (JSON) with explicit steps, dependencies, required tools, expected outputs, budgets, timeouts and approval requirements.
6. Validate the specification against a versioned schema and policy engine.
7. Select agents from the registry according to capabilities, availability, permissions and cost limits.
8. Compile the approved specification into one or more n8n workflows or invoke reusable orchestration workflows.
9. Execute with idempotency keys, bounded retries, timeouts, concurrency controls and cancellation.
10. Require human approval for destructive, financial, external-publication, telephony-cost or otherwise high-impact actions.
11. Persist run events and outputs; evaluate results against acceptance criteria.
12. Present a plain-language report, evidence, failures and next actions.

## Scenario Specification

Every scenario is versioned and portable. The schema should include:
- schema_version, scenario_id, version, name and description
- input_schema, output_schema and constraints
- steps[] with stable IDs, dependencies, agent/capability, tool references and bounded execution settings
- permissions[], risk_level and approval_policy
- budgets for time, model usage and external actions
- acceptance_criteria, failure_policy, created_at and updated_at

Never execute arbitrary generated code or import an untrusted workflow automatically. Generated plans must first pass schema validation, policy checks and approval rules. Export/import must preserve version and provenance metadata.

## Agent contract

An agent package has a stable ID and semantic version, role/instructions, capability declarations, model policy, allowed tool scopes, memory policy, resource limits, health check, evaluation criteria and provenance/signature metadata.

The registry supports draft, validate, review, install, configure, enable, disable, update, rollback and uninstall. Third-party agents and workflows are untrusted until reviewed. Credentials are injected at runtime from a secret manager and are never embedded in packages.

## n8n integration pattern

Use n8n as the orchestrator through stable, authenticated internal webhooks and APIs. Prefer reusable workflows such as:
- request-intake
- plan-and-validate
- agent-dispatch
- run-step
- approval-wait
- schedule-trigger
- retry-and-recovery
- cancel-run
- evaluate-and-report

Every workflow contract defines input/output JSON, authentication, timeout, retry policy, idempotency behavior, error route and version. Keep durable application state in PostgreSQL/API, not only in n8n execution payloads. Do not expose editor or webhook endpoints publicly without TLS, authentication, rate limiting and network controls.

## Reliability and safety

- Idempotency key per user intent and executable step.
- Bounded exponential retry with jitter; retry only safe/retryable operations.
- Per-step and whole-run deadlines; cancellation propagation.
- Concurrency and queue limits; circuit breakers for failing dependencies.
- Dead-letter/error state and operator-visible recovery.
- Explicit approval gates and immutable audit events for high-impact actions.
- Tool allowlists, least privilege, tenant/project scoping and prompt-injection defenses.
- Secrets are stored outside Git, prompts, workflow exports and logs.
- Emergency stop disables new runs and safely interrupts cancellable work.

## Storage and tenancy

Use PostgreSQL as the durable source of truth. Model users, tenants, projects, scenarios and versions, agents and versions, tool grants, runs, step attempts, approvals, audit events, memory records and provider usage as separate entities. Enforce tenant/project authorization in the API and database access layer. Vector retrieval must apply the same authorization filters as structured retrieval.

SQLite may remain a development-only adapter during migration, but production concurrency, multi-user access and audit requirements require PostgreSQL.

## Model and memory strategy

The LLM Gateway exposes provider-neutral interfaces and supports local Ollama plus optional remote providers. Model selection is policy-driven by task capability, quality, latency, privacy and budget. Provider failures must be explicit; no silent fallback that changes data-sharing boundaries.

Memory is separated into conversation, project knowledge and agent-scoped memory. Each memory item has owner/scope, source, timestamp, retention policy and deletion path. Semantic search is supplemental and permission-filtered.

## Voice and telephony

Keep voice transport independent from the orchestration core. Browser/WebRTC voice and SIP/PBX calls feed a common authenticated voice-session interface. Asterisk or FreeSWITCH can provide local SIP extensions; PSTN/mobile calling requires a carrier/SIP trunk or GSM gateway. STT/TTS, Persian quality, streaming latency and barge-in must be benchmarked on target hardware. Call recording is opt-in with explicit notice and retention controls.

## Deployment and environments

Develop with Docker Compose on a supported PC/server. Keep services loopback-bound by default. Separate development, test and production configuration; use health checks, persistent volumes, backups, TLS/reverse proxy and secret rotation before remote exposure. Android is a client, not the default host for the complete Docker stack.

## Migration from the current scaffold

Current code is an early simulation prototype:
- FastAPI + SQLite session store
- static scenario catalogue
- direct Ollama chat path
- two inactive simulation-specific n8n workflows
- starter Persian web page

Preserve the simulation module as a compatibility example. Introduce generic scenario/run/agent contracts alongside it, then migrate clients and storage incrementally. Do not claim production readiness until runtime integration and end-to-end tests pass.
