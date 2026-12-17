"""Administration > Reports by email: the diffusions (app/reportconfig.py).

A diffusion is one scheduled mailing. The admin sees and sets every one, the
Direction's included; a persona holding the "report" tab (by default the tribe
leader) those of its own tribe only. The change alerts stay the admin's
(routers/admin.py, change-notify-config).

The screen edits a draft: ``/plan`` and ``/preview`` take the settings being
edited (``{"cfg": {...}}``) and save nothing, so the list of recipients and the
mail follow every click before Save. A real mail (test, send now) uses what is
saved.
"""
from fastapi import APIRouter, Body, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import ADMIN, get_current_user, record_audit
from ..models import Squad, Tribe, User
from ..tabaccess import acting_manager

router = APIRouter(prefix="/api/admin/diffusions", tags=["admin"])


def _scope(db: Session, user: User, tribe_id: int | None) -> int | None:
    """Check that ``user`` may act on a diffusion of this scope (None = the
    Direction, admin only). 403 / 404 otherwise."""
    if user.role == ADMIN:
        if tribe_id is not None and db.get(Tribe, tribe_id) is None:
            raise HTTPException(status_code=404, detail="Tribe introuvable")
        return tribe_id
    me = acting_manager(db, user, "report")
    if tribe_id is None or tribe_id != me.tribe_id:
        raise HTTPException(status_code=403, detail="Seules les diffusions de votre tribe vous sont ouvertes")
    return tribe_id


def _cs_on(db: Session) -> bool:
    from ..modulesconfig import get_modules, is_active
    return is_active(get_modules(db), "customer_success")


def _own(db: Session, user: User, diffusion_id: int) -> dict:
    from ..reportconfig import get_diffusion
    cfg = get_diffusion(db, diffusion_id)
    if cfg is None:
        raise HTTPException(status_code=404, detail="Diffusion introuvable")
    _scope(db, user, cfg["tribe_id"])
    return cfg


def _check_addresses(db: Session, user: User | None, payload: dict, kept: dict | None) -> None:
    """A copy by address follows the rule of a report mailed from the app
    (reports.assert_allowed_recipient): anywhere for the admin, else one's own
    address or an active account of one's tribe. An address the diffusion
    already held is kept as it is, so a diffusion set up before this rule still
    saves."""
    if user is None or "copies" not in payload:
        return
    from .reports import assert_allowed_recipient
    known = {str(c.get("value") or "").strip().lower() for c in (kept or {}).get("copies") or []
             if isinstance(c, dict) and c.get("type") == "email"}
    for c in payload.get("copies") or []:
        if isinstance(c, dict) and c.get("type") == "email":
            addr = str(c.get("value") or "").strip()
            if addr and addr.lower() not in known:
                assert_allowed_recipient(db, user, addr)


def _clean_payload(db: Session, tid: int | None, payload: dict | None, user: User | None = None,
                   kept: dict | None = None) -> dict:
    """What the screen sends, kept to what the scope may set: the bookkeeping
    goes, and in a tribe's diffusion the squads and the people named are those
    of the tribe. With ``user`` (a save), the addresses typed are checked
    (``_check_addresses``; ``kept``: the diffusion as stored)."""
    from ..reportconfig import BOOKKEEPING
    payload = {k: v for k, v in (payload or {}).items()
               if k not in BOOKKEEPING and k != "tribe_id" and not k.startswith("_")}
    _check_addresses(db, user, payload, kept)
    if tid is None:
        for k in ("leader_tribe", "leader_squads", "squad_ids", "copy_leader", "copy_co_leaders",
                  "copy_contributors", "content", "cs_leaders", "cs_stages", "cs_intro", "cs_finance"):
            payload.pop(k, None)
        return payload
    if payload.get("content") == "cs" and not _cs_on(db):
        raise HTTPException(status_code=400, detail="Le module Customer Success est désactivé")
    own = set(db.scalars(select(Squad.id).where(Squad.tribe_id == tid)).all())
    people = set(db.scalars(select(User.id).where(User.tribe_id == tid)).all())

    def _mine(ids):
        return [int(i) for i in (ids or []) if str(i).lstrip("-").isdigit() and int(i) in own]
    if "squad_ids" in payload:
        payload["squad_ids"] = _mine(payload.get("squad_ids"))
    if "copies" in payload:
        copies = []
        for c in payload.get("copies") or []:
            if not isinstance(c, dict):
                continue
            if c.get("type") == "user":
                try:
                    if int(c.get("value")) not in people:
                        raise HTTPException(status_code=400, detail="Personne hors de cette tribe")
                except (TypeError, ValueError):
                    continue
            copies.append({**c, "squad_ids": _mine(c.get("squad_ids"))})
        payload["copies"] = copies
    return payload


