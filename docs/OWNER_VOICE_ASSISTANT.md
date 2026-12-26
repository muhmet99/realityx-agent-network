# MAHDYAR owner-only phone assistant

## Intended behavior
- The owner calls a dedicated telephone number using the phone's normal dialer.
- The mobile app does not need to be open or installed on the calling phone.
- Staff accounts do not use this telephone entry point.
- Incoming calls are accepted only when the SIP `From` number exactly matches `VOICE_OWNER_ALLOWLIST`.
- Caller ID can be spoofed. Allowlisting is only a first gate, not strong identity proof.
- Financial, staff, branch, announcement, and other administrative tools are deliberately NOT exposed by the current voice gateway. A separate spoken/PIN verification flow, authorization checks, confirmation prompts, and audit records must be completed before those tools are enabled.

## Current implementation status
The backend has an inbound OpenAI GPT-Live webhook at `POST /webhooks/openai/voice`. It verifies the webhook signature and timestamp, deduplicates deliveries in the database, checks the owner caller allowlist, rejects other callers, and accepts an allowed call with Persian instructions.

This is an integration scaffold, not an activated public phone service. No phone number is assigned, no SIP trunk is connected, and no live call has been tested. The initial voice session is conversational only; it must not claim to read live MAHDYAR data or execute administrative actions.

## Required hosting secrets
Set these in the backend host's Secret Manager, never in Git:
- `OPENAI_API_KEY`: server-side API key for the project with GPT-Live SIP enabled.
- `OPENAI_WEBHOOK_SECRET`: signing secret for the OpenAI webhook subscribed to `live.transport.incoming`.
- `VOICE_OWNER_ALLOWLIST`: comma-separated exact E.164 number(s) belonging to the owner, e.g. `+98912...`.
- Optional `OPENAI_LIVE_MODEL` (defaults to `gpt-live-1.1`) and `OPENAI_LIVE_VOICE` (defaults to `marin`).

## Phone provider and routing
Purchase or assign an inbound DID/SIP number from a provider that explicitly supports the required Iranian inbound route and can route SIP over TLS with SRTP media to OpenAI's SIP endpoint. Configure the provider's SIP destination as:

`sip:PROJECT_ID@sip.api.openai.com;transport=tls`

Use `sip:PROJECT_ID@sip-eu.api.openai.com;transport=tls` if the project is configured for European data residency and the provider supports that route. The provider must confirm SIP TLS signaling and SRTP media compatibility; a provider's claim of outbound calls to Iran does not prove that it can supply an inbound Iranian number.

Create an OpenAI project webhook subscribed to `live.transport.incoming` and point it to the deployed HTTPS endpoint `https://YOUR_API_HOST/webhooks/openai/voice`. Preserve the raw request body and the three webhook signature headers.

## Go-live checklist
1. Choose an Iranian DID or an existing SIP/PBX number with inbound routing.
2. Confirm TLS/SRTP compatibility and the provider's terms/number ownership requirements.
3. Deploy the backend over HTTPS and set the secrets above in the host's secret manager.
4. Configure the OpenAI webhook and provider SIP trunk.
5. Test from the owner's actual phone; test rejection from a non-allowlisted phone.
6. Implement and test a second authentication factor before connecting private branch/financial data or any mutating tools.
7. Implement one audited voice tool at a time, with explicit spoken confirmation for sensitive actions.
