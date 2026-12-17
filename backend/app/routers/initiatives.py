"""Initiatives: the subjects of the year of a tribe, each named by a short tag.

docs/41, ADR 0026. An initiative is transverse: jalons of any squad of the tribe
belong to it, and every jalon belongs to exactly one. Its tag (unique in the tribe
and the year, compared without case or accents) names the lane of the roadmap.

Who does what:
  * read: anyone in the tribe, with the jalons and the squads they come from;
  * create: the tribe leader, or anyone who reports for a squad of the tribe (from
    the jalon window, when the subject does not exist yet);
  * rename, merge, move a jalon to another initiative, carry over to the next year,
    delete (empty only): the tribe leader and the admin.
"""
import re
import unicodedata

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import HTMLResponse, Response
from sqlalchemy import select, update
from sqlalchemy.orm import Session, selectinload

from .. import status as st
from ..database import get_db
from ..generalconfig import reference_year
from ..deps import (ADMIN, assert_can_manage_tribe_reporting, contributed_squad_ids,
                    get_current_user, led_squad_ids, record_audit, visible_tribe_id)
from ..models import Initiative, RoadmapDependency, RoadmapItem, Squad, User
from ..schemas import (InitiativeCarry, InitiativeCreate, InitiativeMerge, InitiativeMove,
                       InitiativeOut, InitiativeUpdate)

router = APIRouter(prefix="/api/initiatives", tags=["initiatives"])

TAG_TAKEN = "Ce tag est déjà utilisé par une autre initiative de cette tribe et de cette année"


def _scope_tribe(user: User, tribe_id: int | None) -> int | None:
    """Resolve which tribe to read: admins may pass any; others are pinned."""
    if user.role == ADMIN:
        return tribe_id
    return user.tribe_id


def norm_tag(text: str) -> str:
    """A tag as compared: case and accents folded, spaces collapsed."""
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", text).strip().lower()


def tag_taken(db: Session, tribe_id: int, year: int, tag: str, except_id: int | None = None) -> bool:
    wanted = norm_tag(tag)
    rows = db.scalars(select(Initiative).where(Initiative.tribe_id == tribe_id, Initiative.year == year)).all()
    return any(norm_tag(r.tag) == wanted and r.id != except_id for r in rows)


def out(init: Initiative) -> InitiativeOut:
    """An initiative with its jalons (sorted by quarter, month, squad)."""
    jalons = sorted(init.jalons, key=lambda j: (j.year, j.quarter, j.month or 0, j.squad.name, j.title))
    return InitiativeOut.model_validate({
        "id": init.id, "tribe_id": init.tribe_id, "year": init.year, "tag": init.tag,
        "title": init.title, "description": init.description, "display_order": init.display_order,
        "is_active": init.is_active, "needs_review": bool(init.needs_review),
        "carried_from_id": init.carried_from_id,
        "carried_to_id": getattr(init, "_carried_to_id", None),
        "jalons": [{"id": j.id, "title": j.title, "squad_id": j.squad_id, "squad_name": j.squad.name,
                    "year": j.year, "quarter": j.quarter, "month": j.month, "status": j.status,
                    "release_stage": j.release_stage} for j in jalons],
        "jalon_count": len(jalons),
        "progress": st.rollup_progress(jalons),
        "squads": sorted({j.squad.name for j in jalons}),
    })


def _load(q):
    return q.options(selectinload(Initiative.jalons).selectinload(RoadmapItem.squad))


def _may_create(db: Session, user: User, tribe_id: int) -> bool:
    """Tribe leader or admin, or anyone who reports for a squad of that tribe."""
    if user.role == ADMIN or (user.role == "tribe_leader" and user.tribe_id == tribe_id):
        return True
    mine = select(Squad.id).where(Squad.tribe_id == tribe_id,
                                  Squad.id.in_(led_squad_ids(db, user))
                                  | Squad.id.in_(contributed_squad_ids(db, user)))
    return db.scalar(mine.limit(1)) is not None


TAG_EMPTY = "Le tag ne peut pas être vide"
TITLE_EMPTY = "Le titre ne peut pas être vide"


def _required(value: str, message: str) -> str:
    """A tag or title stripped, 422 with ``message`` when nothing is left (spaces only)."""
    value = (value or "").strip()
    if not value:
        raise HTTPException(status_code=422, detail=message)
    return value


def _get(db: Session, initiative_id: int) -> Initiative:
    init = db.get(Initiative, initiative_id)
    if init is None:
        raise HTTPException(status_code=404, detail="Initiative introuvable")
    return init


