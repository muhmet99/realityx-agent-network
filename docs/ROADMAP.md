# REALITYX implementation roadmap

## Milestone 0 — Local foundation (current branch)
- [x] Isolated development branch, separate from MAHDYAR.
- [x] Docker Compose for n8n + PostgreSQL + API.
- [x] Local scenario/session API and SQLite persistence.
- [x] Responsive Persian-first starter web interface.
- [x] Importable n8n simulation-intake workflow.
- [x] Optional Ollama local-model profile.
- [x] Voice/telephony and marketplace contracts documented.
- [ ] Run Docker Compose and smoke tests on the user's machine.

## Milestone 1 — Real simulation loop
- [ ] Import and activate workflow.
- [ ] Robust orchestrator, memory and role-specific agents.
- [ ] Transcript, scoring rubric and post-session report.
- [ ] Local model selection and health diagnostics.
- [ ] Automated tests and auth hardening.

## Milestone 2 — Streaming voice
- [ ] Benchmark Persian-capable local STT/TTS.
- [ ] WebRTC streaming and interruption/barge-in.
- [ ] Recording consent and retention controls.
- [ ] Mobile browser and Android voice testing.

## Milestone 3 — Phone calling (mandatory)
- [ ] Local Asterisk/FreeSWITCH PBX for SIP extension calls.
- [ ] SIP/media adapter connected to same orchestrator.
- [ ] Test local inbound/outbound SIP calls without DID.
- [ ] Optional SIP trunk or GSM gateway for normal mobile/landline calling.
- [ ] Test PSTN calls with actual provider route.

## Milestone 4 — Agent ecosystem
- [ ] Package schema, validation, versioning and permissions.
- [ ] Admin agent registry and one-click installation.
- [ ] Creator submissions, review queue and marketplace UI.
- [ ] Free/paid/subscription entitlements and payment integration.
- [ ] Audit logs, sandboxing and rollback.

## Milestone 5 — Android client and release
- [ ] Android client against stable API.
- [ ] Account/security model and backup/restore.
- [ ] End-to-end tests, accessibility and performance.
- [ ] Signed release build and installation verification.