def _draft(db: Session, user: User, payload: dict | None) -> dict:
    """The settings being edited (``payload["cfg"]``), checked but not saved: of
    a saved diffusion (``cfg.id``) or of a new one (``cfg.tribe_id``)."""
    from ..reportconfig import defaults, normalize
    raw = (payload or {}).get("cfg")
    if not isinstance(raw, dict):
        raise HTTPException(status_code=400, detail="Réglages manquants")
    if raw.get("id"):
        base = _own(db, user, int(raw["id"]))
    else:
        tid = raw.get("tribe_id")
        base = defaults(_scope(db, user, int(tid) if tid is not None else None))
    return normalize(base, _clean_payload(db, base["tribe_id"], raw))


def _plan_rows(db: Session, cfg: dict) -> list[dict]:
    from ..mailplan import plan_for
    return [{k: m.get(k) for k in ("key", "kind", "label", "squad_id", "recipients", "missing", "docs")}
            for m in plan_for(db, cfg)]


def _card(db: Session, cfg: dict, last: dict | None) -> dict:
    """A diffusion as its card shows it: the settings, the next send, the last
    one, and who receives it (counts and the first names)."""
    from ..mailplan import plan_for
    from ..report import next_send
    mails = plan_for(db, cfg)
    to, cc = {}, {}
    for m in mails:
        for r in m["recipients"]:
            (to if r["role"] == "to" else cc).setdefault(r["email"].lower(), r["name"] or r["email"])
    for k in to:
        cc.pop(k, None)
    nxt = next_send(cfg)
    tribe = db.get(Tribe, cfg["tribe_id"]) if cfg["tribe_id"] is not None else None
    return {**cfg, "_tribe_name": tribe.name if tribe else None, "_next": nxt.isoformat() if nxt else None,
            "_last": last, "_mails": len(mails), "_to": list(to.values()), "_cc": list(cc.values()),
            "_missing": list(dict.fromkeys(x["name"] for m in mails for x in m["missing"]))}


