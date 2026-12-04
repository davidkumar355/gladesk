"""Owner-only SQLite database backup download endpoint."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.audit import record_audit
from app.auth import require_owner
from app.config import get_config
from app.database import get_db
from app.models import User
from app.services.backup import create_sqlite_backup

router = APIRouter(prefix="/api/backups", tags=["backups"])


@router.get("/download")
def download_backup(
    owner: Annotated[User, Depends(require_owner)],
    db: Annotated[Session, Depends(get_db)],
):
    """Create a fresh SQLite snapshot and stream it to the OWNER."""
    cfg = get_config()
    try:
        backup_path = create_sqlite_backup(cfg.database_url, cfg.backup_dir, retention_days=14)
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=400,
            detail="Database backup download is only supported for file-backed SQLite deployments.",
        ) from exc

    record_audit(db, owner.id, "DOWNLOAD_BACKUP", "system", None, {"file": backup_path.name})
    db.commit()
    return FileResponse(
        path=backup_path,
        filename=backup_path.name,
        media_type="application/octet-stream",
    )
