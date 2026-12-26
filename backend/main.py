import os
from typing import Literal

import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

app = FastAPI(title="REALITYX API", version="0.2.0")


class AgentDefinition(BaseModel):
    id: str
    name: str
    description: str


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
        # Do not expose provider response bodies, which may contain sensitive details.
        raise HTTPException(status_code=502, detail=f"خطای موتور هوش مصنوعی ({exc.response.status_code}).")
    except (httpx.HTTPError, KeyError, IndexError, ValueError):
        raise HTTPException(status_code=502, detail="پاسخ معتبر از موتور هوش مصنوعی دریافت نشد.")

    return ChatResponse(reply=reply.strip(), agent_id=payload.agent_id, status="ok")
