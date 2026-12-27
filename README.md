# REALITYX — Local-first AI Simulation Platform

REALITYX is an independent, multilingual simulation platform for practicing realistic meetings, public speaking, negotiations, interviews, difficult conversations, and crisis scenarios.

**This repository is separate from MAHDYAR. No MAHDYAR modules or business data belong here.**

## First milestone
- n8n is the workflow/orchestration layer; the browser client routes session creation and conversation turns through n8n webhooks.
- FastAPI provides the application API and scenario/session registry.
- PostgreSQL stores n8n state; the application starts with a local SQLite store.
- A responsive Persian-first web UI is included.
- Browser speech input/output is an optional local convenience, not a substitute for real-time telephony.
- Optional Ollama profile enables local model inference without a paid API key.
- Phone-call integration is mandatory and designed as a separate telephony adapter.

## Run locally
1. Copy `.env.example` to `.env` and replace the placeholder database password and encryption key with strong random values.
2. Run `docker compose up --build -d`.
3. Open http://localhost:5678, complete the n8n owner setup, and open http://localhost:8000 for REALITYX.
4. Import both `n8n/workflows/realityx-simulation-intake.json` and `n8n/workflows/realityx-simulation-turn.json` into n8n, then activate both workflows.
5. For local LLM inference, start `docker compose --profile local-ai up -d ollama`, then pull the configured model inside the Ollama container. Model size and speed depend on device RAM/CPU/GPU.

All service ports bind to loopback by default. Do not expose n8n, the API, or a PBX publicly without TLS, authentication, firewall rules, and a reviewed security configuration.

## Current status
This is an initial working scaffold, not a finished production product. The local deployment files, scenario/session API, starter UI, and two importable n8n workflows are committed. The UI's conversation loop requires both n8n workflows to be imported and active. The Ollama model must be downloaded separately. Streaming voice, real PBX/SIP calls, full multi-agent orchestration, Android, and marketplace payments remain planned work; see `docs/ROADMAP.md`.

## Product requirements
- Web + Android client path; speech-first interaction.
- High-realism, multilingual scenarios and live interruption/barge-in.
- Add-on agent registry and marketplace for free, paid, and creator-published agents.
- Phone access is mandatory: local extension-to-extension calling can work without a public number; calls to/from ordinary mobile/landline networks require a SIP trunk, carrier route, or GSM gateway. A virtual number is one possible route, not a requirement for a private local PBX.

## Repository layout
- `backend/`: API, local scenario/session store.
- `web/`: responsive browser client.
- `n8n/workflows/`: importable n8n workflows.
- `docs/`: architecture, telephony, marketplace and roadmap.
- `data/`: local runtime data (ignored by Git).
