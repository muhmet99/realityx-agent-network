# Agent registry

## Purpose

The registry replaces the former hard-coded API response with persistent,
extensible agent records. It starts with ten Persian role templates covering
coordination, scenario analysis, workflow architecture, research, software,
data, security, quality, voice/telephony and reporting.

Templates are descriptive starting points, not autonomous workers. A template
has status `template`, an empty tool allowlist and cannot be activated directly.
Create a configured agent record before requesting activation.

## API

- `GET /v1/agents` — list templates and configured agents.
- `GET /v1/agents/{agent_id}` — read one record.
- `POST /v1/agents` — create a draft agent.
- `PUT /v1/agents/{agent_id}/status` — explicitly activate or disable a draft/configured agent.

Mutating routes require `X-Realityx-Admin-Token` matching the server-side
`REALITYX_ADMIN_TOKEN`. If the server secret is absent, mutations fail closed
with HTTP 503. Invalid credentials receive HTTP 403. Never put this token in
source control, browser code, workflow exports or chat messages.

## Permission model

Each agent stores a bounded step count, timeout, model-call budget, a declared
tool allowlist and an external-action approval flag. Tool IDs are validated
against a finite registry. Unknown IDs (including arbitrary shell execution)
are rejected. New capabilities require a code-reviewed addition to that
registry and a separately reviewed executor adapter.

The allowlist is declarative only. The API returns `execution_ready: false`
for every record because there is no agent executor or tool adapter yet.
Activating a registry record does not dispatch work, execute code, call a
network endpoint or authorize a side effect.

## Current limitations

- Authentication is a single shared administrative secret, not user accounts,
  roles or per-project authorization.
- The API must remain loopback-only until full authentication and authorization
  are implemented.
- No agent package installation, marketplace, sandbox or runtime isolation is
  provided. Android PRoot is not a security sandbox.
- Agent assignment into scenario steps and actual multi-agent delegation remain
  pending.
