# REALITYX — Multi-Agent AI Assistant

Android-first Persian multi-agent assistant. The repository includes an Android client, a modular FastAPI API, and a GitHub Actions APK build.

## Architecture
- `app/`: Kotlin + Jetpack Compose Android client.
- `backend/`: FastAPI API, agent registry, and OpenAI-compatible provider adapter.
- `.github/workflows/android-build.yml`: builds and uploads a debug APK artifact.
- `PROJECT_PLAN.md`: roadmap and product principles.

## Android build
Requirements: JDK 17, Android SDK platform 35, Gradle 8.9.
```bash
gradle assembleDebug
```
APK: `app/build/outputs/apk/debug/app-debug.apk`. GitHub Actions publishes `realityx-debug-apk` after a successful build.

In the app, open **تنظیمات** and enter the deployed API HTTPS URL.

## Backend local run
```bash
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --host 0.0.0.0 --port 8000
```
- Health: `GET /health`
- Agent catalog: `GET /v1/agents`
- Chat: `POST /v1/chat`

## Configure an LLM provider
Set these environment variables on the server (not in the Android app and never in Git):
- `LLM_API_KEY`: provider API key.
- `LLM_BASE_URL`: OpenAI-compatible API base URL (default `https://api.openai.com/v1`).
- `LLM_MODEL`: model name (default `gpt-4o-mini`).

The current agent registry contains `general`, `researcher`, and `coder`. New agents can be added in `AGENTS` with their own system instructions. The provider adapter returns a clear 503 until the server key is configured; it never exposes the key to Android.\n\n## API protection\nSet `API_ACCESS_TOKEN` on the hosting provider to require Bearer authentication for `/v1/*`; enter the same token in the Android app's server settings. If it is unset, the API endpoints are unauthenticated, so do not expose them publicly with private workloads. `RATE_LIMIT_PER_MINUTE` controls a basic per-IP in-process limit (default 30). For multi-instance production, replace this in-memory limiter with a shared Redis or gateway rate limiter.

## Current limitations
The app currently supports text chat only. Voice input/output, real telephone-number calling, authentication, rate limiting, persistent conversation history, and production monitoring are not implemented yet. Do not expose the API publicly with sensitive workloads until authentication and rate limiting are added. Never commit real API keys or telephony credentials.
