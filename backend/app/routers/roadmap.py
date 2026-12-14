"""Roadmap milestone (jalon) endpoints (prefix ``/api/roadmap-items``).

A jalon is a deliverable of one initiative (mandatory, same tribe and year),
planned in a quarter and, when known, a month of that quarter (docs/41). The
whole router is gated by the ``squad_content``/``roadmap`` module.

Access model: all mutations require ``require_writer`` and, per jalon, that the
caller reports for the owning squad (``assert_reports_for_squad``: leader,
co-leader, contributor, admin). The OTD a jalon may carry is not set here: it is
the tribe leader's, in the OTD menu, and nothing here tells it. A jalon that
carries an OTD cannot be deleted. Mutations are audited and emit
``notify_change(..., "roadmap", ...)``.
"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import (assert_can_read_squad, assert_reports_for_squad, get_current_user, record_audit,
                    require_module, require_writer, update_data)
from ..changenotify import notify_change
from ..models import RoadmapItem, Squad, User
from ..schemas import JalonRefOut, RoadmapItemCreate, RoadmapItemOut, RoadmapItemUpdate
from ..serializers import roadmap_item_out

router = APIRouter(prefix="/api/roadmap-items", tags=["roadmap"],
                   dependencies=[Depends(require_module("squad_content", "roadmap"))])




def _check_dependency_target(db: Session, item: RoadmapItem) -> None:
    """The squad or tribe a milestone depends on must exist (the foreign key
    otherwise failed as a 500). Called after _normalize_dependency."""
    from ..models import Tribe
    # No autoflush: on an update the item is already dirty with the unknown id.
    with db.no_autoflush:
        if item.dependency_squad_id is not None and db.get(Squad, item.dependency_squad_id) is None:
            raise HTTPException(status_code=400, detail="Squad de dépendance introuvable")
        if item.dependency_tribe_id is not None and db.get(Tribe, item.dependency_tribe_id) is None:
            raise HTTPException(status_code=400, detail="Tribe de dépendance introuvable")


def _normalize_dependency(item: RoadmapItem) -> None:
    """Keep only the reference matching the chosen dependency kind (clear the others)."""
    kind = item.dependency_kind
    if kind == "squad":
        item.dependency_tribe_id = None
    elif kind == "tribe":
        item.dependency_squad_id = None
    else:  # text or none
        item.dependency_squad_id = None
        item.dependency_tribe_id = None
        if kind not in ("text", None):
            item.dependency_kind = None


def _normalize_stage(item: RoadmapItem) -> None:
    """« Autre » se nomme; les autres phases n'ont pas de libelle libre."""
    if item.release_stage == "OT":
        item.release_stage_other = (item.release_stage_other or "").strip() or None
        if not item.release_stage_other:
            raise HTTPException(status_code=422, detail="Précisez le type du jalon (phase « Autre »)")
    else:
        item.release_stage_other = None


def _check_initiative(db: Session, item: RoadmapItem) -> None:
    """The jalon's initiative exists, in the squad's tribe and the jalon's year."""
    from ..models import Initiative
    with db.no_autoflush:
        init = db.get(Initiative, item.initiative_id) if item.initiative_id is not None else None
        squad = db.get(Squad, item.squad_id)
    if init is None:
        raise HTTPException(status_code=400, detail="Initiative introuvable")
    if squad is None or init.tribe_id != squad.tribe_id:
        raise HTTPException(status_code=400, detail="Cette initiative n'est pas de la tribe de la squad")
    if init.year != item.year:
        raise HTTPException(status_code=400, detail="Cette initiative n'est pas de l'année du jalon")


def _check_month(item: RoadmapItem) -> None:
    """A month, when given, falls inside the jalon's quarter."""
    if item.month is not None and (item.month - 1) // 3 + 1 != item.quarter:
        raise HTTPException(status_code=422, detail="Le mois n'est pas dans le trimestre du jalon")


MAX_DEPENDENCIES = 20


