# Global n8n error handler

Import `workflows/global-error-handler-v1.json` into n8n. In each production workflow's settings, select this workflow as its **Error Workflow**.

When another workflow fails, this handler captures a limited, sanitized set of details (workflow name/id, execution id/url, last executed node, error message/name, timestamp) and sends it to the protected backend audit endpoint `POST /v1/audit-events`.

It deliberately does not forward the full execution payload, which may contain user messages, credentials, or personal data.

The handler requires the same runtime variables as the other workflows: `BACKEND_URL` and `INTERNAL_API_TOKEN`. It must be tested with a deliberately failing non-production workflow before use.
