from fastapi import FastAPI
from pydantic import BaseModel

app = FastAPI(title="REALITYX API", version="0.1.0")


class ChatRequest(BaseModel):
    message: str
    agent_id: str = "general"
    language: str = "fa"


class ChatResponse(BaseModel):
    reply: str
    agent_id: str
    status: str = "stub"


@app.get("/health")
def health():
    return {"status": "ok", "service": "realityx-api"}


@app.post("/v1/chat", response_model=ChatResponse)
def chat(payload: ChatRequest):
    # Safe placeholder: connect an LLM provider through server-side secrets later.
    return ChatResponse(
        reply="درخواست شما دریافت شد. موتور هوش مصنوعی هنوز پیکربندی نشده است.",
        agent_id=payload.agent_id,
    )