@router.get("")
def list_all(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """GET /api/admin/diffusions: the diffusions this user may set (every one for
    the admin, its own tribe's otherwise), as cards. ``tribes`` lists the scopes
    a new diffusion can take, ``direction`` whether the Direction is one of them,
    ``smtp`` whether mails can go out at all. The schedules of the earlier
    shapes are converted on the way (reportconfig.ensure_diffusions)."""
    from ..reportconfig import ensure_diffusions, list_diffusions
    from ..report import last_sends
    from ..smtpconfig import get_smtp
    if user.role == ADMIN:
        tribes = db.scalars(select(Tribe).order_by(Tribe.name)).all()
    else:
        me = acting_manager(db, user, "report")
        tribes = [t for t in [db.get(Tribe, me.tribe_id)] if t is not None]
    if ensure_diffusions(db):
        db.commit()
    ids = {t.id for t in tribes}
    last = last_sends(db)
    rows = [d for d in list_diffusions(db)
            if (d["tribe_id"] in ids) or (d["tribe_id"] is None and user.role == ADMIN)]
    return {"diffusions": [_card(db, d, last.get(d["id"])) for d in rows],
            "tribes": [{"id": t.id, "name": t.name} for t in tribes],
            "direction": user.role == ADMIN, "smtp": bool(get_smtp(db).get("enabled"))}


@router.get("/choices")
def choices(tribe_id: int | None = Query(default=None), db: Session = Depends(get_db),
            user: User = Depends(get_current_user)):
    """GET /api/admin/diffusions/choices: what the editor offers to pick for a
    scope: its squads and tribe leaders, the people one can name (of the tribe,
    or every active account for the Direction) and the personas. For a tribe
    with the Customer Success module on, ``cs`` holds what its recap offers: the
    stages, those taken by default, the CS leaders and the tribe's opening text."""
    from ..mailplan import tribe_leaders
    from ..personasconfig import get_personas
    tid = _scope(db, user, tribe_id)
    q = select(User).where(User.status == "active").order_by(User.display_name)
    if tid is not None:
        q = q.where(User.tribe_id == tid)
    squads = db.scalars(select(Squad).where(Squad.tribe_id == tid).order_by(Squad.display_order, Squad.id)
                        ).all() if tid is not None else []
    return {
        "squads": [{"id": s.id, "name": s.name} for s in squads],
        "users": [{"id": u.id, "name": u.display_name or u.email, "email": u.email} for u in db.scalars(q).all()],
        "personas": [{"key": p["key"], "label": p.get("label") or p["key"]} for p in get_personas(db)],
        "tribe_leaders": [{"id": u.id, "name": u.display_name, "email": u.email}
                          for u in (tribe_leaders(db, tid) if tid is not None else [])],
        "cs": _cs_choices(db, tid) if tid is not None and _cs_on(db) else None,
    }


def _cs_choices(db: Session, tid: int) -> dict:
    from .. import csconfig
    from ..csaccess import LEADER, leaders_of
    from ..csrecap import default_stages
    from ..generalconfig import get_general
    from ..reportcommon import _lang
    cfg = csconfig.get(db, tid)
    lang = _lang(get_general(db).get("default_lang"))
    return {"stages": [{"key": s["key"], "label": csconfig.stage_label(s, lang)} for s in cfg["stages"]],
            "default_stages": default_stages(db, tid), "intro": cfg["recap_intro"],
            "leaders": [l["display_name"] for l in leaders_of(db, tid) if l["active"] and l["kind"] == LEADER]}


@router.post("")
def create(payload: dict = Body(...), db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """POST /api/admin/diffusions: a new diffusion (body: its settings, with
    ``tribe_id``, null for the Direction). Audited."""
    from ..reportconfig import create_diffusion
    raw = payload.get("tribe_id")
    tid = _scope(db, user, int(raw) if raw is not None else None)
    cfg = create_diffusion(db, tid, _clean_payload(db, tid, payload, user))
    record_audit(db, user.id, "report_diffusion.create", entity="report_diffusion", entity_id=str(cfg["id"]),
                 detail={"tribe_id": tid, "name": cfg["name"], "enabled": cfg["enabled"]})
    db.commit()
    return cfg


@router.post("/plan")
def plan(payload: dict = Body(...), db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """POST /api/admin/diffusions/plan: who receives which mail, for the settings
    being edited (``{"cfg": {...}}``, not saved): one row per mail, the
    documents it carries, its "To" and copies (each tagged with the line of the
    settings that put them there), and the people named without an address."""
    return {"mails": _plan_rows(db, _draft(db, user, payload))}


@router.post("/preview")
def preview(payload: dict = Body(...), db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """POST /api/admin/diffusions/preview: one mail of the settings being edited
    (``{"cfg": {...}, "key": <mail key>}``, the first mail without a key), as it
    will look: subject, recipients, documents and HTML body. 404 when the
    settings send nothing."""
    from ..report import plan_preview
    out = plan_preview(db, _draft(db, user, payload), (payload or {}).get("key"))
    if out is None:
        raise HTTPException(status_code=404, detail="Aucun mail à prévisualiser")
    return out


@router.get("/{diffusion_id}")
def read(diffusion_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """GET /api/admin/diffusions/{id}: one diffusion's settings."""
    return _own(db, user, diffusion_id)


@router.put("/{diffusion_id}")
def update(diffusion_id: int, payload: dict = Body(...), db: Session = Depends(get_db),
           user: User = Depends(get_current_user)):
    """PUT /api/admin/diffusions/{id}: update a diffusion (all its settings, or
    some: ``{"enabled": false}`` pauses it). The scope and the bookkeeping
    cannot change. Audited."""
    from ..reportconfig import normalize, save_diffusion
    base = _own(db, user, diffusion_id)
    cfg = save_diffusion(db, normalize(base, _clean_payload(db, base["tribe_id"], payload, user, base)))
    record_audit(db, user.id, "report_diffusion.update", entity="report_diffusion", entity_id=str(diffusion_id),
                 detail={"tribe_id": cfg["tribe_id"], "enabled": cfg["enabled"], "weekdays": cfg["weekdays"],
                         "hour": cfg["hour"], "copies": len(cfg.get("copies") or []), "docs": cfg.get("docs")})
    db.commit()
    return cfg


@router.delete("/{diffusion_id}")
def delete(diffusion_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """DELETE /api/admin/diffusions/{id}: remove a diffusion, its "what's new"
    baselines and its history. Audited."""
    from sqlalchemy import delete as sql_delete
    from ..models import ReportSend
    from ..reportconfig import delete_diffusion
    cfg = _own(db, user, diffusion_id)
    delete_diffusion(db, diffusion_id)
    db.execute(sql_delete(ReportSend).where(ReportSend.diffusion_id == diffusion_id))
    record_audit(db, user.id, "report_diffusion.delete", entity="report_diffusion", entity_id=str(diffusion_id),
                 detail={"tribe_id": cfg["tribe_id"], "name": cfg["name"]})
    db.commit()
    return {"ok": True}


@router.get("/{diffusion_id}/history")
def read_history(diffusion_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """GET /api/admin/diffusions/{id}/history: its latest sends, newest first
    (scheduled, sent now, tests): how many mails, which were refused and why."""
    from ..report import history
    _own(db, user, diffusion_id)
    return {"sends": history(db, diffusion_id)}


@router.post("/{diffusion_id}/test")
def test(diffusion_id: int, payload: dict = Body(default=None), db: Session = Depends(get_db),
         user: User = Depends(get_current_user)):
    """POST /api/admin/diffusions/{id}/test: one of its mails (``{"key": ...}``,
    the first without), as saved, to the caller, now. 400 when SMTP is off.
    Audited."""
    from ..mail import last_error
    from ..report import plan_test
    cfg = _own(db, user, diffusion_id)
    to = user.email or ""
    if not to:
        raise HTTPException(status_code=400, detail="Votre compte n'a pas d'adresse mail")
    res = plan_test(db, cfg, to, (payload or {}).get("key"))
    if not res["smtp"]:
        raise HTTPException(status_code=400, detail="SMTP désactivé")
    record_audit(db, user.id, "report_diffusion.test", entity="report_diffusion", entity_id=str(diffusion_id),
                 detail={"tribe_id": cfg["tribe_id"], "ok": res["ok"]})
    db.commit()
    return {**res, "error": None if res["ok"] else last_error()}


@router.post("/{diffusion_id}/send-now")
def send_now(diffusion_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """POST /api/admin/diffusions/{id}/send-now: all its mails, as saved, now, out
    of its calendar. 400 when SMTP is off. Audited."""
    from ..report import send_plan_now
    cfg = _own(db, user, diffusion_id)
    res = send_plan_now(db, cfg)
    if not res["smtp"]:
        raise HTTPException(status_code=400, detail="SMTP désactivé")
    record_audit(db, user.id, "report.send_now", entity="report_diffusion", entity_id=str(diffusion_id),
                 detail={"tribe_id": cfg["tribe_id"], "sent": res["sent"]})
    db.commit()
    return res


# ----- Reporting reminder (app/reportreminder.py, docs/40) ---------------------

def _reminder_cfg(db: Session, user: User, diffusion_id: int) -> dict:
    from ..reportreminder import applies
    cfg = _own(db, user, diffusion_id)
    if not applies(cfg):
        raise HTTPException(status_code=400, detail="La relance ne concerne que le rapport d'une tribe")
    return cfg


@router.get("/{diffusion_id}/reminder")
def reminder_preview(diffusion_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """GET /api/admin/diffusions/{id}/reminder: who the reminder would reach now,
    with their squads not up to date since the last report sent (``since``), and
    the squads nobody can be reminded for (``unreached``)."""
    from ..reportreminder import cutoff, plan
    from ..models import utcnow
    cfg = _reminder_cfg(db, user, diffusion_id)
    now = utcnow()
    people, unreached = [], []
    for p in plan(db, cfg, now):
        rows = [{"squad_id": r["squad"].id, "name": r["squad"].name,
                 "last": r["last"].isoformat() if r["last"] else None} for r in p["squads"]]
        if p["user"] is None:
            unreached = rows
        else:
            people.append({"user_id": p["user"].id, "name": p["name"], "email": p["email"], "squads": rows})
    return {"since": cutoff(db, cfg, now).isoformat(), "people": people, "unreached": unreached,
            "last_reminder_day": cfg.get("last_reminder_day") or None}


@router.post("/{diffusion_id}/reminder/send-now")
def reminder_send_now(diffusion_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """POST /api/admin/diffusions/{id}/reminder/send-now: send the reminder now,
    out of its calendar (as saved). 400 when SMTP is off. Audited; the scheduled
    reminder of the day still goes out unless this one counts for it (same day)."""
    from ..models import utcnow
    from ..report import local_now
    from ..reportconfig import mark_diffusion
    from ..reportreminder import send_reminder
    from ..smtpconfig import get_smtp
    cfg = _reminder_cfg(db, user, diffusion_id)
    smtp = get_smtp(db)
    if not smtp.get("enabled"):
        raise HTTPException(status_code=400, detail="SMTP désactivé")
    now = utcnow()
    res = send_reminder(db, smtp, cfg, now, trigger="reminder")
    if res["sent"]:
        # Only the day, on the diffusion as stored now (not this copy of it).
        mark_diffusion(db, diffusion_id, last_reminder_day=local_now(now).date().isoformat())
    record_audit(db, user.id, "report.reminder_now", entity="report_diffusion", entity_id=str(diffusion_id),
                 detail={"tribe_id": cfg["tribe_id"], "sent": res["sent"], "missing": res["missing"]})
    db.commit()
    return res
