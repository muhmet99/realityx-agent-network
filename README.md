# REALITYX — Multi-Agent AI Assistant

Android-first Persian multi-agent assistant. The initial repository contains an Android client shell and a FastAPI backend contract.

## Repository layout
- `app/`: Android app (Kotlin + Jetpack Compose)
- `backend/`: FastAPI service and Dockerfile
- `.github/workflows/android-build.yml`: builds a debug APK on pushes and pull requests
- `PROJECT_PLAN.md`: product roadmap and architecture principles

## Build the Android app
Requirements: JDK 17, Android SDK (platform 35), and Gradle 8.9.
```bash
gradle assembleDebug
```
APK output: `app/build/outputs/apk/debug/app-debug.apk`.

GitHub Actions also builds the APK and publishes it as an artifact named `realityx-debug-apk`.

## Run the API locally
```bash
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --host 0.0.0.0 --port 8000
```
Health check: `GET /health`  
Chat contract: `POST /v1/chat`

## Current limitations
The chat endpoint is currently a stub; it does not call an LLM yet. The Android chat UI is not connected to the API yet. Voice, phone-number calling, authentication, persistent conversations, and production secrets configuration remain future milestones. Never commit real API keys or telephony credentials.
