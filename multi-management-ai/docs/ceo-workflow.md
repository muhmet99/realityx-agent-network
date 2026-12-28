# CEO Multi-Agent Workflow v1

## Purpose
Accept one management problem, persist it as a CEO task, dispatch it to nine independent specialist perspectives, and ask the CEO synthesis step to reconcile findings into a decision brief.

## Import
Import `workflows/ceo-multi-agent-v1.json` into n8n. Set `GROQ_API_KEY`, `GROQ_MODEL`, `BACKEND_URL`, and `INTERNAL_API_TOKEN` in the n8n runtime environment. Keep the workflow inactive until manually tested.

## Request
POST to `/webhook/management/ceo`:

```json
{"message":"فروش سه ماه اخیر کاهش یافته؛ علت‌ها و برنامه ۳۰ روزه پیشنهادی را تحلیل کن."}
```

## Behavior
1. Creates a management-analysis task in the backend.
2. Runs nine specialist perspectives: strategy, operations, finance, HR, sales/marketing, PMO, BI, risk/security and executive assistant.
3. Consolidates the reports and sends them to the CEO synthesis step.
4. Stores the final decision brief and specialist reports in the CEO task result.
5. Returns the brief and persisted task ID.

## Approval boundary
The response and stored result mark `requires_human_approval=true`. The workflow is analytical only: it does not send external communications, move money, change production systems or perform irreversible actions.

## Current limitations
- The workflow persists one parent CEO task and its final reports. Individual specialist runs are not yet stored as child tasks.
- The workflow has not been runtime-tested in a live n8n instance.
- Verify provider rate limits and execution duration before production use.
