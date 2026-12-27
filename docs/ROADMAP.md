# REALITYX implementation roadmap — Android-hosted track

The target is a prompt-driven general-purpose automation platform hosted initially on the user's Android phone. The existing conversation-simulation feature remains a sample module, not the platform's fixed scope.

## Current verified baseline
- [x] Independent development branch: realityx/n8n-local-first.
- [x] Docker Compose scaffold for a future supported Linux host.
- [x] FastAPI simulation/session API with SQLite persistence.
- [x] Starter Persian web interface.
- [x] Two simulation-specific n8n workflow exports.
- [x] General platform architecture and initial product contracts.
- [x] Android phone-host constraints and staged deployment documented.
- [x] Generic versioned scenario-definition API with history, graph validation, export and safe revalidated import.
- [x] Persistence tests for immutable versions and import validation.
- [x] HTTP-level API tests for create, validate, retrieve and import.
- [x] CI validation steps completed successfully for syntax, backend tests, JSON assets and Compose configuration (workflow finalization pending).
- [x] Basic unit tests for scenario graph validation and high-risk approval policy.
- [ ] Termux/PRoot installation verified on the user's device.
- [ ] n8n npm 2.x compatibility verified on ARM64.
- [ ] API ↔ n8n end-to-end execution verified on the phone.
- [x] GitHub Actions validation passed on runtime-control-plane commit 28845ef (19 unit/API tests, Python syntax, JSON assets and Compose config).

## Phase 1 — Architecture and phone-host feasibility
- [x] Define component ownership and request lifecycle.
- [x] Define generic versioned Scenario Specification direction.
- [x] Define agent package lifecycle and n8n integration pattern.
- [x] Document Android/Termux/PRoot deployment boundaries.
- [x] Add read-only Android preflight diagnostic script.
- [ ] Record device ABI, RAM and free storage from the user's phone.
- [ ] Prove Node.js and pinned n8n 2.x installation on exact device.
- [ ] Verify reboot/background survival and resource profile.

## Phase 2 — Phone foundation
- [ ] Prepare Termux and Debian ARM64 PRoot install scripts.
- [ ] Add pinned runtime manifest (Android, Termux, Debian, Node, n8n, Python versions).
- [ ] Add process start/stop/status scripts and rotating logs.
- [ ] Add Termux:Boot integration and recovery after process death.
- [ ] Keep API and n8n loopback-only.
- [ ] Add device backup/export and restore guidance.

## Phase 3 — Application data model
- [x] Add versioned generic scenario definitions and immutable version history.
- [x] Add schema constraints, dependency graph validation and export.
- [x] Enforce human approval for high/critical risk definitions.
- [x] Add durable run, step, approval and append-only audit entities with idempotent creation and pre-execution cancellation (execution adapter remains pending).
- [ ] Add storage adapter: SQLite first, PostgreSQL target later.
- [ ] Add user/project authorization model before enabling remote access.
- [ ] Add health/readiness endpoints and structured logging.
- [x] Add API lifecycle tests for run creation, approval/rejection, idempotency, cancellation and audit immutability.
- [x] Verify agent registry API, admin-token guard, tool allowlist and append-only audit tests in CI (27 tests passed).
- [x] Add authenticated worker claim/lease/heartbeat control plane with atomic SQLite claims and lease-token hashing.
- [ ] Add failure/concurrency integration coverage and explicit lease recovery workflow.

## Phase 4 — n8n orchestration foundation
- [ ] Verify pinned n8n 2.x runtime on ARM64.
- [x] Define fail-closed authenticated worker claim and lease-heartbeat contract.
- [ ] Add authenticated internal webhook contracts.
- [ ] Build generic request-intake and plan-validation workflows.
- [ ] Build reusable dispatch, step execution, approval and report workflows.
- [ ] Add idempotency, bounded retries, timeouts, cancellation and error routing.
- [ ] Verify workflows in the running phone-hosted n8n instance.

## Phase 5 — Agent Runtime and registry
- [x] Implement persistent agent registry, ten role templates, bounded budgets, allowlist validation and fail-closed admin mutations.
- [ ] Implement agent manifest package format, signature verification and lifecycle versioning.
- [x] Store declarative tool allowlists and per-agent step/time/model-call budgets (no executor grants yet).
- [ ] Implement scoped credentials and enforce allowlists in the future executor.
- [ ] Implement model gateway and provider health checks.
- [ ] Implement multi-agent task delegation and result aggregation.
- [ ] Add agent versioning, validation, rollback and evaluation.

## Phase 6 — Prompt-driven Scenario Builder
- [ ] Convert free-form requests into structured, versioned scenario specifications.
- [ ] Validate schemas, dependencies, permissions, budgets and acceptance criteria.
- [ ] Ask users only for blocking ambiguities.
- [ ] Generate or select reusable n8n workflows from approved specifications.
- [ ] Add scenario editing, cloning, import and execution preview.
- [ ] Retain existing simulation scenarios as sample templates.

## Phase 7 — Reliable automation and memory
- [ ] Add queue/concurrency controls sized for phone hardware.
- [ ] Add emergency stop, resume/replay and operator recovery.
- [ ] Recover incomplete runs after Android process death/reboot.
- [ ] Add conversation, project and agent-scoped memory.
- [ ] Benchmark before adding vector search or local model inference.
- [ ] Add run evaluation, cost accounting and audit reports.

## Phase 8 — User experience
- [ ] Replace the starter page with a Persian RTL dashboard.
- [ ] Add assistant, scenario builder, agent registry, runs, approvals and reports.
- [ ] Add connection/model settings without exposing secrets.
- [ ] Add guided explanations so users do not need to operate n8n directly.

## Phase 9 — Voice and telephony
- [ ] Benchmark Persian STT/TTS options on target hardware.
- [ ] Implement streaming voice sessions and barge-in.
- [ ] Evaluate Android-native voice capture/output and local SIP options.
- [ ] Only add PBX/SIP server after resource and Android networking tests.
- [ ] Add optional carrier/SIP trunk or GSM gateway for public phone networks.
- [ ] Add caller authentication, consent, call logs and cost controls.

## Phase 10 — Agent marketplace
- [ ] Implement signed/versioned package format and compatibility checks.
- [ ] Add review, install, update, rollback and uninstall flows.
- [ ] Add sandboxing, permission disclosure and security scanning.
- [ ] Do not treat PRoot as a strong sandbox.
- [ ] Add discovery/rating UI; payment remains disabled until separately approved.

## Phase 11 — Android application
- [ ] Stabilize API contracts and authentication first.
- [ ] Build Android chat, scenario, run status, notifications and approvals.
- [ ] Integrate voice features and supported call flows.
- [ ] Verify background execution and battery/platform constraints.

## Phase 12 — Release readiness
- [ ] Security review and threat model.
- [ ] Load, failure-recovery and end-to-end tests on the phone.
- [ ] Reboot, screen-off, thermal and sustained-load tests.
- [ ] Backup/restore and upgrade tests.
- [ ] Document fallback and migration to a supported Linux host.
- [ ] Release only after real environment verification.

## Completion rule
A feature is complete only when code, tests, documentation and required runtime verification exist. A workflow JSON file is not proof that the workflow is imported or active. A shell install is not proof of reliable background hosting. A telephony design is not proof that a call works. Report implemented, tested, deployed and pending states separately.
