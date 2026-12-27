# Local installation and first run

## Prerequisites
- Docker Engine + Docker Compose plugin on Linux, macOS, or Windows/WSL2.
- 4 GB RAM minimum for the app stack; local LLM inference needs additional RAM/VRAM depending on the selected model.
- Ports 5678, 8000, and optionally 11434 available on localhost.

## Start the platform
1. Clone the repository and switch to `realityx/n8n-local-first`.
2. Copy `.env.example` to `.env`.
3. Replace `POSTGRES_PASSWORD` and `N8N_ENCRYPTION_KEY` with long random secrets. Never commit `.env`.
4. Run `docker compose up --build -d`.
5. Open n8n at `http://localhost:5678` and complete the initial owner setup.
6. Import both workflow JSON files from `n8n/workflows/`.
7. Activate both workflows: **REALITYX - Simulation Intake** and **REALITYX - Simulation Turn**.
8. Open the REALITYX web client at `http://localhost:8000`.

## Enable local AI
Start Ollama:
```bash
docker compose --profile local-ai up -d ollama
docker compose exec ollama ollama pull qwen2.5:7b
```
The model download may be several gigabytes. Choose a smaller model if memory is limited; then update `OLLAMA_MODEL` in `.env` and restart the API with `docker compose up -d --force-recreate api`.

## Useful commands
```bash
docker compose ps
docker compose logs -f api n8n
docker compose down
```

## Important boundaries
- The current web client is a starter UI. Its create-session and turn requests are routed through n8n webhooks.
- Both workflows must be active or the orchestrated UI returns a clear service error.
- The API has a direct session/turn route for internal workflow calls; the user-facing orchestrated routes call n8n.
- This Compose stack is loopback-only by default. It is not a public deployment.
- Docker Compose is straightforward on a PC/server. Android/Termux does not provide a standard Docker daemon by default; running this whole stack directly on an Android phone needs a separate compatibility decision and may be constrained by device resources.
- No PSTN phone call can be completed yet. Local SIP PBX, media streaming, and external carrier/GSM routing are later required milestones.
