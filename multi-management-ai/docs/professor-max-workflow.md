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
  "course_key": "management-foundations-fa",
  "lesson_number": 1,
  "action": "lesson",
  "message": "درس را شروع کن و بعد از آموزش از من سؤال بپرس."
}
```

The workflow:
1. Validates the conversation and lesson number.
2. Loads the selected lesson from the 24-lesson PostgreSQL curriculum.
3. Adds the lesson objectives, source content, exercise and rubric to the Professor Max prompt.
4. Persists the learner message.
5. Calls the configured Groq model.
6. Persists the assistant answer and lesson metadata.
7. Returns the answer and lesson reference.

Use `action=evaluate` when submitting an answer for assessment. The backend exposes `POST /v1/learning/attempts` for storing an evaluated score and updating progress, but automatic extraction and submission of that score from the AI response is not yet wired into this workflow.

## Current limitations
- Conversation messages are persisted by this workflow.
- Responses are grounded in the saved 24-lesson curriculum.
- Assessment and progress persistence endpoints exist, but automatic score extraction and saving remain to be connected.
- Authentication is currently a shared internal bearer token; production multi-user authentication and role-based authorization remain future work.
- No live n8n execution has been claimed. Import and runtime testing require an n8n instance.
