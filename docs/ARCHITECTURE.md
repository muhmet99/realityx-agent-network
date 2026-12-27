# REALITYX Platform Architecture

## Product boundary
REALITYX is a prompt-driven, general-purpose automation platform. A user describes an outcome in natural language; the platform converts the request into a versioned, reviewable plan, selects permitted agents and tools, orchestrates execution through n8n, and reports verified results.

The existing conversation-simulation experience is retained as an example domain module, not as the product boundary. New scenarios must be data- and prompt-driven rather than restricted to a hard-coded catalogue.

## Core components and ownership

| Component | Responsibility | Phone-host implementation boundary |
|---|---|---|
| Web / Android clients | User interaction, approvals, live status and reports | Phone browser initially; native Android app later |
| FastAPI application API | Identity, projects, scenario definitions, agent registry, permissions, run state and audit APIs | Local Python process in Termux/PRoot |
| n8n | Event-driven orchestration, schedules, integrations, retries and workflow execution | n8n 2.x npm line in Debian PRoot for initial phone-only path; Docker-based newer line is not assumed available |
| Agent Runtime | Agent lifecycle, prompt assembly, tool mediation, context and model calls | Lightweight API module/process; isolated execution must not be assumed |
| LLM Gateway | Provider/model abstraction, routing, usage limits and telemetry | Remote provider optional; local inference only after device benchmark |
| Database | Durable application records, workflow metadata and audit events | SQLite for first single-user prototype; PostgreSQL only after resource/compatibility testing |
| Vector extension/store | Permission-filtered semantic retrieval | Deferred until measured RAM/storage capacity supports it |
| Voice/Telephony Gateway | Streaming audio, STT/TTS, SIP/PBX integration and call lifecycle | Separate later milestone; Android phone hardware/cellular stack is not automatically a SIP PBX |
| Observability | Logs, metrics, traces, execution history and alerts | Rotating local logs and persisted run state first |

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
Every scenario is versioned and portable. The schema includes schema_version, scenario_id, version, name, description, input_schema, output_schema, constraints, steps with stable IDs/dependencies/agent/tool references/bounded execution settings, permissions, risk_level, approval_policy, budgets, acceptance_criteria and failure_policy.

Never execute arbitrary generated code or import an untrusted workflow automatically. Generated plans must first pass schema validation, policy checks and approval rules. Export/import must preserve version and provenance metadata. The current import endpoint deliberately creates a new local scenario identity and imports only the validated current specification; it does not trust imported status, validation claims or runtime state.

## Agent contract
An agent package has a stable ID and semantic version, role/instructions, capability declarations, model policy, allowed tool scopes, memory policy, resource limits, health check, evaluation criteria and provenance/signature metadata.

The registry supports draft, validate, review, install, configure, enable, disable, update, rollback and uninstall. Third-party agents and workflows are untrusted until reviewed. Credentials are injected at runtime from a secret manager and are never embedded in packages.

## n8n integration pattern
Use n8n as the orchestrator through stable, authenticated internal webhooks and APIs. Prefer reusable workflows such as request-intake, plan-and-validate, agent-dispatch, run-step, approval-wait, schedule-trigger, retry-and-recovery, cancel-run and evaluate-and-report.

Every workflow contract defines input/output JSON, authentication, timeout, retry policy, idempotency behavior, error route and version. Keep durable application state in the application API, not only in n8n execution payloads. Do not expose editor or webhook endpoints publicly without TLS, authentication, rate limiting and network controls.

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
- Persist enough state to recover incomplete runs after Android kills a process or the device reboots.

## Storage and tenancy
Use a storage adapter so the application can start with SQLite for the first single-user phone milestone and migrate to PostgreSQL when the target runtime supports it. Model users, tenants, projects, scenarios and versions, agents and versions, tool grants, runs, step attempts, approvals, audit events, memory records and provider usage as separate entities. Enforce tenant/project authorization in the API and database access layer. Vector retrieval must apply the same authorization filters as structured retrieval.

SQLite is not the final multi-user production store. PostgreSQL is the target durable database for a later supported host or a phone deployment only after compatibility and resource testing.

## Model and memory strategy
The LLM Gateway exposes provider-neutral interfaces and supports optional local inference plus remote providers. Model selection is policy-driven by task capability, quality, latency, privacy and budget. Provider failures must be explicit; no silent fallback that changes data-sharing boundaries.

Memory is separated into conversation, project knowledge and agent-scoped memory. Each memory item has owner/scope, source, timestamp, retention policy and deletion path. Semantic search is supplemental and permission-filtered. Start with structured SQLite memory; add vector search only after device benchmarking.

## Voice and telephony
Keep voice transport independent from the orchestration core. Browser/WebRTC voice and SIP/PBX calls feed a common authenticated voice-session interface. Asterisk or FreeSWITCH can provide local SIP extensions on a supported Linux host; PSTN/mobile calling requires a carrier/SIP trunk or GSM gateway. The Android phone's cellular subscription does not automatically expose a programmable SIP/PBX interface. STT/TTS, Persian quality, streaming latency and barge-in must be benchmarked on target hardware. Call recording is opt-in with explicit notice and retention controls.

## Android phone-host deployment
The first target is a single-user, local-first host using Termux plus Debian ARM64 under PRoot-Distro. This is a constrained user-space Linux environment, not Docker and not a strong security sandbox.

Important n8n constraint: current n8n 3.x deployment is Docker-only; the npm distribution remains on n8n 2.x and receives security fixes. The npm path requires Node.js 20.19–24.x. Therefore the phone-only path is an explicitly version-pinned compatibility track, not an assumption of latest n8n feature parity. Keep orchestration contracts versioned so the engine can be upgraded or moved later.

Android may kill background processes due to battery/memory management. Termux:Boot and wake locks improve best-effort restart but do not guarantee 24/7 uptime. Persist run state and recover after restart. Begin with SQLite, one API process, one n8n process and no local vector DB/PBX. Benchmark local LLMs before enabling them.

See docs/ANDROID_HOSTING.md for preflight, installation stages, constraints and acceptance tests.

## Deployment and environments
The primary initial deployment target is the Android phone. Docker Compose remains available for development and a future supported Linux host, not as the phone's runtime assumption. Keep services loopback-bound by default. Separate development, test and production configuration; use health checks, persistent data, backups, TLS/reverse proxy and secret rotation before remote exposure.

## Migration from the current scaffold
Current code is an early simulation prototype: FastAPI + SQLite session store, static scenario catalogue, direct Ollama chat path, two inactive simulation-specific n8n workflows and starter Persian web page.

Preserve the simulation module as a compatibility example. Introduce generic scenario/run/agent contracts alongside it, then migrate clients and storage incrementally. Do not claim production readiness until runtime integration and end-to-end tests pass.
