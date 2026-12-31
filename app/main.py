# app/main.py
import asyncio
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.v1.router import api_router
from app.core.config import settings
from app.services.sync import sync_forever
from app.services.telematics import get_provider
from app.services.telematics.base import TelematicsError


@asynccontextmanager
async def lifespan(app: FastAPI):
    task = None
    if settings.BLUELINK_IMPL == "python" and settings.BLUELINK_SYNC_MINUTES:
        task = asyncio.create_task(
            sync_forever(get_provider(), settings.BLUELINK_SYNC_MINUTES)
        )
    yield
    if task:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


app = FastAPI(title="Bluelink FastAPI Gateway", version="0.2.0", lifespan=lifespan)

# Pages autorisées à appeler l'API depuis un navigateur (développement local)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",  # React (Vite)
        "http://127.0.0.1:5173",
        "http://localhost:9000",  # Quasar dev
        "http://127.0.0.1:9000",
    ],
    allow_methods=["GET", "POST"],
    allow_headers=["X-API-Key", "Content-Type"],
)


@app.exception_handler(TelematicsError)
def telematics_error(_: Request, exc: TelematicsError) -> JSONResponse:
    return JSONResponse({"detail": str(exc)}, status_code=exc.http_status)


app.include_router(api_router, prefix=settings.API_V1_STR)

# En dernier : tout ce qui n'est pas une route de l'API vient de la page React.
# Page et API partagent ainsi une seule adresse, utilisable à distance.
if settings.WEB_DIR.is_dir():
    app.mount("/", StaticFiles(directory=settings.WEB_DIR, html=True), name="web")
