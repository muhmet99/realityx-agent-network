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
7. For `action=evaluate`, requires a JSON evaluation with `score`, `feedback`, `strengths`, and `improvements`.
8. Resolves the learner from the conversation owner, stores the attempt in `learning_attempts`, updates `learning_progress`, and returns the saved progress.
9. For `action=lesson`, returns the teaching response without creating an assessment record.

Use `action=evaluate` when submitting an answer for assessment. The workflow now requests structured JSON from Groq, validates the score and feedback, then posts the attempt to `POST /v1/learning/attempts` using `conversation_id`. The backend resolves the learner from the conversation record, so callers cannot accidentally assign an evaluation to a different learner. A score of 70 or higher advances the current lesson; a lower score keeps the learner on that lesson.

## Current limitations
- Conversation messages are persisted by this workflow.
- Responses are grounded in the saved 24-lesson curriculum.
- The evaluation path is implemented in the workflow JSON and covered by repository contract checks, but it has not yet been imported or runtime-tested in n8n.
- Authentication is currently a shared internal bearer token; production multi-user authentication and role-based authorization remain future work.
- No live n8n execution has been claimed. Import and runtime testing require an n8n instance.
