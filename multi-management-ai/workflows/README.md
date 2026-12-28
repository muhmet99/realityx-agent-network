# n8n Workflow Catalog

| File | Purpose | Trigger |
|---|---|---|
| `professor-max-v1.json` | Load a curriculum lesson, call Professor Max, persist both sides of the conversation | `POST /webhook/professor-max/chat` |
| `ceo-multi-agent-v1.json` | Persist a CEO task, run nine specialist analyses, synthesize and save the final brief | `POST /webhook/management/ceo` |
| `global-error-handler-v1.json` | Sanitize workflow error metadata and write it to the audit log | Error Trigger |

## Shared runtime variables

- `GROQ_API_KEY`
- `GROQ_MODEL` (default: `qwen/qwen3.8-27b`)
- `BACKEND_URL` (Docker internal URL: `http://backend:8000`)
- `INTERNAL_API_TOKEN`

## Import and activate

1. Start PostgreSQL and backend; verify backend health.
2. Start n8n and import all three JSON files.
3. Configure the global error handler as the Error Workflow in the settings of the other workflows.
4. Create a learner and conversation through the backend API before calling Professor Max.
5. Test each webhook with synthetic data.
6. Activate only after confirming API connectivity, model access, message/task persistence and error logging.

All workflows are stored inactive in the repository. Importing JSON does not activate a workflow automatically.
