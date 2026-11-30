"""Customer Success backups, part two: a copy in a Google Cloud Storage bucket (ADR 0022).

The file of ``app/csbackup.py`` (every tribe, the bin included) is sent to a
bucket by the hourly scheduler once ``interval_hours`` have passed since the last
good run, and on demand from Administration > Data. The point is a copy that
does not share the fate of the database: a lost volume, a bad restore or a
wrong reset leave it untouched.

What makes it trustworthy rather than merely present:

* **Checked before sending.** The bytes are read back (gunzip, parse, same
  checksum, same counts) before they leave; a file that would not restore is
  never uploaded.
* **Checked after sending.** The MD5 that Google computed on receipt must equal
  ours. The application never needs the right to read the bucket for that.
* **Create only.** Each run writes a new object (``ifGenerationMatch=0``): the
  service account needs ``roles/storage.objectCreator`` and nothing else, so the
  application, even compromised, cannot delete or overwrite a backup. Keeping
  and expiring them is the bucket's job (retention policy, lifecycle rule).
* **Nothing sent twice.** Unchanged data (same checksum) is not uploaded again,
  except once a week, so the newest object never outlives the bucket's lifecycle.
* **Watched.** When no run has succeeded for ``alert_hours``, the administrators
  (or ``alert_to``) get a mail, once a day until it works again, and the Data
  tab shows the delay.

The Google identity reuses the keyless-first authentication of the audit log
export (``app/logexport.py``): attached service account (ADC), Workload
Identity Federation, impersonation, or a key as a last resort.
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from . import csbackup
from .models import AppSetting, User

logger = logging.getLogger("trt.csbackup")

CONFIG_KEY = "cs_backup"
STATE_KEY = "cs_backup_state"
# Unchanged data is still uploaded once a week (see the module docstring).
REUPLOAD_DAYS = 7
# How often a failure is mailed while it lasts.
ALERT_EVERY_HOURS = 24

AUTH_KEYS = ("universe_domain", "auth_method", "impersonate_service_account",
             "wif_config_json", "gcp_credentials_json")
SECRET_KEYS = {"gcp_credentials_json"}
VALID_AUTH_METHODS = ("adc", "wif", "impersonation", "key")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def defaults() -> dict:
    return {
        "enabled": False,
        "interval_hours": 24,
        "alert_hours": 48,
        # Comma-separated e-mails; empty = every active administrator.
        "alert_to": "",
        "gcs_bucket": "",
        "gcs_prefix": "teamfollowup/customer-success",
        "universe_domain": "",
        "auth_method": "adc",
        "impersonate_service_account": "",
        "wif_config_json": "",
        "gcp_credentials_json": "",
    }


def _read(db: Session, key: str) -> dict:
    row = db.get(AppSetting, key)
    if row is None:
        return {}
    try:
        val = json.loads(row.value)
    except (json.JSONDecodeError, TypeError):
        return {}
    return val if isinstance(val, dict) else {}


def _write(db: Session, key: str, value: dict) -> None:
    row = db.get(AppSetting, key)
    payload = json.dumps(value, ensure_ascii=False)
    if row is None:
        db.add(AppSetting(key=key, value=payload))
    else:
        row.value = payload


def _int(v, default: int, lo: int, hi: int) -> int:
    try:
        return max(lo, min(hi, int(v)))
    except (TypeError, ValueError):
        return default


def _normalize(cfg: dict) -> dict:
    out = defaults()
    out.update({k: v for k, v in cfg.items() if k in out})
    out["enabled"] = bool(out["enabled"])
    out["interval_hours"] = _int(out["interval_hours"], 24, 1, 24 * 30)
    out["alert_hours"] = _int(out["alert_hours"], 48, 1, 24 * 60)
    for k in ("alert_to", "gcs_bucket", "gcs_prefix", "universe_domain", "impersonate_service_account"):
        out[k] = str(out[k] or "").strip()
    out["gcs_bucket"] = out["gcs_bucket"].removeprefix("gs://").strip("/")
    out["gcs_prefix"] = out["gcs_prefix"].strip("/")
    if out["auth_method"] not in VALID_AUTH_METHODS:
        out["auth_method"] = "adc"
    return out


def get_config(db: Session, *, reveal_secrets: bool = False) -> dict:
    cfg = _normalize(_read(db, CONFIG_KEY))
    if not reveal_secrets:
        cfg = _mask(cfg)
    return cfg


def _mask(cfg: dict) -> dict:
    out = dict(cfg)
    for k in SECRET_KEYS:
        out[f"{k}_set"] = bool(out.get(k))
        out[k] = ""
    return out


def set_config(db: Session, patch: dict) -> dict:
    """Merge and store; an empty secret keeps the stored one. Returns the masked view.

    Turning the backup on starts the alert clock: a backup that never succeeds
    is late ``alert_hours`` after it was switched on, not never."""
    cur = get_config(db, reveal_secrets=True)
    was_on = cur["enabled"]
    for k, v in (patch or {}).items():
        if k not in cur:
            continue
        if k in SECRET_KEYS and (v is None or v == ""):
            continue
        cur[k] = v
    cfg = _normalize(cur)
    if cfg["enabled"] and not cfg["gcs_bucket"]:
        raise ValueError("Indiquez le bucket GCS avant d'activer la sauvegarde")
    _write(db, CONFIG_KEY, cfg)
    if cfg["enabled"] and not was_on:
        state = get_state(db)
        state["enabled_at"] = _now().isoformat()
        state["last_alert_at"] = None
        _write(db, STATE_KEY, state)
    return _mask(cfg)


def get_state(db: Session) -> dict:
    base = {"enabled_at": None, "last_attempt_at": None, "last_success_at": None,
            "last_upload_at": None, "last_result": None, "last_error": None,
            "last_object": None, "last_sha256": None, "last_size": None, "last_counts": None,
            "failures": 0, "last_alert_at": None}
    base.update({k: v for k, v in _read(db, STATE_KEY).items() if k in base})
    return base


def _dt(v) -> datetime | None:
    if not v:
        return None
    try:
        d = datetime.fromisoformat(v)
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def is_late(cfg: dict, state: dict, now: datetime | None = None) -> bool:
    """True when the backup is on and nothing has succeeded for alert_hours."""
    if not cfg["enabled"]:
        return False
    now = now or _now()
    since = _dt(state.get("last_success_at")) or _dt(state.get("enabled_at"))
    if since is None:
        return False
    return now - since >= timedelta(hours=cfg["alert_hours"])


def status(db: Session) -> dict:
    cfg = get_config(db)
    state = get_state(db)
    nxt = None
    if cfg["enabled"]:
        last = _dt(state["last_success_at"])
        nxt = (last + timedelta(hours=cfg["interval_hours"])).isoformat() if last else None
    return {**state, "late": is_late(cfg, state), "next_run_after": nxt,
            "enabled": cfg["enabled"], "bucket": cfg["gcs_bucket"], "prefix": cfg["gcs_prefix"]}


def object_name(cfg: dict, doc: dict) -> str:
    stamp = (doc.get("exported_at") or _now().isoformat())[:19].replace(":", "").replace("-", "")
    prefix = cfg["gcs_prefix"]
    return f"{prefix + '/' if prefix else ''}customer-success-{stamp}Z.json.gz"


def _verify_locally(doc: dict, blob: bytes) -> None:
    """The bytes about to leave must restore: parse them back and compare."""
    back = csbackup.unpack(blob)
    if csbackup.content_hash(back) != doc["sha256"] or back.get("counts") != doc.get("counts"):
        raise RuntimeError("Le fichier relu ne correspond pas aux données exportées")


def run(db: Session, *, force: bool = False, trigger: str = "auto") -> dict:
    """Build, check, upload, check again; record the outcome in the state. Commits.

    ``force`` uploads even unchanged data (the "Send now" button). Never raises:
    a failure is recorded, logged and returned, so the scheduler carries on.
    """
    from .logexport import LogExportError, upload_gcs_object
    cfg = get_config(db, reveal_secrets=True)
    state = get_state(db)
    now = _now()
    state["last_attempt_at"] = now.isoformat()
    try:
        if not cfg["gcs_bucket"]:
            raise LogExportError("Bucket GCS non renseigné")
        doc = csbackup.build(db)
        unchanged = state.get("last_sha256") == doc["sha256"]
        uploaded = _dt(state.get("last_upload_at"))
        fresh = uploaded is not None and now - uploaded < timedelta(days=REUPLOAD_DAYS)
        if unchanged and fresh and not force:
            state.update(last_success_at=now.isoformat(), last_result="unchanged", last_error=None,
                         failures=0, last_alert_at=None)
        else:
            blob = csbackup.pack(doc)
            _verify_locally(doc, blob)
            name = object_name(cfg, doc)
            meta, _universe = upload_gcs_object(cfg, cfg["gcs_bucket"], name, blob, "application/gzip",
                                                if_absent=True, timeout=120)
            ours = base64.b64encode(hashlib.md5(blob).digest()).decode()  # noqa: S324 (integrity, not security)
            theirs = meta.get("md5Hash")
            if theirs and theirs != ours:
                raise LogExportError("Somme de contrôle différente après envoi : fichier abîmé en route")
            if meta.get("size") and int(meta["size"]) != len(blob):
                raise LogExportError("Taille différente après envoi : fichier tronqué")
            state.update(last_success_at=now.isoformat(), last_upload_at=now.isoformat(),
                         last_result="uploaded", last_error=None, failures=0, last_alert_at=None,
                         last_object=f"gs://{cfg['gcs_bucket']}/{name}", last_sha256=doc["sha256"],
                         last_size=len(blob), last_counts=doc["counts"])
        logger.info("cs backup (%s): %s", trigger, state["last_result"])
    except Exception as exc:  # recorded, never raised: see the docstring
        db.rollback()
        state = {**get_state(db), "last_attempt_at": now.isoformat()}
        state["last_result"] = "error"
        state["last_error"] = str(exc)[:500] or type(exc).__name__
        state["failures"] = int(state.get("failures") or 0) + 1
        logger.warning("cs backup (%s) failed: %s", trigger, state["last_error"])
    _write(db, STATE_KEY, state)
    db.commit()
    return state


def is_due(cfg: dict, state: dict, now: datetime | None = None) -> bool:
    if not cfg["enabled"]:
        return False
    last = _dt(state.get("last_success_at"))
    return last is None or (now or _now()) - last >= timedelta(hours=cfg["interval_hours"])


def _alert_recipients(db: Session, cfg: dict) -> list[str]:
    listed = [x.strip() for x in cfg["alert_to"].replace(";", ",").split(",") if "@" in x]
    if listed:
        return listed
    return [u.email for u in db.query(User).filter(User.role == "admin").all()
            if u.email and (u.status or "active") == "active"]


def send_alert(db: Session, cfg: dict, state: dict) -> bool:
    from html import escape
    from .mail import send_email
    from .mailbody import app_link, instance_lang, simple_mail
    from .smtpconfig import get_smtp
    lang = instance_lang(db)
    last = state.get("last_success_at")
    if lang == "en":
        title = "Customer Success backup: no copy for a while"
        lines = [f"No backup of the Customer Success data has reached the bucket "
                 f"<b>{escape(cfg['gcs_bucket'])}</b> for more than {cfg['alert_hours']} hours.",
                 f"Last success: {escape(last[:16].replace('T', ' ')) if last else 'never'}.",
                 f"Last error: {escape(state.get('last_error') or 'none')}."]
    else:
        title = "Sauvegarde Customer Success : aucune copie récente"
        lines = [f"Aucune sauvegarde des données Customer Success n'a atteint le bucket "
                 f"<b>{escape(cfg['gcs_bucket'])}</b> depuis plus de {cfg['alert_hours']} heures.",
                 f"Dernier succès : {escape(last[:16].replace('T', ' ')) if last else 'jamais'}.",
                 f"Dernière erreur : {escape(state.get('last_error') or 'aucune')}."]
    body = simple_mail(title, lines, lang=lang, why="backup", link=app_link(db, "/admin?section=data"))
    smtp = get_smtp(db)
    sent = False
    for to in _alert_recipients(db, cfg):
        sent = send_email(smtp, to, title, body, html=True, lang=lang) or sent
    return sent


def run_scheduled(db: Session) -> dict:
    """The hourly part: empty the bin of what is past due, take the backup when
    due, and mail an alert when it is late. Each step is isolated."""
    out: dict = {}
    try:
        n = csbackup.purge_trash(db)
        if n:
            db.commit()
            out["purged"] = n
    except Exception as exc:  # pragma: no cover - defensive
        db.rollback()
        logger.warning("cs bin purge failed: %s", exc)
    try:
        cfg = get_config(db, reveal_secrets=True)
        if is_due(cfg, get_state(db)):
            out["backup"] = run(db)["last_result"]
        state = get_state(db)
        last_alert = _dt(state.get("last_alert_at"))
        if is_late(cfg, state) and (last_alert is None
                                    or _now() - last_alert >= timedelta(hours=ALERT_EVERY_HOURS)):
            out["alerted"] = send_alert(db, cfg, state)
            state["last_alert_at"] = _now().isoformat()
            _write(db, STATE_KEY, state)
            db.commit()
    except Exception as exc:  # pragma: no cover - defensive
        db.rollback()
        logger.warning("cs backup schedule failed: %s", exc)
    return out
