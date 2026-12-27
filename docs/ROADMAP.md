# REALITYX implementation roadmap

The product target is a prompt-driven general-purpose automation platform. The current branch is an early conversation-simulation prototype; simulation remains one sample domain module, not the platform's fixed scope.

## Current verified baseline
- [x] Independent development branch: realityx/n8n-local-first.
- [x] Docker Compose scaffold for n8n, PostgreSQL, FastAPI and optional Ollama.
- [x] FastAPI simulation/session API with SQLite persistence.
- [x] Starter Persian web interface.
- [x] Two simulation-specific n8n workflow exports.
- [x] Initial architecture, telephony and marketplace notes.
- [ ] Runtime deployment and smoke tests on the user's machine.
- [ ] Generic prompt-driven automation contracts and execution lifecycle.
- [ ] Authentication, authorization and production-grade PostgreSQL application schema.

## Phase 1 — Architecture and product contracts
- [x] Define component ownership and request lifecycle.
- [x] Define generic versioned Scenario Specification direction.
- [x] Define agent package lifecycle and n8n integration pattern.
- [x] Document safety, reliability, tenancy, voice and migration boundaries.
- [ ] Review architecture against a user-provided real-world master prompt and acceptance criteria.

## Phase 2 — Foundation and application data model
- [ ] Establish environment configuration and reproducible local deployment.
- [ ] Add PostgreSQL application database and migration tooling.
- [ ] Add tenant/user/project identity model and authorization boundaries.
- [ ] Add durable scenario, scenario-version, agent, run, step, approval and audit entities.
- [ ] Add health/readiness endpoints and structured logging.
- [ ] Add automated unit, API and integration tests.

## Phase 3 — n8n orchestration foundation
- [ ] Add authenticated internal webhook contracts.
- [ ] Build generic request-intake and plan-validation workflows.
- [ ] Build reusable dispatch, step execution, approval and report workflows.
- [ ] Add idempotency, bounded retries, timeouts, cancellation and error routing.
- [ ] Add workflow export/import validation and version tracking.
- [ ] Verify workflows in a running n8n instance; repository JSON alone is not runtime proof.

## Phase 4 — Agent Runtime and registry
- [ ] Implement agent manifest schema and registry API.
- [ ] Implement tool allowlists, scoped credentials and per-agent resource budgets.
- [ ] Implement model gateway and provider health checks.
- [ ] Implement multi-agent task delegation and result aggregation.
- [ ] Add agent versioning, validation, rollback and evaluation.

## Phase 5 — Prompt-driven Scenario Builder
- [ ] Convert free-form requests into structured, versioned scenario specifications.
- [ ] Validate schemas, dependencies, permissions, budgets and acceptance criteria.
- [ ] Ask users only for blocking ambiguities.
- [ ] Generate or select reusable n8n workflows from approved specifications.
- [ ] Add scenario editing, cloning, import/export and execution preview.
- [ ] Retain existing simulation scenarios as sample templates.

## Phase 6 — Reliable automation and memory
- [ ] Add queue/concurrency controls and safe retry semantics.
- [ ] Add emergency stop, resume/replay and operator recovery.
- [ ] Add conversation, project and agent-scoped memory.
- [ ] Add permission-filtered vector retrieval and retention/deletion controls.
- [ ] Add run evaluation, cost accounting and audit reports.

## Phase 7 — User experience
- [ ] Replace the starter page with a Persian RTL dashboard.
- [ ] Add assistant, scenario builder, agent registry, runs, approvals and reports.
- [ ] Add connection/model settings without exposing secrets.
- [ ] Add guided explanations so users do not need to operate n8n directly.

## Phase 8 — Voice and telephony
- [ ] Benchmark Persian STT/TTS options on target hardware.
- [ ] Implement streaming voice sessions and barge-in.
- [ ] Deploy local Asterisk/FreeSWITCH and test SIP extension calls.
- [ ] Add optional carrier/SIP trunk or GSM gateway for public phone networks.
- [ ] Add caller authentication, consent, call logs and cost controls.

## Phase 9 — Agent marketplace
- [ ] Implement signed/versioned package format and compatibility checks.
- [ ] Add review, install, update, rollback and uninstall flows.
- [ ] Add sandboxing, permission disclosure and security scanning.
- [ ] Add discovery/rating UI; payment remains disabled until separately approved.

## Phase 10 — Android client
- [ ] Stabilize API contracts and authentication first.
- [ ] Build Android chat, scenario, run status, notifications and approvals.
- [ ] Integrate voice features and supported call flows.
- [ ] Verify background execution and battery/platform constraints.

## Phase 11 — Release readiness
- [ ] Security review and threat model.
- [ ] Load, failure-recovery and end-to-end tests.
- [ ] Backup/restore and upgrade tests.
- [ ] Production deployment guide, operations runbook and user guide.
- [ ] Release only after real environment verification.

## Completion rule
A feature is complete only when code, tests, documentation and required runtime verification exist. A workflow JSON file is not proof that the workflow is imported or active. A telephony design is not proof that a call works. Report implemented, tested, deployed and pending states separately.
