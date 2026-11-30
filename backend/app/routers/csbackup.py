"""Admin > Data: the Customer Success backup to Google Cloud Storage (ADR 0022, docs/38).

The settings (bucket, frequency, alert, Google identity), the state of the last
runs, a "send now" button and the download of the whole file (every tribe, the
bin included). Restoring is done project by project from the Customer Success
menu (``/api/cs/backup/*``), where the people who know the projects are.

Reading the state and sending a copy are open to whoever holds the Data tab.
Changing where the copy goes and downloading everything stay the
administrator's: both would let a delegate send every client's file elsewhere.
"""
from fastapi import APIRouter, Body, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy.orm import Session

from .. import csbackup, csbackupgcs
from ..database import get_db
from ..deps import record_audit, require_admin, require_strict_admin
from ..models import User

router = APIRouter(prefix="/api/admin/cs-backup", tags=["admin-data"])


@router.get("/config")
def read_config(db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    """GET /api/admin/cs-backup/config: the backup settings, secrets masked."""
    return csbackupgcs.get_config(db)


@router.put("/config")
def update_config(payload: dict = Body(...), db: Session = Depends(get_db),
                  admin: User = Depends(require_strict_admin)):
    """PUT /api/admin/cs-backup/config: change the settings. An empty key keeps
    the stored one. Administrators only. Audited (without the secrets)."""
    try:
        cfg = csbackupgcs.set_config(db, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    record_audit(db, admin.id, "cs_backup.config", entity="settings",
                 detail={k: v for k, v in cfg.items() if k not in csbackupgcs.SECRET_KEYS
                         and k not in ("wif_config_json",)})
    db.commit()
    return cfg


@router.get("/status")
def read_status(db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    """GET /api/admin/cs-backup/status: the last attempt, the last success, the
    last object written, whether the backup is late, and what the file would hold now."""
    doc = csbackup.build(db)
    return {**csbackupgcs.status(db), "current_counts": doc["counts"],
            "current_sha256": doc["sha256"]}


@router.post("/run")
def run_now(db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    """POST /api/admin/cs-backup/run: send a copy now, even if nothing changed. Audited."""
    state = csbackupgcs.run(db, force=True, trigger="manual")
    record_audit(db, admin.id, "cs_backup.run", entity="settings",
                 detail={"result": state["last_result"], "object": state.get("last_object"),
                         "error": state.get("last_error")})
    db.commit()
    return {**csbackupgcs.status(db)}


@router.get("/download")
def download_all(db: Session = Depends(get_db), admin: User = Depends(require_strict_admin)):
    """GET /api/admin/cs-backup/download: the file of every tribe (.json.gz),
    the same one the bucket receives. Administrators only. Audited."""
    doc = csbackup.build(db)
    record_audit(db, admin.id, "cs_backup.download", entity="settings", detail=doc["counts"])
    db.commit()
    return Response(content=csbackup.pack(doc), media_type="application/gzip",
                    headers={"Content-Disposition": f'attachment; filename="{csbackup.filename(doc)}"'})
