# PROFESSOR MAX - Workflow v1

## Import
1. Open n8n.
2. Choose **Import from File** and select `workflows/professor-max-v1.json`.
3. Ensure `GROQ_API_KEY` is available to the n8n process and set `GROQ_MODEL` if desired.
4. For this workflow, environment access in nodes must be enabled. The Compose file sets `N8N_BLOCK_ENV_ACCESS_IN_NODE=false`; review the security implications and do not expose the n8n editor publicly without authentication and HTTPS.
5. Activate the workflow only after testing with a non-sensitive sample.

## Request
POST to the webhook path `/webhook/professor-max/chat`:

```json
{
  "user_id": "demo-user",
  "action": "lesson",
  "message": "مدیریت چیست؟ از پایه آموزش بده."
}
```

## Response
Returns `ok`, agent name, user ID, generated Persian answer, provider model and token usage.

## Current limitations
- This first workflow calls Groq and returns an answer.
- It does not yet write messages or grades to PostgreSQL; durable learning progress is a subsequent implementation step.
- No live n8n execution has been claimed. Import and runtime testing require an n8n instance.
- Keep API keys in deployment environment variables, never in exported workflow JSON or Git.
