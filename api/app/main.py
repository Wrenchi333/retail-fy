from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api.deps import DbSession
from app.api.routes import analytics, auth, gst_rates, invoices
from app.config import get_settings
from app.db import CrossShopWriteError

UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=f"{settings.app_name} API",
        docs_url="/docs" if settings.environment != "prod" else None,
        redoc_url=None,
    )

    @app.middleware("http")
    async def origin_guard(request: Request, call_next):
        """CSRF defence on top of SameSite=Lax cookies: reject state changes from foreign origins."""
        origin = request.headers.get("origin")
        if request.method in UNSAFE_METHODS and origin and origin.rstrip("/") not in settings.allowed_origins:
            return JSONResponse({"detail": "Origin not allowed"}, status_code=403)
        return await call_next(request)

    @app.exception_handler(CrossShopWriteError)
    async def _cross_shop(_: Request, exc: CrossShopWriteError):
        return JSONResponse({"detail": "Not found"}, status_code=404)

    @app.get("/api/health", tags=["meta"])
    def health(db: DbSession) -> dict:
        db.execute(text("select 1"))
        return {"status": "ok", "app": settings.app_name}

    app.include_router(auth.router)
    app.include_router(gst_rates.router)
    app.include_router(invoices.router)
    app.include_router(analytics.router)
    return app


app = create_app()
