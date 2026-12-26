import os
import json
from datetime import datetime
from zoneinfo import ZoneInfo
from collections import defaultdict, deque
from time import monotonic
from pathlib import Path

import httpx
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select, func, text
from sqlalchemy.orm import Session

from auth import router as auth_router, current_user, initialize_auth, User, Branch, get_db
from agent_hub import router as agent_hub_router, AgentRecord, seed_builtin_agents, get_enabled_agent
from daily_ayah import router as daily_ayah_router
from business import router as business_router, Sale, Expense, CashMovement, permitted_branch_ids, require_branch, _today_start
from purchasing import router as purchasing_router
from equipment import router as equipment_router
from cash_sessions import router as cash_sessions_router
from communications import router as communications_router
from attendance import router as attendance_router
from voice_gateway import router as voice_router
from accounting import router as accounting_router, seed_chart_of_accounts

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
app.include_router(accounting_router)

_rate_events: dict[str, deque[float]] = defaultdict(deque)
RATE_LIMIT = int(os.getenv("RATE_LIMIT_PER_MINUTE", "30"))

@app.on_event("startup")
def startup():
    initialize_auth()
    with SessionLocalForStartup() as db:
        seed_builtin_agents(db)
        seed_chart_of_accounts(db)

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
def health(db: Session = Depends(get_db)):
    # Readiness must include the database, not merely a running API process.
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        raise HTTPException(status_code=503, detail="پایگاه داده در دسترس نیست.")
    return {
        "status": "ok",
        "service": "mahdyar-api",
        "database": "ok",
        "llm_configured": bool(os.getenv("LLM_API_KEY") or os.getenv("OPENAI_API_KEY")),
    }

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
    # Reuse the already configured OpenAI project key when a dedicated LLM key is absent.
    api_key = os.getenv("LLM_API_KEY") or os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise HTTPException(status_code=503, detail="کلید موتور هوش مصنوعی در تنظیمات سرور ثبت نشده است.")
    base_url = os.getenv("LLM_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    model = agent.model or os.getenv("LLM_MODEL", "gpt-4o-mini")
    system_prompt = agent.system_prompt + " پاسخ را فارسی ارائه کن."
    user_message = payload.message
    # Read-only live business context for authorized finance roles. No writes or
    # mutations are exposed through the conversational endpoint.
    normalized = user_message.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"))
    finance_terms = ("فروش", "درآمد", "هزینه", "مالی", "دخل", "صندوق")
    asks_today_finance = (
        any(term in normalized for term in ("امروز", "گزارش روز", "گزارش امروز", "وضعیت امروز"))
        and any(term in normalized for term in finance_terms)
    ) or any(term in normalized for term in (
        "فروش امروز", "درآمد امروز", "میزان فروش امروز", "گزارش فروش امروز",
        "هزینه امروز", "گزارش مالی امروز", "دخل امروز", "صندوق امروز"
    ))
    if asks_today_finance:
        if user.role not in {"owner", "branch_manager", "accountant"}:
            raise HTTPException(status_code=403, detail="دسترسی به گزارش مالی برای نقش شما مجاز نیست.")
        import re
        match = re.search(r"شعبه\s*(\d+)", normalized)
        allowed = permitted_branch_ids(user)
        if match:
            requested_branch = int(match.group(1))
            require_branch(user, requested_branch, db)
            branch_ids = [requested_branch]
        elif allowed is None:
            branch_ids = [b.id for b in db.scalars(select(Branch).order_by(Branch.id)).all()]
        else:
            branch_ids = allowed
        if not branch_ids:
            raise HTTPException(status_code=403, detail="برای حساب شما شعبه‌ای تعریف نشده است.")
        start = _today_start()

        def total(model, *filters):
            value = db.scalar(select(func.coalesce(func.sum(model.amount_toman), 0)).where(
                model.branch_id.in_(branch_ids), model.created_at >= start, *filters))
            return int(value or 0)

        sales = total(Sale)
        cash_sales = total(Sale, Sale.payment_method == "cash")
        card_sales = total(Sale, Sale.payment_method == "card")
        expenses = total(Expense)
        cash_expenses = total(Expense, Expense.payment_method == "cash")
        card_expenses = total(Expense, Expense.payment_method == "card")
        deposits = total(CashMovement, CashMovement.movement_type == "deposit")
        withdrawals = total(CashMovement, CashMovement.movement_type == "withdrawal")
        rows = []
        branches = db.scalars(select(Branch).where(Branch.id.in_(branch_ids)).order_by(Branch.id)).all()
        for branch in branches:
            def branch_total(model, *filters):
                value = db.scalar(select(func.coalesce(func.sum(model.amount_toman), 0)).where(
                    model.branch_id == branch.id, model.created_at >= start, *filters))
                return int(value or 0)
            branch_cash_sales = branch_total(Sale, Sale.payment_method == "cash")
            branch_card_sales = branch_total(Sale, Sale.payment_method == "card")
            branch_cash_expenses = branch_total(Expense, Expense.payment_method == "cash")
            branch_deposits = branch_total(CashMovement, CashMovement.movement_type == "deposit")
            branch_withdrawals = branch_total(CashMovement, CashMovement.movement_type == "withdrawal")
            rows.append({
                "شعبه": branch.name,
                "فروش_نقدی_تومان": branch_cash_sales,
                "فروش_کارتخوان_تومان": branch_card_sales,
                "فروش_کل_تومان": branch_cash_sales + branch_card_sales,
                "هزینه_نقدی_تومان": branch_cash_expenses,
                "واریز_صندوق_تومان": branch_deposits,
                "برداشت_صندوق_تومان": branch_withdrawals,
            })
        context = {
            "تاریخ_کاری": datetime.now(ZoneInfo("Asia/Tehran")).date().isoformat(),
            "تعداد_شعب_مجاز": len(branch_ids),
            "فروش_امروز_تومان": sales,
            "فروش_نقدی_تومان": cash_sales,
            "فروش_کارتخوان_تومان": card_sales,
            "هزینه_امروز_تومان": expenses,
            "هزینه_نقدی_تومان": cash_expenses,
            "هزینه_کارتخوان_تومان": card_expenses,
            "واریز_صندوق_تومان": deposits,
            "برداشت_صندوق_تومان": withdrawals,
            "خالص_گردش_نقدی_تومان": cash_sales - cash_expenses + deposits - withdrawals,
            "شعب": rows
        }
        system_prompt += (
            "\\nاطلاعات زیر مستقیماً از پایگاه داده مهدیار و فقط برای شعب مجاز این کاربر خوانده شده است. "
            "فقط بر اساس این داده‌ها پاسخ بده؛ ارقام را حدس نزن و واحد همه مبالغ تومان است. "
            "این دستیار در این نسخه فقط گزارش می‌خواند و اجازه ثبت، حذف یا تغییر هیچ عملیات مالی را ندارد. "
            "داده‌ها: " + json.dumps(context, ensure_ascii=False)
        )
    request_body = {"model": model, "messages": [
        {"role": "system", "content": system_prompt}, {"role": "user", "content": user_message}],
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
