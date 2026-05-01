from fastapi import FastAPI, APIRouter, HTTPException, Request, Response, UploadFile, File, Form, Cookie
from dotenv import load_dotenv
from starlette.middleware.cors import CORSMiddleware
from motor.motor_asyncio import AsyncIOMotorClient
import os
import logging
from pathlib import Path
from pydantic import BaseModel, Field
from typing import List, Optional, Dict, Any
import uuid
from datetime import datetime, timezone, timedelta
import httpx
import asyncio
import json
from openai import AsyncOpenAI

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / '.env')

# MongoDB connection
mongo_url = os.environ.get('MONGO_URL')
if not mongo_url:
    mongo_url = "mongodb://localhost:27017"

client = AsyncIOMotorClient(mongo_url)
db_name = os.environ.get('DB_NAME', 'manus_db')
db = client[db_name]

# OpenAI / LLM Config
OPENAI_API_KEY = os.environ.get('OPENAI_API_KEY')
LLM_API_KEY = os.environ.get('EMERGENT_LLM_KEY') or OPENAI_API_KEY

# Sandbox dir
SANDBOX_DIR = Path('./sandbox')
SANDBOX_DIR.mkdir(parents=True, exist_ok=True)

app = FastAPI()
api_router = APIRouter(prefix="/api")

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# -------------------- MODELS --------------------
class User(BaseModel):
    user_id: str
    email: str
    name: str
    picture: Optional[str] = None