def set_dependencies(db: Session, item: RoadmapItem, entries) -> None:
    """Replace the milestone's dependencies, in order, without duplicates, and
    mirror the first one in the single dependency_* columns. A squad or tribe that
    does not exist is refused (400), as for the single dependency."""
    from ..models import RoadmapDependency, Tribe
    clean, seen = [], set()
    for e in entries or []:
        e = e.model_dump() if hasattr(e, "model_dump") else dict(e)
        kind = e.get("kind")
        if kind == "squad" and e.get("squad_id"):
            key, row = ("squad", int(e["squad_id"])), {"kind": "squad", "squad_id": int(e["squad_id"])}
            if row["squad_id"] == item.squad_id:
                continue                      # a milestone does not wait on its own squad
            with db.no_autoflush:
                if db.get(Squad, row["squad_id"]) is None:
                    raise HTTPException(status_code=400, detail="Squad de dépendance introuvable")
        elif kind == "tribe" and e.get("tribe_id"):
            key, row = ("tribe", int(e["tribe_id"])), {"kind": "tribe", "tribe_id": int(e["tribe_id"])}
            with db.no_autoflush:
                if db.get(Tribe, row["tribe_id"]) is None:
                    raise HTTPException(status_code=400, detail="Tribe de dépendance introuvable")
        elif kind == "jalon" and e.get("jalon_id"):
            jid = int(e["jalon_id"])
            if jid == item.id:
                continue                      # a jalon does not wait on itself
            with db.no_autoflush:
                target = db.get(RoadmapItem, jid)
            if target is None:
                raise HTTPException(status_code=400, detail="Jalon de dépendance introuvable")
            key, row = ("jalon", jid), {"kind": "jalon", "jalon_id": jid,
                                         "label": f"{target.title} ({target.squad.name if target.squad else '?'})"}
        elif kind == "text" and (e.get("text") or "").strip():
            txt = e["text"].strip()[:500]
            key, row = ("text", txt.lower()), {"kind": "text", "text": txt}
        else:
            continue
        if key in seen:
            continue
        seen.add(key)
        clean.append(row)
    if len(clean) > MAX_DEPENDENCIES:
        raise HTTPException(status_code=422, detail="20 dépendances au plus par jalon")
    from ..jalondeps import creates_cycle
    with db.no_autoflush:
        if creates_cycle(db, item.id, [r["jalon_id"] for r in clean if r["kind"] == "jalon"]):
            raise HTTPException(status_code=422,
                                detail="Boucle de dépendances : un des jalons choisis attend déjà celui-ci")
    item.deps = [RoadmapDependency(position=i, kind=r["kind"], squad_id=r.get("squad_id"),
                                   tribe_id=r.get("tribe_id"), jalon_id=r.get("jalon_id"),
                                   text=r.get("text")) for i, r in enumerate(clean)]
    # The single dependency_* columns predate the list and know no jalon kind:
    # a first dependency on a jalon is mirrored there as its label, in text.
    first = clean[0] if clean else None
    legacy_kind = (first["kind"] if first["kind"] != "jalon" else "text") if first else None
    item.dependency_kind = legacy_kind
    item.dependency_squad_id = first.get("squad_id") if first else None
    item.dependency_tribe_id = first.get("tribe_id") if first else None
    item.dependencies = (first.get("text") if first["kind"] == "text" else first.get("label")) \
        if first and legacy_kind == "text" else None


def _single_to_list(item: RoadmapItem) -> list[dict]:
    """The single dependency_* fields as a one-entry list (older clients)."""
    if item.dependency_kind == "squad" and item.dependency_squad_id:
        return [{"kind": "squad", "squad_id": item.dependency_squad_id}]
    if item.dependency_kind == "tribe" and item.dependency_tribe_id:
        return [{"kind": "tribe", "tribe_id": item.dependency_tribe_id}]
    if (item.dependencies or "").strip():
        return [{"kind": "text", "text": item.dependencies}]
    return []


@router.post("", response_model=RoadmapItemOut, status_code=201)
def create_item(payload: RoadmapItemCreate, db: Session = Depends(get_db),
                user: User = Depends(require_writer)):
    """POST /api/roadmap-items: create a milestone (201).

    Writer who reports for the target squad (``assert_reports_for_squad``). The
    dependency reference is normalized before insert. Audited, then ``notify_change(..., "roadmap", ...)``."""
    if db.get(Squad, payload.squad_id) is None:
        raise HTTPException(status_code=404, detail="Squad introuvable")
    assert_reports_for_squad(db, user, payload.squad_id)
    fields = payload.model_dump()
    dep_list = fields.pop("dependency_list", None)
    item = RoadmapItem(**fields)
    _check_initiative(db, item)
    _check_month(item)
    _normalize_stage(item)
    _normalize_dependency(item)
    _check_dependency_target(db, item)
    set_dependencies(db, item, payload.dependency_list if dep_list is not None else _single_to_list(item))
    db.add(item)
    db.flush()
    record_audit(db, user.id, "roadmap.create", entity="roadmap_item", entity_id=item.id,
                 detail={"squad_id": item.squad_id, "year": item.year, "quarter": item.quarter, "title": item.title})
    db.commit()
    db.refresh(item)
    notify_change(item.squad_id, "roadmap", user, item.year)
    return roadmap_item_out(item)


