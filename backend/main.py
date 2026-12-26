import os
from collections import defaultdict, deque
from time import monotonic
from pathlib import Path

import httpx
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from auth import router as auth_router, current_user, initialize_auth, User, get_db
from agent_hub import router as agent_hub_router, AgentRecord, seed_builtin_agents, get_enabled_agent
from daily_ayah import router as daily_ayah_router
from business import router as business_router
from purchasing import router as purchasing_router
from equipment import router as equipment_router
from cash_sessions import router as cash_sessions_router
from communications import router as communications_router
from attendance import router as attendance_router
from voice_gateway import router as voice_router

app = FastAPI(title="MAHDYAR API", version="0.5.0")
app.include_router(auth_router)
app.include_router(agent_hub_router)
app.include_router(daily_ayah_router)
app.include_router(business_router)
app.include_router(purchasing_router)
app.include_router(equipment_router)
app.include_router(cash_sessions_router)
app.include_router(communications_router)
app.include_router(attendance_router)
app.include_router(voice_router)

_rate_events: dict[str, deque[float]] = defaultdict(deque)
RATE_LIMIT = int(os.getenv("RATE_LIMIT_PER_MINUTE", "30"))

@app.on_event("startup")
def startup():
    initialize_auth()
    with SessionLocalForStartup() as db:
        seed_builtin_agents(db)

# Keep startup session construction local to avoid exposing a global DB session.
from auth import SessionLocal as SessionLocalForStartup

@app.middleware("http")
async def protect_api(request: Request, call_next):
    if request.url.path.startswith("/v1/"):
        client_ip = request.client.host if request.client else "unknown"
        now = monotonic()
        events = _rate_events[client_ip]
        while events and now - events[0] >= 60:
            events.popleft()
        if len(events) >= RATE_LIMIT:
            from fastapi.responses import JSONResponse
            return JSONResponse(status_code=429, content={"detail": "تعداد درخواست‌ها زیاد است؛ کمی بعد دوباره تلاش کنید."})
        events.append(now)
    return await call_next(request)

class AgentDefinition(BaseModel):
    id: str
    name: str
    description: str

class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=12000)
    agent_id: str = Field(default="general", min_length=1, max_length=64)
    language: str = "fa"

class ChatResponse(BaseModel):
    reply: str
    agent_id: str
    status: str

@app.get("/health")
async def health():
    return {"status": "ok", "service": "mahdyar-api", "llm_configured": bool(os.getenv("LLM_API_KEY"))}

@app.get("/owner/agent-hub", include_in_schema=False)
async def owner_agent_hub():
    return FileResponse(Path(__file__).with_name("agent_hub.html"), media_type="text/html")

@app.get("/owner/users", include_in_schema=False)
async def owner_users():
    return FileResponse(Path(__file__).with_name("users.html"), media_type="text/html")

@app.get("/v1/agents")
async def list_agents(user: User = Depends(current_user), db: Session = Depends(get_db)):
    agents = db.scalars(select(AgentRecord).where(AgentRecord.enabled.is_(True)).order_by(AgentRecord.name)).all()
    return {"agents": [AgentDefinition(id=a.id, name=a.name, description=a.description) for a in agents]}

@app.post("/v1/chat", response_model=ChatResponse)
async def chat(payload: ChatRequest, user: User = Depends(current_user), db: Session = Depends(get_db)):
    agent = get_enabled_agent(db, payload.agent_id)
    if agent is None:
        raise HTTPException(status_code=404, detail="ایجنت انتخاب‌شده وجود ندارد یا غیرفعال است.")
    api_key = os.getenv("LLM_API_KEY")
    if not api_key:
        raise HTTPException(status_code=503, detail="موتور هوش مصنوعی هنوز پیکربندی نشده است.")
    base_url = os.getenv("LLM_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    model = agent.model or os.getenv("LLM_MODEL", "gpt-4o-mini")
    system_prompt = agent.system_prompt + " پاسخ را فارسی ارائه کن."
    request_body = {"model": model, "messages": [
        {"role": "system", "content": system_prompt}, {"role": "user", "content": payload.message}],
        "temperature": 0.4}
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(45.0, connect=10.0)) as client:
            response = await client.post(f"{base_url}/chat/completions", json=request_body,
                                         headers={"Authorization": f"Bearer {api_key}"})
            response.raise_for_status()
            reply = response.json()["choices"][0]["message"]["content"]
            if not isinstance(reply, str) or not reply.strip():
                raise ValueError("Empty model response")
    except httpx.TimeoutException:
        raise HTTPException(status_code=504, detail="زمان پاسخ موتور هوش مصنوعی تمام شد.")
    except httpx.HTTPStatusError as exc:
        raise HTTPException(status_code=502, detail=f"خطای موتور هوش مصنوعی ({exc.response.status_code}).")
    except (httpx.HTTPError, KeyError, IndexError, ValueError):
        raise HTTPException(status_code=502, detail="پاسخ معتبر از موتور هوش مصنوعی دریافت نشد.")
    return ChatResponse(reply=reply.strip(), agent_id=payload.agent_id, status="ok")
