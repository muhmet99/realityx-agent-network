import os
import secrets
from collections import defaultdict, deque
from time import monotonic
from typing import Literal

import httpx
from fastapi import FastAPI, Header, HTTPException, Request
from pydantic import BaseModel, Field

app = FastAPI(title="REALITYX API", version="0.3.0")

# Single-process protection. Use a shared gateway/Redis limiter for multi-instance production.
_rate_events: dict[str, deque[float]] = defaultdict(deque)
RATE_LIMIT = int(os.getenv("RATE_LIMIT_PER_MINUTE", "30"))


@app.middleware("http")
async def protect_api(request: Request, call_next):
    if request.url.path.startswith("/v1/"):
        expected = os.getenv("API_ACCESS_TOKEN", "").strip()
        if expected:
            supplied = request.headers.get("authorization", "")
            token = supplied[7:].strip() if supplied.lower().startswith("bearer ") else ""
            if not token or not secrets.compare_digest(token, expected):
                from fastapi.responses import JSONResponse
                return JSONResponse(status_code=401, content={"detail": "توکن دسترسی معتبر نیست."})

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


# Add new specialist agents here; the API exposes this registry to Android.
AGENTS: dict[str, dict[str, str]] = {
    "general": {
        "name": "دستیار عمومی",
        "description": "دستیار فارسی برای کارهای عمومی و هماهنگی درخواست‌ها.",
        "system": "تو دستیار عمومی REALITYX هستی. دقیق، مفید و شفاف پاسخ بده. در صورت امکان فارسی پاسخ بده.",
    },
    "researcher": {
        "name": "پژوهشگر",
        "description": "تحلیل، تحقیق و جمع‌بندی موضوعات.",
        "system": "تو ایجنت پژوهشگر REALITYX هستی. ادعاهای نامطمئن را مشخص کن، واقعیت را از فرضیه جدا کن و منبع‌سازی نکن.",
    },
    "coder": {
        "name": "برنامه‌نویس",
        "description": "کمک به طراحی، نوشتن و عیب‌یابی نرم‌افزار.",
        "system": "تو ایجنت برنامه‌نویس REALITYX هستی. راه‌حل‌های دقیق، امن و قابل اجرا ارائه بده و محدودیت‌ها را صریح بگو.",
    },
}


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=12000)
    agent_id: str = Field(default="general", min_length=1, max_length=64)
    language: Literal["fa", "en"] = "fa"


class ChatResponse(BaseModel):
    reply: str
    agent_id: str
    status: str


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "service": "realityx-api",
        "llm_configured": bool(os.getenv("LLM_API_KEY")),
        "access_token_required": bool(os.getenv("API_ACCESS_TOKEN")),
    }


@app.get("/v1/agents")
async def list_agents():
    return {
        "agents": [
            AgentDefinition(id=agent_id, name=item["name"], description=item["description"])
            for agent_id, item in AGENTS.items()
        ]
    }


@app.post("/v1/chat", response_model=ChatResponse)
async def chat(payload: ChatRequest):
    agent = AGENTS.get(payload.agent_id)
    if agent is None:
        raise HTTPException(status_code=404, detail="ایجنت انتخاب‌شده وجود ندارد.")

    api_key = os.getenv("LLM_API_KEY")
    if not api_key:
        raise HTTPException(
            status_code=503,
            detail="موتور هوش مصنوعی هنوز پیکربندی نشده است. مدیر سرور باید LLM_API_KEY را تنظیم کند.",
        )

    base_url = os.getenv("LLM_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    model = os.getenv("LLM_MODEL", "gpt-4o-mini")
    system_prompt = agent["system"]
    if payload.language == "fa":
        system_prompt += " زبان پاسخ فارسی باشد، مگر اینکه کاربر زبان دیگری بخواهد."

    request_body = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": payload.message},
        ],
        "temperature": 0.4,
    }

    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(45.0, connect=10.0)) as client:
            response = await client.post(
                f"{base_url}/chat/completions",
                json=request_body,
                headers={"Authorization": f"Bearer {api_key}"},
            )
            response.raise_for_status()
            data = response.json()
            reply = data["choices"][0]["message"]["content"]
            if not isinstance(reply, str) or not reply.strip():
                raise ValueError("Empty model response")
    except httpx.TimeoutException:
        raise HTTPException(status_code=504, detail="زمان پاسخ موتور هوش مصنوعی تمام شد.")
    except httpx.HTTPStatusError as exc:
        raise HTTPException(status_code=502, detail=f"خطای موتور هوش مصنوعی ({exc.response.status_code}).")
    except (httpx.HTTPError, KeyError, IndexError, ValueError):
        raise HTTPException(status_code=502, detail="پاسخ معتبر از موتور هوش مصنوعی دریافت نشد.")

    return ChatResponse(reply=reply.strip(), agent_id=payload.agent_id, status="ok")
