# Automation run control plane

## Scope

The run API is a durable control plane, not an execution engine. It records an
approved intent and its lifecycle so that a later n8n/agent executor can consume
work safely. No arbitrary code, HTTP request, notification, or n8n workflow is
executed by these endpoints.

## Lifecycle

1. A client submits a scenario ID and optional JSON input to
   `POST /v1/automation/runs`.
2. The scenario must exist and its current version must have status
   `validated`, with a successful persisted graph validation result.
3. The run stores the exact scenario version, input, ordered steps, requester,
   timestamps, and a `run.created` audit event.
4. Approval gates are derived from the immutable scenario specification:
   - `every_step`: one approval per step;
   - high/critical risk: one run-level approval;
   - `high_impact`: approval for HTTP, notification, and approval-kind steps;
   - `none`: no approval gate (the scenario schema still forbids this for
     high/critical risk).
5. A rejected approval marks the run rejected. When all approvals pass, the run
   becomes `queued`.
6. A queued run is only a durable record awaiting a future executor. It is not
   evidence that any step has run.

## Endpoints

- `POST /v1/automation/runs` — create a run; optional `Idempotency-Key`
  returns the original run for repeated requests.
- `GET /v1/automation/runs?limit=50` — list recent runs.
- `GET /v1/automation/runs/{run_id}` — read steps, approvals and audit events.
- `POST /v1/automation/runs/{run_id}/approvals/{approval_id}` — approve or
  reject a pending approval.
- `POST /v1/automation/runs/{run_id}/cancel` — cancel immediately before execution, or request cooperative cancellation during a lease.
- `POST /v1/automation/runs/worker/claim` — atomically lease an approved queued run.
- `POST /v1/automation/runs/worker/{run_id}/heartbeat` — renew an active lease.
- `POST /v1/automation/runs/worker/{run_id}/steps/{step_id}/report` — report a lease-owned step state transition.
- `POST /v1/automation/runs/worker/{run_id}/cancel-ack` — acknowledge cooperative cancellation after active steps stop.

## Safety and current limitations

- Audit events are protected by SQLite triggers against UPDATE and DELETE.
- Cancellation before execution is immediate. Cancellation during a worker lease is cooperative: the API flags the request, heartbeat reports it, and the worker must stop active work and acknowledge before the run is marked cancelled.
- The API currently has no user authentication or role-based authorization.
  Keep it bound to loopback and do not expose it to a LAN, reverse proxy, or
  public network. Requester/approver labels are not authenticated identities.
- `queued` does not dispatch work. The worker lease API records state only; a separate executor must enforce tool allowlists, budgets, timeouts, retries, action-level idempotency, and approvals before side effects.
- The SQLite store is intended for the initial single-device phase, not
  multi-user distributed production.
