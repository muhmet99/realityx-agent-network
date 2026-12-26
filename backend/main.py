import os
from collections import defaultdict, deque
from time import monotonic

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from pydantic import BaseModel, Field
from auth import router as auth_router, current_user, initialize_auth, User

app = FastAPI(title="MAHDYAR API", version="0.4.0")
app.include_router(auth_router)

_rate_events: dict[str, deque[float]] = defaultdict(deque)
RATE_LIMIT = int(os.getenv("RATE_LIMIT_PER_MINUTE", "30"))

@app.on_event("startup")
def startup():
    initialize_auth()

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

AGENTS: dict[str, dict[str, str]] = {
    "general": {"name": "دستیار عمومی", "description": "دستیار فارسی برای کارهای عمومی و هماهنگی درخواست‌ها.",
                "system": "تو دستیار عمومی مهدیار هستی. دقیق، مفید و شفاف پاسخ بده. در صورت امکان فارسی پاسخ بده."},
    "researcher": {"name": "پژوهشگر", "description": "تحلیل، تحقیق و جمع‌بندی موضوعات.",
                   "system": "تو ایجنت پژوهشگر مهدیار هستی. ادعاهای نامطمئن را مشخص کن، واقعیت را از فرضیه جدا کن و منبع‌سازی نکن."},
    "coder": {"name": "برنامه‌نویس", "description": "کمک به طراحی، نوشتن و عیب‌یابی نرم‌افزار.",
              "system": "تو ایجنت برنامه‌نویس مهدیار هستی. راه‌حل‌های دقیق، امن و قابل اجرا ارائه بده و محدودیت‌ها را صریح بگو."},
}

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
    return {"status": "ok", "service": "mahd yar-api".replace(" ", ""),
            "llm_configured": bool(os.getenv("LLM_API_KEY"))}

@app.get("/v1/agents")
async def list_agents(user: User = Depends(current_user)):
    return {"agents": [AgentDefinition(id=agent_id, name=item["name"], description=item["description"])
                       for agent_id, item in AGENTS.items()]}

@app.post("/v1/chat", response_model=ChatResponse)
async def chat(payload: ChatRequest, user: User = Depends(current_user)):
    agent = AGENTS.get(payload.agent_id)
    if agent is None:
        raise HTTPException(status_code=404, detail="ایجنت انتخاب‌شده وجود ندارد.")
    api_key = os.getenv("LLM_API_KEY")
    if not api_key:
        raise HTTPException(status_code=503, detail="موتور هوش مصنوعی هنوز پیکربندی نشده است.")
    base_url = os.getenv("LLM_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    model = os.getenv("LLM_MODEL", "gpt-4o-mini")
    system_prompt = agent["system"] + " پاسخ را فارسی ارائه کن."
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
