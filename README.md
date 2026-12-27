# REALITYX — Local-first AI Simulation Platform

REALITYX is an independent, multilingual simulation platform for practicing realistic meetings, public speaking, negotiations, interviews, difficult conversations, and crisis scenarios.

**This repository is separate from MAHDYAR. No MAHDYAR modules or business data belong here.**

## First milestone
- n8n is the workflow/orchestration layer.
- FastAPI provides the application API and scenario/session registry.
- PostgreSQL stores n8n's own state; the application starts with a local SQLite store.
- A responsive Persian-first web UI is included.
- Browser speech input/output is an optional local convenience, not a substitute for real-time telephony.
- Optional Ollama profile enables local model inference without a paid API key.
- Phone-call integration is a required product capability and is being designed as a separate telephony adapter.

## Run locally
1. Copy `.env.example` to `.env` and set strong unique secrets.
2. Run `docker compose up --build -d`.
3. Open the web app at http://localhost:8000 and n8n at http://localhost:5678.
4. Import `n8n/workflows/realityx-simulation-intake.json` into n8n.
5. For local LLM inference, start the optional Ollama profile: `docker compose --profile local-ai up -d ollama`, then pull a model inside the Ollama container (model size depends on hardware).

Ports are bound to loopback by default. Do not expose n8n or the API publicly without TLS, authentication, and a reviewed security configuration.

## Current status
This is the initial scaffold, not a finished production product. The workflow intake, scenario/session API, starter UI, and local deployment files are the first deliverable. Real-time streaming voice, robust multi-agent orchestration, marketplace payments, and PSTN phone calls remain planned work; see `docs/`.

## Product requirements
- Web + Android client path; speech-first interaction.
- High-realism, multilingual scenarios and live interruption/barge-in.
- Add-on agent registry and marketplace for free, paid, and creator-published agents.
- Phone access is mandatory: local extension-to-extension calling can work without a public number; calls to/from ordinary mobile/landline networks require a SIP trunk, carrier route, or GSM gateway. A virtual number is not inherently required for a private local PBX, but external PSTN reachability needs a provider route.

## Repository layout
- `backend/`: API, local scenario/session store.
- `web/`: responsive browser client.
- `n8n/workflows/`: importable n8n workflows.
- `docs/`: architecture, telephony, marketplace and roadmap.
- `data/`: local runtime data (ignored by Git).
