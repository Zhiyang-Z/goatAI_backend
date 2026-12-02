from fastapi import FastAPI
import socketio
from sockets.ai_chat_socket import ai_chat_sio

from routers.service import init_llm
from shared.exception import global_exception_handler
from config import get_settings

ai_settings = get_settings()

fastapi_app = FastAPI(title="AI_Service", description="Service for supplying AI services.")

@fastapi_app.get("/health", tags=["Health"])
async def health_check():
    return {"status": "ok"}

fastapi_app.add_exception_handler(Exception, global_exception_handler)

# Wraps the FastAPI app so socket.io and any REST routes share one ASGI app
# and one port.
app = socketio.ASGIApp(ai_chat_sio, fastapi_app)