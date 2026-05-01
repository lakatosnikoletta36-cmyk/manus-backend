from fastapi import FastAPI, APIRouter, HTTPException, Request, Response
from dotenv import load_dotenv
from starlette.middleware.cors import CORSMiddleware
from motor.motor_asyncio import AsyncIOMotorClient
import os
import json
import logging
from pathlib import Path
from pydantic import BaseModel
from typing import List, Optional, Dict, Any
import google.generativeai as genai

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / '.env')

# Gemini Config
GEMINI_API_KEY = os.environ.get('GEMINI_API_KEY')
genai.configure(api_key=GEMINI_API_KEY)

app = FastAPI()
api_router = APIRouter(prefix="/api")

# MongoDB (Renderen később beállíthatod, addig fallback)
mongo_url = os.environ.get('MONGO_URL', "mongodb://localhost:27017")
client = AsyncIOMotorClient(mongo_url)
db = client[os.environ.get('DB_NAME', 'manus_db')]

BRAIN_SYSTEM_PROMPT = "Te vagy MANUS, egy humanoid AI. Beszélj magyarul, lazán, röviden. JSON-ban válaszolj: {'speech': '...', 'mood': {...}}"

@api_router.post('/manus/process')
async def manus_process(request: Request, body: Dict[str, Any]):
    user_text = body.get("text", "")
    try:
        model = genai.GenerativeModel('gemini-pro')
        response = model.generate_content(f"{BRAIN_SYSTEM_PROMPT}\n\nUser: {user_text}")
        
        # Tisztítjuk a választ, ha a Gemini markdown kódblokkba tenné a JSON-t
        text_response = response.text.replace('```json', '').replace('```', '').strip()
        return json.loads(text_response)
    except Exception as e:
        return {"speech": "Hiba az agyamban...", "mood": {"stress": 1}}

app.include_router(api_router)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=10000)
