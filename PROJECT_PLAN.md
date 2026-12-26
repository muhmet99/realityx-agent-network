# REALITYX — Android Multi-Agent Assistant

## Product direction
- Android-first client with Persian (fa) as the initial language.
- Both interaction modes: text/chat and voice.
- Cloud-hosted orchestration so additional specialist agents can be registered later.
- Initial release focuses on a reliable chat client, agent routing contract, and secure backend integration points.

## MVP milestones
1. Repository and Android project foundation.
2. Android UI: chat, agent selector, settings, connection state.
3. Backend API contract and multi-agent orchestration service.
4. Voice input/output integration behind provider interfaces.
5. Authentication, secrets management, logging, and error handling.
6. CI build, APK artifact, and installation guide.

## Architecture principles
- Keep Android UI, domain logic, and network/data layers separate.
- Keep agent capabilities modular; adding an agent must not require rewriting the client.
- Never commit API keys, phone credentials, or other secrets.
- Treat telephony as a separately configured integration; phone-number calling depends on a supported provider and regional availability.

## Current status
Planning baseline added. Implementation and build verification are still pending.