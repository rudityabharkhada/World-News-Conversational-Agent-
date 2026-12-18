from contextlib import asynccontextmanager
import time

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.core.settings import CORS_ORIGINS
from app.database import init_db
from app.routers import chat, conversations, news, session
from app.services.auth_service import CurrentUser, get_current_user
from app.utils.logger import logger


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="World News Agent API",
    version="1.0.0",
    description="Backend API for the World News & Topic Summary Agent",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def log_requests(request: Request, call_next):
    start_time = time.time()
    response = await call_next(request)
    process_time = round((time.time() - start_time) * 1000, 2)

    logger.info(
        f"{request.method} | {request.url.path} | "
        f"Status={response.status_code} | {process_time} ms"
    )

    return response


@app.get("/")
def home():
    return {"message": "Welcome to the World News Agent API"}


@app.get("/health")
def health():
    return {"status": "OK", "service": "World News Agent API"}


@app.get("/me", summary="Resolve the current Auth0-authenticated user + role")
def me(user: CurrentUser = Depends(get_current_user)):
    return {
        "sub": user.sub,
        "username": user.username,
        "email": user.email,
        "role": user.role,
    }


app.include_router(news.router)
app.include_router(session.router)
app.include_router(chat.router)
app.include_router(conversations.router)
