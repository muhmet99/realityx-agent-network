# CEO Multi-Agent Workflow v1

## Purpose
Accept one management problem, dispatch it to nine independent specialist perspectives, and ask the CEO synthesis step to reconcile findings into a decision brief.

## Import
Import `workflows/ceo-multi-agent-v1.json` into n8n. Set `GROQ_API_KEY` and optionally `GROQ_MODEL` in the n8n runtime environment. Keep the workflow inactive until manually tested.

## Request
POST to `/webhook/management/ceo`:

```json
{"message":"فروش سه ماه اخیر کاهش یافته؛ علت‌ها و برنامه ۳۰ روزه پیشنهادی را تحلیل کن."}
```

## Behavior
- Nine specialist tasks run through the configured Groq chat-completions model.
- Their reports are consolidated and sent to a final CEO synthesis call.
- Response includes specialist reports, the final decision brief and an approval-required flag.
- No external actions, payments or irreversible operations are executed.

## Important
This is an analytical orchestration prototype. It does not yet persist runs or reports to PostgreSQL, and it has not been runtime-tested in an n8n instance. Verify provider rate limits and execution duration before production use.