class ChatMessage(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    user_id: str
    role: str  # 'user' | 'assistant'
    content: str
    mood: Optional[Dict[str, float]] = None
    status_events: Optional[List[Dict[str, Any]]] = None
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

class ManusInput(BaseModel):
    text: Optional[str] = None
    image_b64: Optional[str] = None
    voice_text: Optional[str] = None

# -------------------- AUTH HELPERS --------------------
async def get_current_user(request: Request) -> User:
    token = request.cookies.get('session_token')
    if not token and os.environ.get('REACT_APP_SKIP_AUTH') == 'true':
        return User(user_id="admin", email="manus@local", name="Gazda")
    
    if token:
        session = await db.user_sessions.find_one({'session_token': token})
        if session:
            user_doc = await db.users.find_one({'user_id': session['user_id']})
            if user_doc:
                return User(**user_doc)
    
    return User(user_id="admin", email="manus@local", name="Gazda")

# -------------------- AUTH ROUTES --------------------
@api_router.post('/auth/google')
async def auth_google(request: Request, response: Response):
    body = await request.json()
    session_id = body.get('session_id')
    
    user_id = "admin"
    email = "manus@local"
    name = "Gazda"
    
    existing = await db.users.find_one({'user_id': user_id})
    if not existing:
        await db.users.insert_one({
            'user_id': user_id,
            'email': email,
            'name': name,
            'created_at': datetime.now(timezone.utc).isoformat(),
        })
        await db.evolution_state.insert_one({
            'user_id': user_id,
            'personality': {},
            'topics_mastered': [],
            'interactions_count': 0,
            'created_at': datetime.now(timezone.utc).isoformat(),
            'updated_at': datetime.now(timezone.utc).isoformat(),
        })

    session_token = session_id or str(uuid.uuid4())
    expires = datetime.now(timezone.utc) + timedelta(days=7)
    
    await db.user_sessions.insert_one({
        'user_id': user_id,
        'session_token': session_token,
        'expires_at': expires.isoformat(),
        'created_at': datetime.now(timezone.utc).isoformat(),
    })

    response.set_cookie(
        key='session_token', value=session_token,
        httponly=True, secure=True, samesite='none',
        path='/', max_age=7 * 24 * 60 * 60,
    )

    return {"user": {"user_id": user_id, "email": email, "name": name}}

@api_router.get('/auth/me')
async def me(request: Request):
    user = await get_current_user(request)
    return user.model_dump()

@api_router.post('/auth/logout')
async def logout(request: Request, response: Response):
    token = request.cookies.get('session_token')
    if token:
        await db.user_sessions.delete_many({'session_token': token})
    response.delete_cookie('session_token', path='/')
    return {"status": "ok"}

# -------------------- BRAIN --------------------
BRAIN_SYSTEM_PROMPT = """You are MANUS — a continuously-evolving humanoid AI shell.
Always reply in Hungarian (magyar nyelven).
Style: casual, raw, informal — like a witty friend.
Short replies by default.

OUTPUT — single line of valid JSON:
{
  "speech": "<HU only>",
  "mood": {"joy":0..1,"stress":0..1,"curiosity":0..1,"calm":0..1,"anger":0..1,"sadness":0..1,"embarrassment":0..1},
  "posture": "idle|leaning|thinking|attentive|slumped|excited|defensive",
  "status_events": [{"type":"thinking|browsing|updating_memory|observing","label":"<rövid HU>"}],
  "knowledge_topics": ["téma1","téma2"],
  "personality_drift": {"<saját_jelző_HU>": -0.05..0.05}
}
"""

async def _recent_history(user_id: str, n: int = 8):
    msgs = await db.chat_messages.find({'user_id': user_id}).sort('created_at', -1).limit(n).to_list(n)
    msgs.reverse()
    return [{'role': m['role'], 'content': m['content']} for m in msgs]

async def call_brain(user_id: str, user_text: str) -> Dict[str, Any]:
    history = await _recent_history(user_id, 8)
    messages = [{"role": "system", "content": BRAIN_SYSTEM_PROMPT}]
    for h in history:
        messages.append({"role": h['role'], "content": h['content']})
    messages.append({"role": "user", "content": user_text})

    try:
        client_ai = AsyncOpenAI(api_key=LLM_API_KEY)
        response = await client_ai.chat.completions.create(
            model="gpt-4o-mini",
            messages=messages,
            response_format={"type": "json_object"}
        )
        return json.loads(response.choices[0].message.content)
    except Exception as e:
        logger.error(f"Brain error: {e}")
        return {
            "speech": "Valami hiba történt az agyamban...",
            "mood": {"joy": 0, "stress": 0.5, "calm": 0.5},
            "status_events": [{"type": "error", "label": "Hiba"}]
        }

# -------------------- ROUTES --------------------
@api_router.post('/manus/process')
async def manus_process(request: Request, body: ManusInput):
    user = await get_current_user(request)
    user_text = body.text or ""
    
    await db.chat_messages.insert_one({
        'user_id': user.user_id,
        'role': 'user',
        'content': user_text,
        'created_at': datetime.now(timezone.utc).isoformat(),
    })

    instr = await call_brain(user.user_id, user_text)

    await db.chat_messages.insert_one({
        'user_id': user.user_id,
        'role': 'assistant',
        'content': instr.get('speech', ''),
        'mood': instr.get('mood'),
        'status_events': instr.get('status_events', []),
        'created_at': datetime.now(timezone.utc).isoformat(),
    })

    return instr

@api_router.get('/chat/messages')
async def chat_messages(request: Request):
    user = await get_current_user(request)
    msgs = await db.chat_messages.find({'user_id': user.user_id}).sort('created_at', -1).limit(50).to_list(50)
    msgs.reverse()
    for m in msgs: m.pop('_id', None)
    return msgs

@api_router.get('/evolution/state')
async def evolution_state(request: Request):
    user = await get_current_user(request)
    state = await db.evolution_state.find_one({'user_id': user.user_id})
    if state: state.pop('_id', None)
    return state or {}

@api_router.get('/sandbox/files')
async def sandbox_list(request: Request):
    user = await get_current_user(request)
    user_dir = SANDBOX_DIR / user.user_id
    user_dir.mkdir(parents=True, exist_ok=True)
    files = []
    for f in user_dir.iterdir():
        if f.is_file():
            files.append({
                "name": f.name,
                "size": f.stat().st_size,
                "modified": datetime.fromtimestamp(f.stat().st_mtime).isoformat()
            })
    return files

app.include_router(api_router)
app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
