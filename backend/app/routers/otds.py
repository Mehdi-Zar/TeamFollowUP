"""OTD (On-Time Delivery): the management's commitment on the date of one jalon.

docs/41, ADR 0026. An OTD is posed by the tribe leader (or an admin) on one jalon
of their tribe; a jalon carries at most one. Its status is derived from that jalon
and the committed date (``status.otd_state``), except for the facts written on the
OTD itself: a cancellation and a declared delivery.

The OTD weighs on the squad leader's bonus, so it is **confidential**: this router
is the only place that tells anything about one, and it answers only

  * the admin and the tribe leader (their tribe), who see and write every OTD;
  * the leader and the co-leaders of the squad the OTD sits on, who see it and
    declare its delivery.

Contributors, members, other squads: nothing, not even that an OTD exists.

The OTDs of the former model (one OTD grouping several jalons, or taken by the
squad itself) are ``frozen``: they keep the status and jalons they had on the day
of the migration, and only a delivery can still be declared on them.
"""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from .. import status as st
from ..database import get_db
from ..deps import (ADMIN, TRIBE, get_current_user, leads_this_squad, led_squad_ids,
                    record_audit)
from ..generalconfig import reference_year
from ..models import Otd, RoadmapItem, Squad, Tribe, User
from ..schemas import OtdCreate, OtdDelivery, OtdUpdate

router = APIRouter(prefix="/api/otds", tags=["otds"])

NOT_FOUND = "OTD introuvable"


# ----- who sees what ----------------------------------------------------------------

def manages(user: User, tribe_id: int | None) -> bool:
    """Admin anywhere, tribe leader in their own tribe: sees and writes every OTD."""
    if user.role == ADMIN:
        return True
    return user.role == TRIBE and tribe_id is not None and tribe_id == user.tribe_id


def can_see_otds(db: Session, user: User) -> bool:
    """Whether the OTD menu exists for this person at all."""
    if user.role in (ADMIN, TRIBE):
        return True
    return db.scalar(select(Squad.id).where(Squad.id.in_(led_squad_ids(db, user))).limit(1)) is not None


def visible_filter(db: Session, user: User):
    """The SQL condition on ``Otd`` for what ``user`` may see."""
    if user.role == ADMIN:
        return Otd.id.isnot(None)
    conds = [Otd.squad_id.in_(led_squad_ids(db, user))]
    if user.role == TRIBE and user.tribe_id is not None:
        conds.append(Otd.tribe_id == user.tribe_id)
    return or_(*conds)


def _can_see(db: Session, user: User, otd: Otd) -> bool:
    if manages(user, otd.tribe_id):
        return True
    return otd.squad is not None and leads_this_squad(otd.squad, user)


def _get_visible(db: Session, user: User, otd_id: int) -> Otd:
    """The OTD, or 404 for anyone who may not see it: a 403 would confirm it exists."""
    otd = db.get(Otd, otd_id)
    if otd is None or not _can_see(db, user, otd):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return otd


def _assert_manages(user: User, tribe_id: int | None) -> None:
    if not manages(user, tribe_id):
        raise HTTPException(status_code=403, detail="Seul le tribe leader pose et modifie les OTD")


# ----- what is returned ---------------------------------------------------------------

def _iso(value):
    return value.isoformat() if value is not None else None


def otd_payload(otd: Otd, user: User | None = None, now: datetime | None = None) -> dict:
    """One OTD as the OTD menu and its exports read it."""
    state = st.otd_state(otd, now)
    jalon = otd.jalon
    initial = otd.initial_committed_date
    moved = (initial is not None and otd.committed_date is not None
             and st.day_of(initial) != st.day_of(otd.committed_date))
    out = {
        "id": otd.id, "tribe_id": otd.tribe_id, "year": otd.year,
        "label": otd.label, "description": otd.description, "budget_ref": otd.budget_ref,
        "squad_id": otd.squad_id, "squad_name": otd.squad.name if otd.squad else None,
        "committed_date": _iso(otd.committed_date),
        "initial_committed_date": _iso(initial) if moved else None,
        "shift_days": ((st.day_of(otd.committed_date) - st.day_of(initial)).days if moved else 0),
        "status": state["status"], "reasons": state["reasons"],
        "declared_status": otd.declared_status, "declared_on": _iso(otd.declared_on),
        "declared_note": otd.declared_note,
        "cancelled_at": _iso(otd.cancelled_at), "cancel_reason": otd.cancel_reason,
        "frozen": otd.frozen,
        "frozen_snapshot": otd.frozen_snapshot if otd.frozen else None,
        "jalon": None,
    }
    if jalon is not None:
        planned = st.planned_end(jalon)
        out["jalon"] = {
            "id": jalon.id, "title": jalon.title, "year": jalon.year, "quarter": jalon.quarter,
            "month": jalon.month, "status": jalon.status, "release_stage": jalon.release_stage,
            "planned_end": planned.isoformat(), "done_at": _iso(jalon.done_at),
            "initiative_tag": jalon.initiative.tag if jalon.initiative else None,
            "initiative_title": jalon.initiative.title if jalon.initiative else None,
        }
    if user is not None:
        out["can_edit"] = manages(user, otd.tribe_id)
        out["can_declare"] = out["can_edit"] or (otd.squad is not None and leads_this_squad(otd.squad, user))
    return out


