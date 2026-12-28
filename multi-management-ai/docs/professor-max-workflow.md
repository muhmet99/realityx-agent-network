# PROFESSOR MAX - Workflow v1

## Import and configuration
1. Import `workflows/professor-max-v1.json` into n8n.
2. Configure `GROQ_API_KEY`, `GROQ_MODEL`, `BACKEND_URL`, and `INTERNAL_API_TOKEN` in the n8n runtime environment.
3. In Docker Compose, `BACKEND_URL` is set to the internal service address `http://backend:8000`.
4. Ensure the backend API and PostgreSQL are healthy before activating this workflow.
5. Keep the workflow inactive until manually tested with non-sensitive sample data.

## Bootstrap a learner conversation
First create a learner using the protected backend API:

```http
POST /v1/users
Authorization: Bearer YOUR_INTERNAL_API_TOKEN
Content-Type: application/json

{"display_name":"Demo Learner","email":"learner@example.invalid","role":"student"}
```

Use the returned user UUID to create a conversation:

```http
POST /v1/conversations
Authorization: Bearer YOUR_INTERNAL_API_TOKEN
Content-Type: application/json

{"user_id":"RETURNED_USER_UUID","agent_key":"professor_max","title":"مسیر یادگیری مدیریت"}
```

## Chat request
POST to `/webhook/professor-max/chat`:

```json
{
  "conversation_id": "RETURNED_CONVERSATION_UUID",
  "action": "lesson",
  "message": "مدیریت چیست؟ از پایه آموزش بده."
}
```

The workflow validates the conversation UUID, stores the learner message, calls Groq, stores the assistant answer, and returns the answer with the conversation ID.

## Current limitations
- Conversation messages are persisted by this workflow.
- Learning lesson scores and course progress are supported by the backend API but are not yet automatically extracted and saved by this workflow.
- Authentication is currently a shared internal bearer token; production multi-user authentication and role-based authorization remain future work.
- No live n8n execution has been claimed. Import and runtime testing require an n8n instance.
