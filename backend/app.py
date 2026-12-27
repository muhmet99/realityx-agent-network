import json, os, sqlite3, uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
import httpx
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from automation import router as automation_router, init_automation_store
from runtime import router as runtime_router, init_run_store

BASE=Path(__file__).resolve().parent
DATA=Path(os.getenv("REALITYX_DATA_DIR",str(BASE.parent/"data"))); DATA.mkdir(parents=True,exist_ok=True)
DB=DATA/"realityx.sqlite3"
SCENARIOS=json.loads((BASE/"scenarios.json").read_text(encoding="utf-8"))
BY_ID={s["id"]:s for s in SCENARIOS}
OLLAMA=os.getenv("OLLAMA_BASE_URL","http://localhost:11434").rstrip("/")
MODEL=os.getenv("OLLAMA_MODEL","qwen2.5:7b")
N8N=os.getenv("N8N_WEBHOOK_BASE_URL","http://n8n:5678").rstrip("/")
AGENTS=[
 {"id":"scenario-director","name":"Scenario Director","role":"هدایت سناریو و پیوستگی رویداد","kind":"core","enabled":True},
 {"id":"persona-actor","name":"Persona Actor","role":"بازی نقش طرف مقابل با شخصیت مستقل","kind":"core","enabled":True},
 {"id":"speech-coach","name":"Speech Coach","role":"بازخورد درباره وضوح، ساختار و لحن گفتار","kind":"core","enabled":True},
 {"id":"evaluator","name":"Performance Evaluator","role":"ارزیابی عملکرد و پیشنهاد تمرین","kind":"core","enabled":True},
 {"id":"language-adapter","name":"Language Adapter","role":"تعامل چندزبانه","kind":"core","enabled":True}
]
app=FastAPI(title="REALITYX API",version="0.4.0")
app.include_router(automation_router)
app.include_router(runtime_router)
origins=[x.strip() for x in os.getenv("REALITYX_ALLOWED_ORIGINS","http://localhost:8000").split(",") if x.strip()]
app.add_middleware(CORSMiddleware,allow_origins=origins,allow_credentials=False,allow_methods=["GET","POST","PUT"],allow_headers=["Content-Type","Idempotency-Key"])
@contextmanager
def conn():
 c=sqlite3.connect(DB,timeout=15); c.row_factory=sqlite3.Row
 try:
  yield c
  c.commit()
 except Exception:
  c.rollback()
  raise
 finally:
  c.close()
@app.on_event("startup")
def startup():
 with conn() as c:
  c.execute("CREATE TABLE IF NOT EXISTS sessions(id TEXT PRIMARY KEY,scenario_id TEXT NOT NULL,language TEXT NOT NULL,status TEXT NOT NULL,created_at TEXT NOT NULL,transcript TEXT NOT NULL DEFAULT '[]')")
 init_automation_store()
 init_run_store()
class SessionIn(BaseModel):
 scenario_id:str
 language:str="fa"
 difficulty:str|None=None
 participant_name:str="شما"
class TurnIn(BaseModel):
 message:str=Field(min_length=1,max_length=12000)
 agent_id:str="persona-actor"
class OrchestratedTurnIn(TurnIn):
 session_id:str
@app.get("/health")
def health(): return {"ok":True,"service":"realityx-api","version":"0.4.0","storage":"sqlite-local","orchestrator":"n8n"}
@app.get("/v1/scenarios")
def scenarios(): return {"items":SCENARIOS}
@app.get("/v1/agents")
def agents(): return {"items":AGENTS,"marketplace":{"status":"planned","installable":False}}
@app.post("/v1/sessions")
def create_session(p:SessionIn):
 s=BY_ID.get(p.scenario_id)
 if not s: raise HTTPException(404,"Unknown scenario_id")
 sid=str(uuid.uuid4()); now=datetime.now(timezone.utc).isoformat()
 with conn() as c: c.execute("INSERT INTO sessions VALUES(?,?,?,?,?,?)",(sid,p.scenario_id,p.language,"ready",now,"[]"))
 return {"id":sid,"scenario":s,"language":p.language,"status":"ready","created_at":now}
@app.post("/v1/orchestrated/sessions")
async def orchestrated_create(p:SessionIn):
 try:
  async with httpx.AsyncClient(timeout=45) as client:
   r=await client.post(f"{N8N}/webhook/realityx/simulate",json=p.model_dump()); r.raise_for_status()
   return r.json()
 except (httpx.HTTPError,ValueError):
  raise HTTPException(503,"n8n workflow is unavailable. Import and activate REALITYX - Simulation Intake in n8n.")
@app.get("/v1/sessions/{sid}")
def get_session(sid:str):
 with conn() as c: row=c.execute("SELECT * FROM sessions WHERE id=?",(sid,)).fetchone()
 if not row: raise HTTPException(404,"Session not found")
 return dict(row)
@app.post("/v1/sessions/{sid}/turn")
async def turn(sid:str,p:TurnIn):
 with conn() as c: row=c.execute("SELECT * FROM sessions WHERE id=?",(sid,)).fetchone()
 if not row: raise HTTPException(404,"Session not found")
 transcript=json.loads(row["transcript"]); scenario=BY_ID[row["scenario_id"]]
 transcript.append({"role":"user","content":p.message})
 system=("You are a realistic role-play participant in REALITYX. Stay in character, pursue plausible goals, react naturally, and do not break character unless asked for coaching. Keep replies concise and use the requested language. "
 f"Scenario: {scenario['name']}. Context: {scenario['description']}. Language: {row['language']}. Agent role: {p.agent_id}.")
 try:
  async with httpx.AsyncClient(timeout=90) as client:
   r=await client.post(f"{OLLAMA}/api/chat",json={"model":MODEL,"messages":[{"role":"system","content":system}]+transcript[-16:],"stream":False})
   r.raise_for_status(); answer=r.json().get("message",{}).get("content","").strip()
 except (httpx.HTTPError,ValueError):
  raise HTTPException(503,"Local AI is not ready. Start the local-ai profile and pull the configured Ollama model.")
 if not answer: raise HTTPException(502,"The model returned an empty response.")
 transcript.append({"role":"assistant","content":answer})
 with conn() as c: c.execute("UPDATE sessions SET transcript=? WHERE id=?",(json.dumps(transcript,ensure_ascii=False),sid))
 return {"session_id":sid,"reply":answer,"agent_id":p.agent_id}
@app.post("/v1/orchestrated/turn")
async def orchestrated_turn(p:OrchestratedTurnIn):
 try:
  async with httpx.AsyncClient(timeout=100) as client:
   r=await client.post(f"{N8N}/webhook/realityx/turn",json=p.model_dump()); r.raise_for_status()
   return r.json()
 except (httpx.HTTPError,ValueError):
  raise HTTPException(503,"n8n turn workflow is unavailable. Import and activate REALITYX - Simulation Turn in n8n.")
@app.get("/")
def home(): return FileResponse(BASE.parent/"web"/"index.html")