@router.put("/{item_id}", response_model=RoadmapItemOut)
def update_item(item_id: int, payload: RoadmapItemUpdate, db: Session = Depends(get_db),
                user: User = Depends(require_writer)):
    """PUT /api/roadmap-items/{item_id}: update a milestone.

    Writer who leads the milestone's squad only. Dependency fields are re-
    normalized when they are part of the update. Audited, then ``notify_change(..., "roadmap", ...)``."""
    item = db.get(RoadmapItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Jalon introuvable")
    assert_reports_for_squad(db, user, item.squad_id)
    data = update_data(payload, RoadmapItem)
    dep_list = data.pop("dependency_list", None) if "dependency_list" in data else None
    for k, v in data.items():
        setattr(item, k, v)
    if "release_stage" in data or "release_stage_other" in data:
        _normalize_stage(item)
    if dep_list is not None:
        set_dependencies(db, item, payload.dependency_list)
        data["dependency_list"] = [{k: v for k, v in d.items() if v is not None} for d in dep_list]
    elif "dependency_kind" in data or "dependency_squad_id" in data or "dependency_tribe_id" in data \
            or "dependencies" in data:
        _normalize_dependency(item)
        _check_dependency_target(db, item)
        set_dependencies(db, item, _single_to_list(item))
    if "year" in data or "initiative_id" in data:
        _check_initiative(db, item)
        if item.otd is not None and item.otd.year != item.year:
            # The OTD menu filters by year: the commitment follows its jalon.
            item.otd.year = item.year
    if "month" in data or "quarter" in data:
        if ("quarter" in data and "month" not in data and item.month is not None
                and (item.month - 1) // 3 + 1 != item.quarter):
            item.month = None            # moved to another quarter: the month no longer holds
        _check_month(item)
    record_audit(db, user.id, "roadmap.update", entity="roadmap_item", entity_id=item.id, detail=data)
    db.commit()
    db.refresh(item)
    notify_change(item.squad_id, "roadmap", user, item.year)
    return roadmap_item_out(item)


@router.delete("/{item_id}", status_code=204)
def delete_item(item_id: int, db: Session = Depends(get_db), user: User = Depends(require_writer)):
    """DELETE /api/roadmap-items/{item_id}: delete a milestone (204).

    Writer who leads the milestone's squad only. Audited, then
    ``notify_change(..., "roadmap", ...)``."""
    item = db.get(RoadmapItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Jalon introuvable")
    assert_reports_for_squad(db, user, item.squad_id)
    if item.otd is not None:
        # Said without naming the OTD to whoever may not see it: deleting would
        # erase a commitment that weighs on a bonus (docs/41).
        raise HTTPException(status_code=409,
                            detail="Ce jalon porte un engagement : le tribe leader doit d'abord le retirer")
    sq_id, yr = item.squad_id, item.year
    # The jalons that waited on this one keep the fact, as text (docs/42).
    from ..jalondeps import detach_before_delete
    turned = detach_before_delete(db, item)
    record_audit(db, user.id, "roadmap.delete", entity="roadmap_item", entity_id=item.id,
                 detail={"squad_id": item.squad_id, "dependencies_to_text": turned})
    db.delete(item)
    db.commit()
    notify_change(sq_id, "roadmap", user, yr)


def _ref(r, late: bool = False) -> JalonRefOut:
    sq = r.squad
    return JalonRefOut(id=r.id, title=r.title, squad_id=r.squad_id,
                       squad_name=sq.name if sq else None,
                       tribe_name=sq.tribe.name if sq is not None and sq.tribe is not None else None,
                       initiative_tag=r.initiative.tag if r.initiative is not None else None,
                       year=r.year, quarter=r.quarter, month=r.month, status=r.status,
                       nature=r.nature, late=late)


@router.get("/pickable", response_model=list[JalonRefOut])
def pickable_jalons(year: int, exclude_id: int | None = None, db: Session = Depends(get_db),
                    user: User = Depends(require_writer)):
    """GET /api/roadmap-items/pickable?year=: the jalons one can wait on (docs/42).

    Every tribe, the year asked and the years around it (a prerequisite may land
    the year before; a jalon carried over keeps its links). ``exclude_id`` leaves
    the jalon being edited out. Writers only: it serves the jalon form."""
    from sqlalchemy.orm import selectinload
    rows = db.scalars(select(RoadmapItem).where(
        RoadmapItem.year.between(year - 1, year + 1),
    ).options(selectinload(RoadmapItem.squad).selectinload(Squad.tribe),
              selectinload(RoadmapItem.initiative))).all()
    out = [_ref(r) for r in rows if r.id != exclude_id]
    out.sort(key=lambda j: ((j.tribe_name or "").lower(), (j.squad_name or "").lower(),
                            j.year, j.quarter, j.month or 0, j.title.lower()))
    return out


@router.get("/{item_id}/dependents", response_model=list[JalonRefOut])
def jalon_dependents(item_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """GET /api/roadmap-items/{item_id}/dependents: the jalons waiting on this
    one, each with ``late`` when this jalon does not hold for it (docs/42)."""
    from ..jalondeps import dep_late, dependents_of
    item = db.get(RoadmapItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Jalon introuvable")
    assert_can_read_squad(user, item.squad)
    return [_ref(r, late=r.status != "done" and dep_late(r, item)) for r in dependents_of(db, item.id)]
