"""FastAPI application entrypoint for GlaDesk."""

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import get_config
from app.routers import (
    account,
    auth,
    backups,
    biometric,
    history,
    iclock,
    import_members,
    members,
    payments,
    plans,
    reminders,
    reports,
    settings,
    webhooks,
)
from app.scheduler import start_scheduler, stop_scheduler


@asynccontextmanager
async def lifespan(_app: FastAPI):
    cfg = get_config()
    Path(cfg.upload_dir, "photos").mkdir(parents=True, exist_ok=True)
    Path(cfg.backup_dir).mkdir(parents=True, exist_ok=True)
    if cfg.enable_scheduler:
        start_scheduler()
    try:
        yield
    finally:
        stop_scheduler()


def create_app() -> FastAPI:
    """Create and configure the FastAPI application instance."""
    cfg = get_config()
    app = FastAPI(title="GlaDesk API", version="1.0.0", lifespan=lifespan)

    origins = [o.strip() for o in cfg.cors_origins.split(",") if o.strip()]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    upload_root = Path(cfg.upload_dir)
    upload_root.mkdir(parents=True, exist_ok=True)
    app.mount("/uploads", StaticFiles(directory=str(upload_root)), name="uploads")

    app.include_router(auth.router)
    app.include_router(account.router)
    app.include_router(plans.router)
    app.include_router(members.router)
    app.include_router(history.router)
    app.include_router(payments.router)
    app.include_router(reminders.router)
    app.include_router(reports.router)
    app.include_router(settings.router)
    app.include_router(import_members.router)
    app.include_router(backups.router)
    app.include_router(biometric.router)
    app.include_router(iclock.router)
    app.include_router(webhooks.router)

    @app.get("/api/health")
    def health_check():
        return {"status": "ok"}

    dist_dir = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"
    if dist_dir.is_dir():
        assets_dir = dist_dir / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="frontend-assets")

        @app.get("/{full_path:path}")
        def serve_spa(full_path: str):
            if full_path.startswith(("api/", "webhooks/", "uploads/", "iclock/")):
                raise HTTPException(status_code=404, detail="Not Found")
            target = (dist_dir / full_path).resolve()
            if full_path and target.is_file() and str(target).startswith(str(dist_dir.resolve())):
                return FileResponse(target)
            return FileResponse(dist_dir / "index.html")

    return app


app = create_app()
