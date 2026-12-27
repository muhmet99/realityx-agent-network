# Worker lease contract

## Purpose and non-goal

This API gives a trusted internal worker (eventually an n8n dispatch workflow) an exclusive, time-bounded lease on one approved queued run. A lease is a reservation, not permission to execute arbitrary code and not proof that any step has run. The current API does not dispatch n8n workflows or update step results.

## Configuration and trust boundary

Set a high-entropy secret in the API process environment as REALITYX_WORKER_TOKEN. The worker must send it as X-Realityx-Worker-Token. If the setting is absent, worker endpoints return 503; an incorrect token returns 403. Never put this secret in workflow exports, source control, browser code, logs or run inputs. Keep the API loopback-only until full user authentication and network security are implemented. The worker token is a shared service credential, not per-user authorization.

## Claim

POST /v1/automation/runs/worker/claim

Request:
{"worker_id":"n8n-local","lease_seconds":120}

worker_id is 1–120 characters. lease_seconds is bounded to 30–900. The API serializes claimers with SQLite BEGIN IMMEDIATE, selects only a queued run with no pending or rejected approvals, changes its state to leased, and returns a one-time random lease token. Only the SHA-256 digest is stored. If no eligible work exists, the response is {"claimed":false,"run":null}.

The one-time token is returned only by the claim response. Public run detail responses never include the token or its stored digest. Keep the token in the worker's secret runtime state; do not persist it in workflow definitions.

## Heartbeat

POST /v1/automation/runs/{run_id}/heartbeat

The request contains worker_id, lease_token and lease_seconds. The API checks the service credential, worker identity, token digest and current lease expiry before extending the lease. Heartbeat returns 409 when the lease has expired or is not owned by that worker, and 403 for an invalid lease token. The worker must stop work if renewal fails.

## Expiry and recovery

Expired leases are deliberately not returned to the queue automatically. An interrupted worker may already have performed a side effect before losing connectivity; automatic requeue could duplicate that side effect. Until action idempotency, checkpointing and an operator-reviewed recovery protocol exist, expired work requires explicit manual recovery. No lease endpoint resumes or replays a run.

## Current limitations

- The API has no general user authentication or RBAC; worker token protects only these internal worker endpoints.
- The worker lease does not authorize any tool by itself. A future executor must re-check agent allowlists, scenario approvals, budgets and action-level idempotency immediately before each side effect.
- There is no n8n webhook dispatch or automatic lease recovery yet.
- SQLite transactions provide single-database serialization for this single-device phase; this is not a distributed multi-host queue.


## Step status reporting (metadata only)

POST /v1/automation/runs/{run_id}/steps/{step_id}/report

The authenticated request includes worker_id, lease_token and status. Status
transitions are pending → running → succeeded or failed. The API checks that
the lease is still valid, verifies that dependencies have succeeded before a
step starts, and limits each JSON output object to 32 KiB. Repeated start or
same terminal reports are idempotent. A failed step marks the run failed and
blocks remaining pending steps; automatic retries are not enabled.

This endpoint records worker-reported state only. It does not execute a step,
verify the truth of a worker's output, or grant permission to invoke a tool.


## Cooperative cancellation

A user cancellation request against a leased/running run sets cancel_requested_at
and appends run.cancel_requested; it does not pretend an in-flight side effect
has been rolled back. The next heartbeat returns cancel_requested=true. The
worker must stop scheduling new steps, safely stop or finish any active step,
report its final state, then call
POST /v1/automation/runs/{run_id}/cancel-ack with worker_id and lease_token.
Acknowledgement is rejected while any step is still marked running. On
acknowledgement, pending steps are marked cancelled, the run becomes cancelled
and the lease hash is cleared. If the worker disappears, the run remains leased
with a cancellation request and requires operator recovery; the API does not
fake a successful cancellation.
