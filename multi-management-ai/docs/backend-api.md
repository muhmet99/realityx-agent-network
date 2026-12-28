# Backend API v0.1

The FastAPI service provides a small authenticated API for the management dashboard and learning system.

## Configuration

- `DATABASE_URL`: PostgreSQL connection URL.
- `INTERNAL_API_TOKEN`: long random bearer token. Requests must send `Authorization: Bearer <token>`.

Do not commit real credentials. The Compose file supplies these settings from the deployment host's `.env`.

## Routes

| Method | Route | Purpose |
|---|---|---|
| GET | `/health` | Liveness and database connectivity |
| POST | `/v1/users` | Create/update a user |
| POST | `/v1/conversations` | Create an agent conversation |
| POST | `/v1/conversations/{id}/messages` | Append a message |
| GET | `/v1/conversations/{id}/messages` | Read recent messages |
| PUT | `/v1/learning/progress` | Upsert course progress |
| GET | `/v1/learning/courses` | List published courses |
| GET | `/v1/learning/courses/{course_key}/lessons` | Read lesson content and rubric |
| GET | `/v1/learning/progress/{user_id}` | Read learner progress |
| POST | `/v1/learning/attempts` | Save evaluated answer and update progress |
| POST | `/v1/audit-events` | Append a sanitized operational or error event |
| POST | `/v1/tasks` | Queue an agent task |
| GET | `/v1/tasks` | List tasks, optionally by status |
| PATCH | `/v1/tasks/{task_id}` | Update task status and persist result |

All `/v1` routes require bearer authentication. Health is intentionally unauthenticated for container health checks.

## User bootstrap

Create the first owner using the protected user endpoint. Save the returned UUID; subsequent conversation and progress requests use that UUID.

## Example request

```http
POST /v1/users
Authorization: Bearer YOUR_INTERNAL_API_TOKEN
Content-Type: application/json

{"display_name":"Workspace Owner","email":"owner@example.invalid","role":"owner"}
```

## Security notes

- The internal token is a bootstrap/service credential, not a complete multi-user identity system.
- Put the API behind HTTPS and an authenticated reverse proxy before internet exposure.
- Restrict database and n8n editor network access.
- Rotate credentials if exposed.
- Do not use real personal or financial data in demo scenarios.