def list_visible(db: Session, user: User, year: int | None = None, squad_id: int | None = None,
                 tribe_id: int | None = None) -> list[Otd]:
    """Every OTD ``user`` may see, in the order of the menu: by date, then squad."""
    q = (select(Otd).where(visible_filter(db, user))
         .options(selectinload(Otd.jalon).selectinload(RoadmapItem.initiative),
                  selectinload(Otd.squad).selectinload(Squad.co_leaders)))
    if year is not None:
        q = q.where(Otd.year == year)
    if squad_id is not None:
        q = q.where(Otd.squad_id == squad_id)
    if tribe_id is not None:
        q = q.where(Otd.tribe_id == tribe_id)
    rows = db.scalars(q).all()
    far = datetime(9999, 1, 1, tzinfo=timezone.utc)
    return sorted(rows, key=lambda o: (st._aware(o.committed_date) or far,
                                       o.squad.name if o.squad else "", o.id))


# ----- reading --------------------------------------------------------------------------

@router.get("")
def list_otds(year: int | None = Query(default=None), squad_id: int | None = Query(default=None),
              tribe_id: int | None = Query(default=None),
              db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """GET /api/otds: the OTDs the caller may see (docs/41), with the OTD rate.

    Admin and tribe leader: their whole scope. Squad leader and co-leaders: the
    squads they lead. Anyone else: an empty list (the menu does not exist for them).
    """
    year = year if year is not None else reference_year(db)
    rows = list_visible(db, user, year, squad_id, tribe_id)
    items = [otd_payload(o, user) for o in rows]
    return {"year": year, "items": items,
            "rate": st.otd_rate([i["status"] for i in items]),
            "can_create": user.role == ADMIN or (user.role == TRIBE and user.tribe_id is not None)}


@router.get("/access")
def otd_access(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """GET /api/otds/access: whether the OTD menu is shown to the caller."""
    return {"visible": can_see_otds(db, user), "manage": user.role in (ADMIN, TRIBE)}


@router.get("/candidate-jalons")
def candidate_jalons(year: int | None = Query(default=None), tribe_id: int | None = Query(default=None),
                     db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """GET /api/otds/candidate-jalons: the jalons an OTD can be posed on (no OTD yet).
    Tribe leader (their tribe) or admin."""
    year = year if year is not None else reference_year(db)
    if user.role != ADMIN:
        tribe_id = user.tribe_id
    _assert_manages(user, tribe_id if tribe_id is not None else user.tribe_id)
    q = (select(RoadmapItem).join(Squad, Squad.id == RoadmapItem.squad_id)
         .where(RoadmapItem.year == year, ~RoadmapItem.otd.has())
         .options(selectinload(RoadmapItem.initiative), selectinload(RoadmapItem.squad)))
    if tribe_id is not None:
        q = q.where(Squad.tribe_id == tribe_id)
    rows = db.scalars(q).all()
    rows.sort(key=lambda r: (r.squad.name, r.quarter, r.month or 0, r.title))
    return [{"id": r.id, "title": r.title, "squad_id": r.squad_id, "squad_name": r.squad.name,
             "year": r.year, "quarter": r.quarter, "month": r.month, "status": r.status,
             "initiative_tag": r.initiative.tag if r.initiative else None} for r in rows]


# ----- exports (the OTD menu's own, scoped like the list) -------------------------------

@router.get("/export.{fmt}")
def export_otds(fmt: str, year: int | None = Query(default=None), squad_id: int | None = Query(default=None),
                lang: str = Query(default="fr"), db: Session = Depends(get_db),
                user: User = Depends(get_current_user)):
    """GET /api/otds/export.xlsx|html|pptx: the caller's OTDs as a file. Nothing
    beyond what the list shows them (docs/41)."""
    from ..otdexport import render
    year = year if year is not None else reference_year(db)
    rows = [otd_payload(o, user) for o in list_visible(db, user, year, squad_id)]
    tribe = None
    if user.tribe_id is not None:
        tribe = db.get(Tribe, user.tribe_id)
    try:
        content, media, ext = render(fmt, rows, year, tribe.name if tribe else None, lang)
    except ValueError:
        raise HTTPException(status_code=404, detail="Format inconnu")
    headers = {"Content-Disposition": f'attachment; filename="otd-{year}.{ext}"'}
    if fmt == "html":
        headers = {}
    return Response(content=content, media_type=media, headers=headers)


@router.get("/{otd_id}")
def get_otd(otd_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """GET /api/otds/{otd_id}: one OTD (404 for anyone who may not see it)."""
    return otd_payload(_get_visible(db, user, otd_id), user)


# ----- writing (tribe leader, admin) ----------------------------------------------------

@router.post("", status_code=201)
def create_otd(payload: OtdCreate, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """POST /api/otds: commit on a jalon's date. Tribe leader of its tribe, or admin.
    One OTD per jalon (409 when it already has one). Audited."""
    jalon = db.get(RoadmapItem, payload.roadmap_item_id)
    if jalon is None:
        raise HTTPException(status_code=404, detail="Jalon introuvable")
    squad = db.get(Squad, jalon.squad_id)
    _assert_manages(user, squad.tribe_id)
    if jalon.otd is not None:
        raise HTTPException(status_code=409, detail="Ce jalon porte déjà un OTD")
    otd = Otd(tribe_id=squad.tribe_id, year=jalon.year, squad_id=squad.id, roadmap_item_id=jalon.id,
              committed_date=payload.committed_date, initial_committed_date=payload.committed_date,
              description=(payload.description or "").strip() or None,
              budget_ref=(payload.budget_ref or "").strip() or None)
    db.add(otd)
    db.flush()
    record_audit(db, user.id, "otd.create", entity="otd", entity_id=otd.id,
                 detail={"roadmap_item_id": jalon.id, "squad_id": squad.id,
                         "committed_date": _iso(payload.committed_date)})
    db.commit()
    db.refresh(otd)
    return otd_payload(otd, user)


@router.put("/{otd_id}")
def update_otd(otd_id: int, payload: OtdUpdate, db: Session = Depends(get_db),
               user: User = Depends(get_current_user)):
    """PUT /api/otds/{otd_id}: move the date, describe, cancel or restore. Tribe
    leader or admin. A frozen OTD keeps its date: it can only be cancelled. Audited."""
    otd = _get_visible(db, user, otd_id)
    _assert_manages(user, otd.tribe_id)
    data = payload.model_dump(exclude_unset=True)
    if otd.frozen and "committed_date" in data:
        raise HTTPException(status_code=409, detail="Un OTD figé garde sa date d'engagement")
    if "committed_date" in data:
        if data["committed_date"] is None:
            raise HTTPException(status_code=400, detail="La date d'engagement est obligatoire")
        otd.committed_date = data["committed_date"]
        if otd.initial_committed_date is None:
            otd.initial_committed_date = otd.committed_date
        if otd.declared_status:
            otd.declared_status = st.delivery_status(otd.declared_status, otd.declared_on, otd.committed_date)
    for key in ("description", "budget_ref"):
        if key in data:
            setattr(otd, key, (data[key] or "").strip() or None)
    if data.get("cancelled") is True:
        reason = (data.get("cancel_reason") or "").strip()
        if not reason:
            raise HTTPException(status_code=400, detail="Le motif d'annulation est obligatoire")
        otd.cancelled_at, otd.cancel_reason = datetime.now(timezone.utc), reason
    elif data.get("cancelled") is False:
        otd.cancelled_at = otd.cancel_reason = None
    record_audit(db, user.id, "otd.update", entity="otd", entity_id=otd.id,
                 detail={k: (_iso(v) if isinstance(v, datetime) else v) for k, v in data.items()})
    db.commit()
    db.refresh(otd)
    return otd_payload(otd, user)


@router.put("/{otd_id}/delivery")
def set_otd_delivery(otd_id: int, payload: OtdDelivery, db: Session = Depends(get_db),
                     user: User = Depends(get_current_user)):
    """PUT /api/otds/{otd_id}/delivery: declare the delivery. The squad's leader and
    co-leaders, the tribe leader, the admin; frozen OTDs included.

    ``delivered_on``: delivered that day, on time or late by the committed date.
    ``not_delivered``: not delivered. Neither: back to the computed status. Audited."""
    otd = _get_visible(db, user, otd_id)
    note = (payload.note or "").strip() or None
    if payload.not_delivered:
        otd.declared_status, otd.declared_on, otd.declared_note = "not_delivered", None, note
    elif payload.delivered_on is not None:
        otd.declared_on, otd.declared_note = payload.delivered_on, note
        otd.declared_status = st.delivery_status("delivered", payload.delivered_on, otd.committed_date)
    else:
        otd.declared_status = otd.declared_on = otd.declared_note = None
    record_audit(db, user.id, "otd.delivery", entity="otd", entity_id=otd.id,
                 detail={"status": otd.declared_status, "on": _iso(otd.declared_on)})
    db.commit()
    db.refresh(otd)
    return otd_payload(otd, user)


@router.delete("/{otd_id}", status_code=204)
def delete_otd(otd_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """DELETE /api/otds/{otd_id}: remove an OTD (the jalon stays). Tribe leader or
    admin. Audited."""
    otd = _get_visible(db, user, otd_id)
    _assert_manages(user, otd.tribe_id)
    record_audit(db, user.id, "otd.delete", entity="otd", entity_id=otd.id,
                 detail={"tribe_id": otd.tribe_id, "squad_id": otd.squad_id,
                         "roadmap_item_id": otd.roadmap_item_id, "frozen": otd.frozen})
    db.delete(otd)
    db.commit()
    return Response(status_code=204)
