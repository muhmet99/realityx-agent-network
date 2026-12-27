# REALITYX — Prompt-driven Automation Platform

REALITYX is an independent, extensible automation platform. Users describe an outcome in natural language; REALITYX turns the request into a versioned plan, selects permitted agents and tools, orchestrates work through n8n, applies approval and safety controls, and reports verified results.

**This repository is separate from MAHDYAR. No MAHDYAR modules or business data belong here.**

## Product direction
- General-purpose prompt-driven scenario builder; the platform is not limited to a fixed catalogue.
- n8n as the orchestration and integration engine.
- FastAPI application API and agent runtime boundaries.
- PostgreSQL as the durable application data store; vector memory is an optional permission-filtered extension.
- Provider-neutral model gateway with local Ollama support and optional remote providers.
- Persian-first web interface and a later Android client.
- Voice and telephony are mandatory product capabilities; local SIP and public telephone network routing are distinct deployment stages.
- Agent registry and marketplace architecture with review and permission controls.

## Current implementation status

This branch is an early scaffold, not a production-ready platform:
- FastAPI currently provides a simulation/session API backed by SQLite.
- The current web UI is a starter simulation interface.
- Two n8n workflow exports handle simulation intake and turns; they are inactive until imported and activated in a running n8n instance.
- Ollama is optional; its model must be downloaded separately.
- Generic prompt-driven scenario planning, independent multi-agent runtime, production authentication, application PostgreSQL schema, persistent memory, real PBX/SIP calls, marketplace installation and Android are not yet implemented.

The existing simulation feature will be preserved as an example domain module while the core is generalized.

## Run locally
1. Copy .env.example to .env and replace placeholder secrets with strong random values.
2. Run: docker compose up --build -d
3. Open http://localhost:5678 and complete n8n owner setup.
4. Open http://localhost:8000 for the starter REALITYX interface.
5. To test the current simulation loop, import and activate both JSON workflows in n8n/workflows/.
6. For local inference, start the local-ai Compose profile and pull the configured model.

All service ports bind to loopback by default. Do not expose n8n, API or PBX publicly without TLS, authentication, firewall rules and a reviewed security configuration.

## Architecture and roadmap
- Platform architecture: docs/ARCHITECTURE.md
- Implementation roadmap: docs/ROADMAP.md
- Local setup: docs/LOCAL_SETUP.md
- Voice and telephony: docs/VOICE_AND_TELEPHONY.md
- Agent registry and marketplace: docs/AGENT_MARKETPLACE.md

## Runtime boundaries
Repository files and workflow exports are not evidence of deployment. Do not consider a feature complete until the relevant service has been run and tested. Docker Compose is intended for a supported PC/server; Android/Termux is not assumed to host the full stack.