@router.get("", response_model=list[InitiativeOut])
def list_initiatives(tribe_id: int | None = Query(default=None), year: int | None = Query(default=None),
                     db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """GET /api/initiatives: the initiatives of the year with their jalons.

    Scope: an admin may target any ``tribe_id``; others are pinned to their tribe,
    unless they report for a squad of the ``tribe_id`` asked (a squad leader of
    another tribe's squad files its jalons under that tribe's initiatives)."""
    year = year or reference_year(db)
    if user.role == ADMIN:
        scope = _scope_tribe(user, tribe_id)
    elif tribe_id is not None and tribe_id != user.tribe_id and _may_create(db, user, tribe_id):
        scope = tribe_id
    else:
        scope = visible_tribe_id(user)
    q = _load(select(Initiative).where(Initiative.year == year)
              .order_by(Initiative.display_order, Initiative.tag))
    if scope is not None:
        q = q.where(Initiative.tribe_id == scope)
    rows = db.scalars(q).all()
    nxt = {r.carried_from_id: r.id for r in db.scalars(
        select(Initiative).where(Initiative.year == year + 1,
                                 Initiative.carried_from_id.in_([r.id for r in rows]))).all()}
    for r in rows:
        r._carried_to_id = nxt.get(r.id)
    return [out(r) for r in rows]


@router.post("", response_model=InitiativeOut, status_code=201)
def create_initiative(payload: InitiativeCreate, db: Session = Depends(get_db),
                      user: User = Depends(get_current_user)):
    """POST /api/initiatives: a new subject. Tribe leader, admin, or anyone who
    reports for a squad of the tribe (from the jalon window). Audited."""
    if not _may_create(db, user, payload.tribe_id):
        raise HTTPException(status_code=403, detail="Vous ne faites le reporting d'aucune squad de cette tribe")
    tag = _required(payload.tag, TAG_EMPTY)
    title = _required(payload.title, TITLE_EMPTY)
    if tag_taken(db, payload.tribe_id, payload.year, tag):
        raise HTTPException(status_code=409, detail=TAG_TAKEN)
    init = Initiative(tribe_id=payload.tribe_id, year=payload.year, tag=tag,
                      title=title, description=(payload.description or "").strip() or None,
                      display_order=payload.display_order)
    db.add(init)
    db.flush()
    record_audit(db, user.id, "initiative.create", entity="initiative", entity_id=init.id,
                 detail={"tribe_id": init.tribe_id, "year": init.year, "tag": init.tag})
    db.commit()
    return out(db.scalar(_load(select(Initiative).where(Initiative.id == init.id))))


@router.put("/{initiative_id}", response_model=InitiativeOut)
def update_initiative(initiative_id: int, payload: InitiativeUpdate, db: Session = Depends(get_db),
                      user: User = Depends(get_current_user)):
    """PUT /api/initiatives/{initiative_id}: rename, describe. Tribe leader or admin.
    Saving marks it reviewed (the migration banner). Audited."""
    init = _get(db, initiative_id)
    assert_can_manage_tribe_reporting(user, init.tribe_id)
    data = payload.model_dump(exclude_unset=True)
    if "tag" in data and data["tag"] is not None:
        tag = _required(data["tag"], TAG_EMPTY)
        if tag_taken(db, init.tribe_id, init.year, tag, except_id=init.id):
            raise HTTPException(status_code=409, detail=TAG_TAKEN)
        init.tag = tag
    if data.get("title") is not None:
        init.title = _required(data["title"], TITLE_EMPTY)
    if "description" in data:
        init.description = (data["description"] or "").strip() or None
    for key in ("display_order", "is_active"):
        if data.get(key) is not None:
            setattr(init, key, data[key])
    init.needs_review = False
    record_audit(db, user.id, "initiative.update", entity="initiative", entity_id=init.id, detail=data)
    db.commit()
    return out(db.scalar(_load(select(Initiative).where(Initiative.id == init.id))))


@router.post("/{initiative_id}/merge", response_model=InitiativeOut)
def merge_initiative(initiative_id: int, payload: InitiativeMerge, db: Session = Depends(get_db),
                     user: User = Depends(get_current_user)):
    """POST /api/initiatives/{id}/merge: move every jalon into ``into_id`` (same
    tribe and year), then delete this one. Tribe leader or admin. Audited."""
    src = _get(db, initiative_id)
    dst = _get(db, payload.into_id)
    assert_can_manage_tribe_reporting(user, src.tribe_id)
    if src.id == dst.id or (src.tribe_id, src.year) != (dst.tribe_id, dst.year):
        raise HTTPException(status_code=400,
                            detail="On ne fusionne que deux initiatives différentes de la même tribe et de la même année")
    moved = [j.id for j in src.jalons]
    # Moved in SQL, then the collection forgotten: deleting ``src`` with its jalons
    # still loaded would have the ORM null their initiative (NOT NULL, refused).
    db.execute(update(RoadmapItem).where(RoadmapItem.initiative_id == src.id).values(initiative_id=dst.id))
    db.execute(update(Initiative).where(Initiative.carried_from_id == src.id).values(carried_from_id=dst.id))
    db.flush()
    db.expire(src)
    db.expire(dst)
    record_audit(db, user.id, "initiative.merge", entity="initiative", entity_id=dst.id,
                 detail={"from": src.id, "from_tag": src.tag, "jalon_ids": moved})
    db.delete(src)
    db.commit()
    return out(db.scalar(_load(select(Initiative).where(Initiative.id == dst.id))))


@router.post("/{initiative_id}/jalons", response_model=InitiativeOut)
def move_jalons(initiative_id: int, payload: InitiativeMove, db: Session = Depends(get_db),
                user: User = Depends(get_current_user)):
    """POST /api/initiatives/{id}/jalons: attach the given jalons to this initiative.

    Reassigns jalons filed under the wrong subject, one at a time from the
    Initiatives menu. Every jalon must already belong to an initiative of the same
    tribe and year. Tribe leader or admin. Audited."""
    dst = _get(db, initiative_id)
    assert_can_manage_tribe_reporting(user, dst.tribe_id)
    items = db.scalars(select(RoadmapItem).where(RoadmapItem.id.in_(payload.jalon_ids))).all()
    if len(items) != len(set(payload.jalon_ids)):
        raise HTTPException(status_code=404, detail="Jalon introuvable")
    moved = []
    for item in items:
        src = db.get(Initiative, item.initiative_id)
        if src is None or src.tribe_id != dst.tribe_id or item.year != dst.year:
            raise HTTPException(status_code=400,
                                detail="Un jalon ne change que pour une initiative de la même tribe et de la même année")
        if src.id != dst.id:
            moved.append({"id": item.id, "from": src.id, "from_tag": src.tag})
            item.initiative_id = dst.id
    if moved:
        record_audit(db, user.id, "initiative.move_jalons", entity="initiative", entity_id=dst.id,
                     detail={"tag": dst.tag, "jalons": moved})
    db.commit()
    db.expire_all()
    return out(db.scalar(_load(select(Initiative).where(Initiative.id == dst.id))))


_COPIED = ("title", "release_stage", "release_stage_other", "description", "success_criteria",
           "user_benefit", "dependencies", "dependency_kind", "dependency_squad_id",
           "dependency_tribe_id", "risks", "owner", "squad_id", "nature")


@router.post("/{initiative_id}/carry", response_model=InitiativeOut, status_code=201)
def carry_initiative(initiative_id: int, payload: InitiativeCarry, db: Session = Depends(get_db),
                     user: User = Depends(get_current_user)):
    """POST /api/initiatives/{id}/carry: the same subject next year (tag, title,
    description, a link back). With ``copy_open_jalons`` every jalon not done is
    copied into Q1 of the next year; the original stays in its year with its
    status. Tribe leader or admin. Audited."""
    src = _get(db, initiative_id)
    assert_can_manage_tribe_reporting(user, src.tribe_id)
    year = src.year + 1
    if db.scalar(select(Initiative).where(Initiative.carried_from_id == src.id)) is not None:
        raise HTTPException(status_code=409, detail="Cette initiative est déjà reconduite sur l'année suivante")
    if tag_taken(db, src.tribe_id, year, src.tag):
        raise HTTPException(status_code=409, detail=TAG_TAKEN)
    nxt = Initiative(tribe_id=src.tribe_id, year=year, tag=src.tag, title=src.title,
                     description=src.description, display_order=src.display_order,
                     carried_from_id=src.id)
    db.add(nxt)
    db.flush()
    copied = []
    copies: dict[int, RoadmapItem] = {}
    if payload.copy_open_jalons:
        for j in src.jalons:
            if j.status == "done":
                continue
            c = RoadmapItem(year=year, quarter=1, month=None, initiative_id=nxt.id,
                            status=j.status,
                            **{k: getattr(j, k) for k in _COPIED})
            c.deps = [RoadmapDependency(position=d.position, kind=d.kind, squad_id=d.squad_id,
                                        tribe_id=d.tribe_id, jalon_id=d.jalon_id, text=d.text)
                      for d in j.deps]
            db.add(c)
            copied.append(j.id)
            copies[j.id] = c
    if copies:
        # The link follows the jalon carried over (docs/42): a copy waits on the
        # copy of what it waited on, and every open jalon that waited on the
        # original now waits on its continuation.
        db.flush()
        for c in copies.values():
            for d in c.deps:
                if d.kind == "jalon" and d.jalon_id in copies:
                    d.jalon_id = copies[d.jalon_id].id
        waiting = db.scalars(select(RoadmapDependency).where(
            RoadmapDependency.kind == "jalon", RoadmapDependency.jalon_id.in_(list(copies)))).all()
        for d in waiting:
            if d.item is not None and d.item.status != "done" and d.item.id not in copies:
                d.jalon_id = copies[d.jalon_id].id
    record_audit(db, user.id, "initiative.carry", entity="initiative", entity_id=nxt.id,
                 detail={"from": src.id, "year": year, "copied_jalon_ids": copied})
    db.commit()
    return out(db.scalar(_load(select(Initiative).where(Initiative.id == nxt.id))))


@router.delete("/{initiative_id}", status_code=204)
def delete_initiative(initiative_id: int, db: Session = Depends(get_db),
                      user: User = Depends(get_current_user)):
    """DELETE /api/initiatives/{initiative_id}: only an empty initiative (409 while
    jalons belong to it: merge it instead). Tribe leader or admin. Audited."""
    init = _get(db, initiative_id)
    assert_can_manage_tribe_reporting(user, init.tribe_id)
    if init.jalons:
        raise HTTPException(status_code=409,
                            detail="Cette initiative a des jalons : fusionnez-la dans une autre plutôt que de la supprimer")
    record_audit(db, user.id, "initiative.delete", entity="initiative", entity_id=init.id,
                 detail={"tribe_id": init.tribe_id, "tag": init.tag})
    db.delete(init)
    db.commit()
    return Response(status_code=204)


@router.get("/report.html", response_class=HTMLResponse)
def initiatives_html(tribe_id: int | None = Query(default=None), year: int | None = Query(default=None),
                     lang: str | None = Query(default=None),
                     db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """GET /api/initiatives/report.html: flat initiatives list as a standalone
    page. Any authenticated user; scoped like the list endpoint (admins may target
    a tribe, others are pinned)."""
    from ..report import build_initiative_list, render_initiatives_html
    year = year or reference_year(db)
    scope = _scope_tribe(user, tribe_id) if user.role == "admin" else visible_tribe_id(user)
    # The instance's language when the page does not say: it was always French.
    from ..generalconfig import get_general
    lang = lang or get_general(db).get("default_lang") or "fr"
    data = build_initiative_list(db, scope, year, lang)
    return HTMLResponse(render_initiatives_html(data, lang=lang, standalone=True))


@router.get("/report.pptx")
def initiatives_pptx(tribe_id: int | None = Query(default=None), year: int | None = Query(default=None),
                     lang: str | None = Query(default=None),
                     template_id: int | None = Query(default=None),
                     db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """GET /api/initiatives/report.pptx: flat initiatives list as a branded deck.

    Any authenticated user; scoped like the list endpoint. Returns 501 if
    python-pptx is not installed."""
    from ..report import build_initiative_list, render_initiatives_pptx
    year = year or reference_year(db)
    scope = _scope_tribe(user, tribe_id) if user.role == "admin" else visible_tribe_id(user)
    # The instance's language when the page does not say: it was always French.
    from ..generalconfig import get_general
    lang = lang or get_general(db).get("default_lang") or "fr"
    data = build_initiative_list(db, scope, year, lang)
    from .. import exportstore
    try:
        payload, filename, _m = exportstore.render(
            db, user, "initiatives", {"initiatives": lambda: data},
            chain=exportstore.chain_for(db, tribe_id=scope), lang=lang,
            scope_name=data.get("scope_name", ""), year=data["year"], template_id=template_id, legacy_name=f'initiatives_{data["year"]}.pptx')
    except ImportError:
        raise HTTPException(status_code=501, detail="Génération PPTX indisponible (python-pptx non installé)")
    except LookupError:
        raise HTTPException(status_code=404, detail="Modèle introuvable")
    db.commit()
    # Buffered artifact → plain Response so Content-Length is set (not chunked).
    return Response(
        content=payload,
        media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
