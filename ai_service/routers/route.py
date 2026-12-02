from fastapi import APIRouter

from config import get_settings
from routers.service import init_llm

ai_router = APIRouter(prefix="/ai", tags=["AI Service Router"])
# init essentials
ai_settings = get_settings()
llm = init_llm(ai_settings.model_name, ai_settings.base_url, ai_settings.api_key)

@ai_router.websocket("/chat")