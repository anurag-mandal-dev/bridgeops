from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.responses import JSONResponse

from app.config import FRONTEND_ORIGIN
from app.database import initialize_database
from app.logging_config import configure_logging
from app.routers import deployments, health, security, targets

configure_logging()

MAX_REQUEST_BODY_BYTES = 64 * 1024


class RequestBodyLimitMiddleware:
    def __init__(self, app, max_body_bytes: int = MAX_REQUEST_BODY_BYTES):
        self.app = app
        self.max_body_bytes = max_body_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = dict(scope.get("headers", []))
        content_length = headers.get(b"content-length")
        if content_length:
            try:
                declared_size = int(content_length)
            except ValueError:
                declared_size = 0
            if declared_size > self.max_body_bytes:
                response = JSONResponse(
                    {"detail": "Request body exceeds the 64 KiB limit"},
                    status_code=413,
                )
                await response(scope, receive, send)
                return

        messages = []
        body_size = 0
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            messages.append(message)
            body_size += len(message.get("body", b""))
            if body_size > self.max_body_bytes:
                response = JSONResponse(
                    {"detail": "Request body exceeds the 64 KiB limit"},
                    status_code=413,
                )
                await response(scope, receive, send)
                return
            if not message.get("more_body", False):
                break

        async def replay_body():
            if messages:
                return messages.pop(0)
            return await receive()

        await self.app(scope, replay_body, send)


@asynccontextmanager
async def lifespan(_: FastAPI):
    initialize_database()
    yield


app = FastAPI(title="BridgeOps API", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[FRONTEND_ORIGIN],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(RequestBodyLimitMiddleware)
app.include_router(health.router)
app.include_router(targets.router)
app.include_router(deployments.router)
app.include_router(deployments.callback_router)
app.include_router(security.router)


@app.get("/")
def root() -> dict[str, str]:
    return {"message": "BridgeOps API is running"}
