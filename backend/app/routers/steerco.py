"""Steerco (steering committee) - monthly platform snapshots + consolidated one-pager.

The reporting unit is the **platform**, not the squad: the committee looks at one
slide per platform, and a platform can be served by several squads (Sovereign Platform is fed
by Managed Services and Sovereign LZ). Each month a platform reports one **snapshot**
(KPI counts, the month's SLA per COTS, the month's incident count, plus events).
Snapshots accumulate one per (platform, period), so the charts (January to December
of the report year) and the year-average SLA row are **computed** from the year's
snapshots - no need to re-enter history every time. The charts therefore always
start in January. For the first report a backfill endpoint seeds past months in one
shot (grid / paste-from-Excel in the UI).

Since 4.0 (ADR 0018) the Steerco is a topic of its own, with its own menu: the
tribe's **Steerco leaders** (the tribe leader by default, plus anyone designated,
see ``app/steercoaccess.py``) declare the platforms, enter every figure, validate
the months and send the pack. Readers (the ``steerco`` persona capability) preview
and export. A month is a draft until validated; a validated month is read-only and
reopening it needs a reason.

Leadership reads/export a KPI one-pager per platform (HTML / PPTX), rendered in the
requested language (default English). Gated by the optional ``steerco`` module.

Stored snapshot shape (``SteercoEntry.data``), see frontend/src/steerco.ts:
    {"kpis":[{label,value}], "sla":{"services":[...],"cells":[{v}]},
     "incidents": <number>, "last_events":[...], "next_events":[...]}

It is positional against the template: ``data["kpis"][i]`` holds the value of
``template["kpis"][i]``. Only raw values are entered. The KPI variation vs M-1
(``trend`` / ``delta``) and the SLA colour (``s``) are recomputed at render time from
the numbers themselves, see ``_kpi_change`` and ``_sla_status``.
"""
import io
import math
import re
from html import escape

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from fastapi.responses import HTMLResponse, Response
from sqlalchemy import or_
from sqlalchemy.orm import Session

from datetime import datetime, timezone

from fastapi import File, UploadFile

from .. import platforms as plat
from .. import pptxtpl
from .. import steercoaccess as acc
from ..database import get_db
from ..deps import get_current_user, record_audit, require_module
from ..models import KeyMessage, Platform, SteercoContributor, SteercoEntry, SteercoLeader, Squad, Tribe, User
from ..reportcommon import wrap_lines

router = APIRouter(prefix="/api/steerco", tags=["steerco"],
                   dependencies=[Depends(require_module("steerco"))])

NAVY = "#0B2545"
SLA_CLASS = {"ok": "b-ok", "warn": "b-warn", "ko": "b-ko"}
# Event severity (entered on each event, in the wizard or the Excel): tints the type
# chip so a critical event reads at a glance. Same palette as the SLA statuses.
SEV_BG = {"red": "#F7E0E0", "amber": "#FBF0D9", "green": "#E4F3EA", "ice": "#E8F0FE"}
SEV_FG = {"red": "#B42318", "amber": "#9C7212", "green": "#027A48", "ice": "#13315C"}
TREND_CLASS = {"up": "up", "down": "down", "flat": "flat"}
TREND_ARROW = {"up": "▲", "down": "▼", "flat": "▬"}
# Les couleurs des courbes KPI, dans cet ordre et jamais recyclees.
#
# Les deux premieres tenaient du meme bleu marine (#0B2545 et #13315C, ecart 5,5
# sur 100): deux courbes de la meme squad etaient litteralement de la meme couleur,
# et la legende restait le seul moyen de les distinguer. Un gris-bleu pale et un
# ambre clair passaient par ailleurs sous le rapport de contraste de 3 pour 1 sur
# fond blanc, donc s'effacaient au videoprojecteur.
#
# Celles-ci sont choisies par calcul et non a l'oeil, sur fond blanc:
#   - pire ecart entre deux couleurs voisines 25,9, et 17,7 en vision deficiente
#     (protanopie, deuteranopie), pour une cible de 8;
#   - pire ecart entre deux couleurs quelconques 13,8, contre 5,5 auparavant;
#   - les six au-dessus du plancher de chroma, dans la bande de clarte, et toutes
#     au-dessus de 3 pour 1 de contraste.
#
# Elles s'ecartent aussi des couleurs de sante (vert, ambre, rouge des SLA, rouge
# des incidents) d'au moins 10: sur cette page, ces trois-la veulent dire quelque
# chose, et une courbe ne doit pas avoir l'air de le dire aussi.
SERIES_COLORS = ["#248FCC", "#B6770B", "#7C41AE", "#199E6E", "#175CD3", "#A72A6A"]

# Le corps du texte de la slide: voir pptxtpl.FONT_SCALE.
_fs = pptxtpl.font_size

# Fixed labels of the one-pager, per language (default English). Data (KPI labels,
# service names, event text) is user-entered and rendered as-is.
I18N = {
    "en": {
        "months": ["January", "February", "March", "April", "May", "June", "July",
                   "August", "September", "October", "November", "December"],
        "key_figures": "KPI",
        "sla": "SLA", "sla_sub": "incidents &amp; SwF (by COTS)",
        "kpi_chart": "KPI trend", "kpi_chart_sub": "{year}",
        "axis_left": "left axis", "axis_right": "right axis",
        "inc_chart": "Incidents", "inc_chart_sub": "{year}",
        "period": "Period", "current": "Current month", "trailing": "Annual average",
        "last_events": "Last events", "next_events": "Next events",
        "no_kpi": "No KPI yet.", "no_sla": "No SLA data.", "no_data": "No data.",
        "no_event": "No event.", "no_squads": "No Steerco-enabled platform in your scope.",
        "not_filled": "Not filled in for {month}.", "expected_from": "Expected from: {names}.",
        "more_events": "+{n} more", "more_events_one": "+1 more",
        "more_next": "+{n} more on the next slide", "more_next_one": "+1 more on the next slide",
        "detail_title": "{name}: details", "continued": "continued",
        "h_name": "Indicator", "h_value": "Value", "h_change": "Change", "h_service": "Service",
        "h_date": "Date", "h_type": "Type", "h_event": "Event",
        "current_short": "Month", "trailing_short": "Year",
        "revised": "revised on {date}",
    },
    "fr": {
        "months": ["janvier", "février", "mars", "avril", "mai", "juin", "juillet",
                   "août", "septembre", "octobre", "novembre", "décembre"],
        "key_figures": "KPI",
        "sla": "SLA", "sla_sub": "incidents &amp; SwF (par COTS)",
        "kpi_chart": "Évolution KPI", "kpi_chart_sub": "{year}",
        "axis_left": "axe gauche", "axis_right": "axe droit",
        "inc_chart": "Incidents", "inc_chart_sub": "{year}",
        "period": "Période", "current": "Mois en cours", "trailing": "Moyenne annuelle",
        "last_events": "Derniers évènements", "next_events": "Prochains évènements",
        "no_kpi": "Aucun KPI renseigné.", "no_sla": "Aucune donnée SLA.", "no_data": "Aucune donnée.",
        "no_event": "Aucun évènement.", "no_squads": "Aucune plateforme Steerco activée dans votre périmètre.",
        "not_filled": "Non renseigné pour {month}.", "expected_from": "Attendu de : {names}.",
        "more_events": "+{n} autres", "more_events_one": "+1 autre",
        "more_next": "+{n} autres en slide suivante", "more_next_one": "+1 autre en slide suivante",
        "detail_title": "{name} : détail", "continued": "suite",
        "h_name": "Indicateur", "h_value": "Valeur", "h_change": "Évolution", "h_service": "Service",
        "h_date": "Date", "h_type": "Type", "h_event": "Évènement",
        "current_short": "Mois", "trailing_short": "Année",
        "revised": "révisé le {date}",
    },
}


def _cut(text: str, n: int) -> str:
    """Cut to n characters on a word, with an ellipsis (PowerPoint adds none)."""
    text = (text or "").strip()
    if len(text) <= n:
        return text
    head = text[:max(1, n - 1)]
    if " " in head[n // 2:]:
        head = head.rsplit(" ", 1)[0]
    return head.rstrip(" ,;:.") + "…"


def _cut_mid(text: str, n: int) -> str:
    """Cut in the middle, keeping the end. Labels that share a long start
    (« Indicateur supplementaire 3 », « ... 4 ») all read « Indicateur… » when cut
    at the end; their end is what tells them apart."""
    text = " ".join((text or "").split())
    n = max(5, n)
    if len(text) <= n:
        return text
    tail = (n - 1) * 3 // 5
    head = n - 1 - tail
    return text[:head].rstrip() + "…" + text[-tail:].lstrip()


def _cut_labels(labels: list[str], n: int) -> list[str]:
    """Cut each label to n characters: at the end, as usual, except the labels
    that would then read the same; those are cut in the middle, keeping the end
    that tells them apart. « Cloud Users » stays « Cloud… », not « Clou…sers »."""
    ends = [_cut(str(t or ""), max(4, n)) for t in labels]
    seen: dict[str, int] = {}
    for e in ends:
        seen[e] = seen.get(e, 0) + 1
    return [_cut_mid(str(t or ""), n) if seen[e] > 1 and e != str(t or "").strip() else e
            for t, e in zip(labels, ends)]


def _lang(v: str | None) -> str:
    return "fr" if (v or "").lower().startswith("fr") else "en"


# --------------------------------------------------------------------------
# Access: who reads, who runs (app/steercoaccess.py)
# --------------------------------------------------------------------------

READER = acc.reader_dep()
RUNNER = acc.runner_dep()
EDITOR = acc.editor_dep()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _readable_platforms(db: Session, user: User, tribe_id: int | None = None) -> list[Platform]:
    q = db.query(Platform)
    ids = acc.readable_tribe_ids(db, user)
    if ids is not None:
        # A contributor also sees the platforms they fill in, and those only.
        mine = acc.contributed_platform_ids(db, user)
        q = q.filter(or_(Platform.tribe_id.in_(ids or [-1]), Platform.id.in_(mine or [-1])))
    if tribe_id is not None:
        q = q.filter(Platform.tribe_id == tribe_id)
    return q.order_by(Platform.display_order, Platform.name).all()


def _readable_platform(db: Session, user: User, platform_id: int) -> Platform:
    """The platform, or a 404 that says nothing about other tribes' platforms."""
    platform = db.get(Platform, platform_id)
    ids = acc.readable_tribe_ids(db, user)
    if platform is None or (ids is not None and platform.tribe_id not in ids
                            and platform.id not in acc.contributed_platform_ids(db, user)):
        raise HTTPException(status_code=404, detail="Plateforme introuvable")
    return platform


def _run_platform(db: Session, user: User, platform_id: int) -> Platform:
    """A platform the caller runs: 404 when it cannot even read it, 403 when it
    reads but does not run it."""
    platform = _readable_platform(db, user, platform_id)
    acc.ensure_runs(db, user, platform.tribe_id)
    return platform


def _edit_platform(db: Session, user: User, platform_id: int) -> Platform:
    """A platform whose month the caller may write: a Steerco leader of its tribe or
    one of its contributors (ADR 0019)."""
    platform = _readable_platform(db, user, platform_id)
    if not acc.edits(db, user, platform):
        raise HTTPException(status_code=403,
                            detail="Réservé aux Steerco leaders et aux contributeurs de cette plateforme")
    return platform


def _check_contributor(user: User, target: User | None, tribe_id: int) -> None:
    """A contributor is an active person of the platform's tribe, like a Steerco
    leader: naming someone of another tribe would open them this tribe's figures.
    The administrator is free, as for the leaders."""
    if target is None or (target.status or "active") != "active":
        raise HTTPException(status_code=400, detail="Contributeur introuvable")
    if user.role != "admin" and target.tribe_id != tribe_id:
        raise HTTPException(status_code=400, detail="Cette personne n'appartient pas à votre tribe")


def _set_contributors(db: Session, user: User, p: Platform, ids) -> None:
    """Replace the platform's contributors with the users ``ids``. Steerco leaders.
    Only someone newly named is checked: a contributor named before the check
    existed stays until removed."""
    have = {r.user_id: r for r in p.steerco_contributors}
    wanted = []
    for uid in dict.fromkeys(int(x) for x in (ids or [])):
        if uid not in have:
            _check_contributor(user, db.get(User, uid), p.tribe_id)
        wanted.append(uid)
    for uid, row in have.items():
        if uid not in wanted:
            p.steerco_contributors.remove(row)
    for uid in wanted:
        if uid not in have:
            p.steerco_contributors.append(SteercoContributor(user_id=uid, created_by_user_id=user.id))


def _linked_squads(db: Session, tribe_id: int, ids) -> list[Squad]:
    """Load the squads concerned, refusing any squad outside the tribe: a platform
    would otherwise offer another tribe's key messages to its events."""
    out = []
    for sid in dict.fromkeys(ids or []):
        squad = db.get(Squad, int(sid))
        if squad is None or squad.tribe_id != tribe_id:
            raise HTTPException(status_code=400,
                                detail="Une squad concernée n'appartient pas à cette tribe")
        out.append(squad)
    return out


def _squad_ids_of(payload: dict):
    """``squad_ids``; ``contributor_ids`` is the name a 3.x client sent."""
    if "squad_ids" in payload:
        return payload.get("squad_ids")
    return payload.get("contributor_ids")


def _platform_out(db: Session, user: User, p: Platform) -> dict:
    tpl = plat.normalize_template(p.template)
    squads = [{"id": s.id, "name": s.name} for s in sorted(p.contributors, key=lambda x: x.name)]
    return {
        "id": p.id, "tribe_id": p.tribe_id, "tribe_name": p.tribe.name if p.tribe else None,
        "name": p.name, "description": p.description,
        "display_order": p.display_order, "steerco_enabled": p.steerco_enabled,
        "template": tpl,
        "squads": squads,
        "contributors": acc.contributors_of(db, p.id),
        "can_run": acc.runs(db, user, p.tribe_id),
        "can_edit": acc.edits(db, user, p),
    }


# --------------------------------------------------------------------------
# Platforms: declaration, squads concerned, and the slide template
# --------------------------------------------------------------------------

@router.get("/platforms")
def list_platforms(tribe_id: int | None = Query(None), db: Session = Depends(get_db),
                   user: User = Depends(READER)):
    """Platforms the caller may read (one tribe with ``tribe_id``), with their
    template and whether the caller runs them."""
    return [_platform_out(db, user, p) for p in _readable_platforms(db, user, tribe_id)]


def _target_tribe(db: Session, user: User, payload: dict) -> int:
    """The tribe a new platform goes to: named, else the caller's, else the one
    tribe the caller runs, else the tribe of its first squad."""
    tid = payload.get("tribe_id")
    if tid is None and user.tribe_id is not None and acc.runs(db, user, user.tribe_id):
        tid = user.tribe_id
    if tid is None:
        led = acc.led_tribe_ids(db, user)
        if led is not None and len(led) == 1:
            tid = next(iter(led))
    if tid is None:
        ids = _squad_ids_of(payload) or []
        first = db.get(Squad, int(ids[0])) if ids else None
        tid = first.tribe_id if first else None
    if tid is None:
        raise HTTPException(status_code=400, detail="Précisez la tribe de la plateforme")
    if db.get(Tribe, int(tid)) is None:
        raise HTTPException(status_code=400, detail="Tribe introuvable")
    return int(tid)


@router.post("/platforms", status_code=201)
def create_platform(payload: dict = Body(...), db: Session = Depends(get_db),
                    user: User = Depends(RUNNER)):
    """Declare a platform. Steerco leaders of the tribe. Audited."""
    tribe_id = _target_tribe(db, user, payload)
    acc.ensure_runs(db, user, tribe_id)
    name = (payload.get("name") or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="La plateforme doit avoir un nom")
    if db.query(Platform).filter(Platform.tribe_id == tribe_id, Platform.name == name).first():
        raise HTTPException(status_code=409, detail="Une plateforme porte déjà ce nom")
    squads = _linked_squads(db, tribe_id, _squad_ids_of(payload))
    p = Platform(tribe_id=tribe_id, name=name,
                 description=(payload.get("description") or None),
                 display_order=int(payload.get("display_order") or 0),
                 steerco_enabled=bool(payload.get("steerco_enabled", True)))
    p.contributors = squads
    if "contributor_user_ids" in payload:
        _set_contributors(db, user, p, payload.get("contributor_user_ids"))
    # It starts from the tribe's model, the skeleton its Steerco leaders impose,
    # unless a template is given.
    p.template = (plat.normalize_template(payload["template"]) if payload.get("template")
                  else plat.template_from_model(plat.get_tribe_model(db, tribe_id), None))
    db.add(p)
    db.flush()
    record_audit(db, user.id, "platform.create", entity="platform", entity_id=p.id,
                 detail={"name": p.name, "squads": [s.id for s in squads],
                         "contributors": [r.user_id for r in p.steerco_contributors]})
    db.commit()
    return _platform_out(db, user, p)


@router.put("/platforms/{platform_id}")
def update_platform(platform_id: int, payload: dict = Body(...), db: Session = Depends(get_db),
                    user: User = Depends(RUNNER)):
    """Rename a platform, change its squads concerned, its order, its template,
    whether it is in the pack. Audited."""
    p = _run_platform(db, user, platform_id)
    if "name" in payload:
        name = (payload.get("name") or "").strip()
        if not name:
            raise HTTPException(status_code=400, detail="La plateforme doit avoir un nom")
        clash = db.query(Platform).filter(Platform.tribe_id == p.tribe_id, Platform.name == name,
                                          Platform.id != p.id).first()
        if clash:
            raise HTTPException(status_code=409, detail="Une plateforme porte déjà ce nom")
        p.name = name
    if "description" in payload:
        p.description = payload.get("description") or None
    if "display_order" in payload:
        p.display_order = int(payload.get("display_order") or 0)
    if "steerco_enabled" in payload:
        p.steerco_enabled = bool(payload.get("steerco_enabled"))
    if "squad_ids" in payload or "contributor_ids" in payload:
        p.contributors = _linked_squads(db, p.tribe_id, _squad_ids_of(payload))
    if "contributor_user_ids" in payload:
        _set_contributors(db, user, p, payload.get("contributor_user_ids"))
    if "template" in payload:
        raw_tpl = payload.get("template")
        # The platform screen edits the items; the rendering is chosen on the
        # consolidation screen. A template sent without it keeps the current one.
        if isinstance(raw_tpl, dict) and "display" not in raw_tpl:
            raw_tpl = {**raw_tpl, "display": (p.template or {}).get("display")}
        _relayout(p, plat.normalize_template(raw_tpl))
    db.flush()
    record_audit(db, user.id, "platform.update", entity="platform", entity_id=p.id,
                 detail={"name": p.name, "squads": [s.id for s in p.contributors],
                         "contributors": [r.user_id for r in p.steerco_contributors]})
    db.commit()
    return _platform_out(db, user, p)


@router.put("/platforms/{platform_id}/display")
def update_platform_display(platform_id: int, payload: dict = Body(...), db: Session = Depends(get_db),
                            user: User = Depends(RUNNER)):
    """PUT /api/steerco/platforms/{id}/display: how the slide's KPI chart is drawn
    (``kpi_chart``: auto, lines, small_multiples, table) and which KPIs it shows
    (``chart_kpis``, empty for all). Chosen from the live preview. Audited."""
    p = _run_platform(db, user, platform_id)
    tpl = dict(plat.normalize_template(p.template))
    tpl["display"] = plat.normalize_display(payload, [k["label"] for k in tpl["kpis"]])
    p.template = tpl   # a new dict, so the JSON column is seen as changed
    record_audit(db, user.id, "platform.display", entity="platform", entity_id=p.id,
                 detail=tpl["display"])
    db.commit()
    return _platform_out(db, user, p)


def _relayout(p: Platform, new_tpl: dict) -> None:
    """Set a new template and move every stored month onto it, by label: without
    this, removing or reordering an item shifted the figures of the others."""
    old = p.template or {}
    labels = lambda t: ([k.get("label") for k in t.get("kpis") or []],
                        [x.get("label") for x in t.get("sla") or []],
                        [tuple(k.get("sub") or []) for k in t.get("kpis") or []])
    if labels(old) != labels(new_tpl):
        for e in p.entries:
            e.data = plat.remap_data(e.data, new_tpl)
    p.template = new_tpl


def _model_tribe(db: Session, user: User, tribe_id: int | None) -> int:
    """The tribe whose model is read or written: the one named, else the caller's,
    else the single tribe the caller runs."""
    tid = tribe_id if tribe_id is not None else user.tribe_id
    if tid is None:
        led = acc.led_tribe_ids(db, user)
        if led is not None and len(led) == 1:
            tid = next(iter(led))
    if tid is None or db.get(Tribe, tid) is None:
        raise HTTPException(status_code=400, detail="Précisez la tribe")
    return tid


@router.get("/model")
def read_tribe_model(tribe_id: int | None = Query(None), db: Session = Depends(get_db),
                     user: User = Depends(RUNNER)):
    """GET /api/steerco/model: the tribe's model, the Steerco skeleton every new
    platform of the tribe starts from (KPI, sub-metrics, SLA services)."""
    tid = _model_tribe(db, user, tribe_id)
    acc.ensure_runs(db, user, tid)
    return {"tribe_id": tid, **plat.get_tribe_model(db, tid)}


@router.put("/model")
def update_tribe_model(payload: dict = Body(...), tribe_id: int | None = Query(None),
                       db: Session = Depends(get_db), user: User = Depends(RUNNER)):
    """PUT /api/steerco/model: set the tribe's model. New platforms start from it;
    existing ones follow it with "apply the tribe model". Audited."""
    tid = _model_tribe(db, user, tribe_id)
    acc.ensure_runs(db, user, tid)
    model = plat.set_tribe_model(db, tid, payload)
    record_audit(db, user.id, "steerco.model", entity="tribe", entity_id=tid,
                 detail={"kpis": len(model["kpis"]), "sla": len(model["sla"])})
    db.commit()
    return {"tribe_id": tid, **model}


@router.post("/platforms/{platform_id}/apply-model")
def apply_tribe_model(platform_id: int, db: Session = Depends(get_db),
                      user: User = Depends(RUNNER)):
    """POST /api/steerco/platforms/{id}/apply-model: bring a platform back to its
    tribe's model. Items that stay keep their figures (matched by label). Audited."""
    p = _run_platform(db, user, platform_id)
    _relayout(p, plat.template_from_model(plat.get_tribe_model(db, p.tribe_id), p.template))
    record_audit(db, user.id, "platform.apply_model", entity="platform", entity_id=p.id)
    db.commit()
    return _platform_out(db, user, p)


@router.delete("/platforms/{platform_id}", status_code=204)
def delete_platform(platform_id: int, db: Session = Depends(get_db),
                    user: User = Depends(RUNNER)):
    """Delete a platform and its monthly snapshots. Audited."""
    p = _run_platform(db, user, platform_id)
    record_audit(db, user.id, "platform.delete", entity="platform", entity_id=p.id,
                 detail={"name": p.name})
    db.delete(p)
    db.commit()
    return Response(status_code=204)


# --------------------------------------------------------------------------
# Steerco leaders: who runs a tribe's Steerco
# --------------------------------------------------------------------------

def _leaders_tribe(db: Session, user: User, tribe_id: int | None) -> int:
    tid = tribe_id if tribe_id is not None else user.tribe_id
    if tid is None:
        led = acc.led_tribe_ids(db, user)
        if led:
            tid = sorted(led)[0]
    if tid is None or db.get(Tribe, tid) is None:
        raise HTTPException(status_code=400, detail="Précisez la tribe")
    return int(tid)


def _contributors_out(db: Session, tid: int) -> list[dict]:
    """Each contributor of the tribe's platforms, once, with the platforms they hold."""
    rows = (db.query(SteercoContributor).join(Platform, Platform.id == SteercoContributor.platform_id)
            .filter(Platform.tribe_id == tid).all())
    by_user: dict[int, dict] = {}
    for r in rows:
        if r.user is None:
            continue
        d = by_user.setdefault(r.user_id, {"user_id": r.user_id, "display_name": r.user.display_name,
                                           "email": r.user.email, "role": r.user.role,
                                           "platform_ids": []})
        d["platform_ids"].append(r.platform_id)
    for d in by_user.values():
        d["platform_ids"].sort()
    return sorted(by_user.values(), key=lambda d: (d["display_name"] or "").lower())


def _readers_out(db: Session) -> list[dict]:
    """The personas that read the Steerco (capability ``steerco``)."""
    from ..personasconfig import get_personas
    return [{"key": p["key"], "label": p["label"]} for p in get_personas(db)
            if p["key"] != "admin" and p["caps"].get("steerco")]


def _leaders_out(db: Session, user: User, tid: int) -> dict:
    """Everything the "Access to the Steerco" section shows: the leaders, the
    contributors with their platforms, the personas that read, and what the
    caller may change."""
    platforms = (db.query(Platform).filter(Platform.tribe_id == tid)
                 .order_by(Platform.display_order, Platform.name).all())
    return {"tribe_id": tid, "leaders": acc.leaders_of(db, tid),
            "contributors": _contributors_out(db, tid),
            "platforms": [{"id": p.id, "name": p.name, "steerco_enabled": p.steerco_enabled} for p in platforms],
            "readers": _readers_out(db),
            "can_designate": acc.can_designate(user, tid),
            "can_name_contributors": acc.runs(db, user, tid),
            "can_exclude_default": user.role == "admin"}


@router.get("/leaders")
def list_leaders(tribe_id: int | None = Query(None), db: Session = Depends(get_db),
                 user: User = Depends(get_current_user)):
    """The tribe's Steerco leaders: its tribe leader (by default) and the designated
    users. Readable by whoever runs the tribe's Steerco or may designate there."""
    tid = _leaders_tribe(db, user, tribe_id)
    if not (acc.runs(db, user, tid) or acc.can_designate(user, tid)):
        raise HTTPException(status_code=403, detail="Réservé aux Steerco leaders de cette tribe")
    return _leaders_out(db, user, tid)


@router.post("/leaders", status_code=201)
def designate_leader(payload: dict = Body(...), db: Session = Depends(get_db),
                     user: User = Depends(get_current_user)):
    """Designate a Steerco leader (``{"tribe_id", "user_id"}``). The administrator
    anywhere, the tribe leader on their own tribe; a Steerco leader cannot designate
    another one. Giving back a tribe leader their default designation is the same
    call. Audited."""
    tid = _leaders_tribe(db, user, payload.get("tribe_id"))
    if not acc.can_designate(user, tid):
        raise HTTPException(status_code=403, detail="Seuls l'administrateur et le tribe leader désignent les Steerco leaders")
    try:
        target = db.get(User, int(payload.get("user_id")))
    except (TypeError, ValueError):
        target = None
    if target is None or (target.status or "active") != "active":
        raise HTTPException(status_code=404, detail="Utilisateur introuvable")
    if user.role != "admin" and target.tribe_id != tid:
        raise HTTPException(status_code=400, detail="Cette personne n'appartient pas à votre tribe")
    row = (db.query(SteercoLeader)
           .filter(SteercoLeader.user_id == target.id, SteercoLeader.tribe_id == tid).one_or_none())
    is_default = target.role == "tribe_leader" and target.tribe_id == tid
    if is_default:
        if row is not None:
            db.delete(row)  # the default designation comes back
    elif row is None:
        db.add(SteercoLeader(user_id=target.id, tribe_id=tid, excluded=False,
                             created_by_user_id=user.id, created_at=_now()))
    elif row.excluded:
        row.excluded = False
    record_audit(db, user.id, "steerco.leader.add", entity="user", entity_id=target.id,
                 detail={"tribe_id": tid, "name": target.display_name})
    db.commit()
    return _leaders_out(db, user, tid)


@router.put("/contributors/{user_id}")
def set_contributor_platforms(user_id: int, payload: dict = Body(...), db: Session = Depends(get_db),
                              user: User = Depends(get_current_user)):
    """Set the platforms of the tribe a person contributes to
    (``{"tribe_id", "platform_ids"}``, an empty list removes them). A Steerco leader
    of the tribe; the platforms of other tribes are not touched. Audited."""
    tid = _leaders_tribe(db, user, payload.get("tribe_id"))
    acc.ensure_runs(db, user, tid)
    try:
        wanted = {int(x) for x in (payload.get("platform_ids") or [])}
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail="Plateformes invalides")
    platforms = {p.id: p for p in db.query(Platform).filter(Platform.tribe_id == tid).all()}
    if not wanted <= set(platforms):
        raise HTTPException(status_code=400, detail="Une plateforme n'appartient pas à cette tribe")
    target = db.get(User, user_id)
    have = {r.platform_id: r for r in db.query(SteercoContributor).filter(
        SteercoContributor.user_id == user_id, SteercoContributor.platform_id.in_(list(platforms) or [-1]))}
    if wanted - set(have):
        _check_contributor(user, target, tid)
    for pid, row in have.items():
        if pid not in wanted:
            db.delete(row)
    for pid in wanted - set(have):
        db.add(SteercoContributor(user_id=user_id, platform_id=pid, created_by_user_id=user.id))
    record_audit(db, user.id, "steerco.contributor.set", entity="user", entity_id=user_id,
                 detail={"tribe_id": tid, "platform_ids": sorted(wanted)})
    db.commit()
    return _leaders_out(db, user, tid)


@router.delete("/leaders/{user_id}")
def remove_leader(user_id: int, tribe_id: int | None = Query(None), db: Session = Depends(get_db),
                  user: User = Depends(get_current_user)):
    """Withdraw a Steerco leader. A tribe leader's default designation can only be
    withdrawn by the administrator (a tribe could otherwise lose, in one click,
    anyone able to run its Steerco). Audited."""
    tid = _leaders_tribe(db, user, tribe_id)
    if not acc.can_designate(user, tid):
        raise HTTPException(status_code=403, detail="Seuls l'administrateur et le tribe leader désignent les Steerco leaders")
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=404, detail="Utilisateur introuvable")
    row = (db.query(SteercoLeader)
           .filter(SteercoLeader.user_id == target.id, SteercoLeader.tribe_id == tid).one_or_none())
    if target.role == "tribe_leader" and target.tribe_id == tid:
        if user.role != "admin":
            raise HTTPException(status_code=403,
                                detail="Seul l'administrateur retire au tribe leader sa désignation par défaut")
        if row is None:
            db.add(SteercoLeader(user_id=target.id, tribe_id=tid, excluded=True,
                                 created_by_user_id=user.id, created_at=_now()))
        else:
            row.excluded = True
    elif row is not None:
        db.delete(row)
    record_audit(db, user.id, "steerco.leader.remove", entity="user", entity_id=target.id,
                 detail={"tribe_id": tid, "name": target.display_name})
    db.commit()
    return _leaders_out(db, user, tid)


@router.get("/leaders/badges")
def leader_badges(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Who is an active Steerco leader, by user id, in the tribes the caller may
    designate in (all of them for the administrator): the badge of Administration >
    Users. Empty for anyone who designates nowhere."""
    tribes = (db.query(Tribe).all() if user.role == "admin"
              else [t for t in [db.get(Tribe, user.tribe_id)] if t is not None and acc.can_designate(user, t.id)])
    out: dict[str, list[str]] = {}
    for t in tribes:
        for x in acc.leaders_of(db, t.id):
            if x["active"]:
                out.setdefault(str(x["user_id"]), []).append(t.name)
    return out


# --------------------------------------------------------------------------
# A period is one month, "YYYY-MM". Anything else failed later as a 500 (in the
# month arithmetic) or was stored as a period no chart would ever read.
PERIOD_RE = r"^\d{4}-(0[1-9]|1[0-2])$"
PERIOD = Query(..., pattern=PERIOD_RE)


# Data access (one monthly snapshot per platform+period)
# --------------------------------------------------------------------------

def _clamp_pct(v):
    """SLA cells are percentages: keep them inside 0 to 100 (a typo like 994 -> 100).
    Non-numeric text is returned untouched."""
    n = _num(v)
    if n is None or 0 <= n <= 100:
        return v
    c = min(max(n, 0.0), 100.0)
    return f"{c:.0f}%" if str(v).strip().endswith("%") else f"{c:.0f}"


def _sanitized(payload: dict) -> dict:
    """A snapshot as it is stored: SLA percentages capped at 100."""
    sla = (payload or {}).get("sla")
    if not isinstance(sla, dict) or not isinstance(sla.get("cells"), list):
        return payload or {}
    cells = [({**c, "v": _clamp_pct(c.get("v"))} if isinstance(c, dict) else c)
             for c in sla["cells"]]
    return {**payload, "sla": {**sla, "cells": cells}}


def _entry(db: Session, platform_id: int, period: str) -> SteercoEntry | None:
    return (db.query(SteercoEntry)
            .filter(SteercoEntry.platform_id == platform_id, SteercoEntry.period == period)
            .one_or_none())


def _iso(d):
    return d.isoformat() if d else None


def _state(tpl: dict, e: SteercoEntry | None) -> dict:
    """Where a platform's month stands: its life cycle and how much is filled."""
    total = plat.item_count(tpl)
    filled = plat.filled_count(tpl, e.data if e else None)
    events = bool(e and ((e.data or {}).get("last_events") or (e.data or {}).get("next_events")))
    fill = "empty" if not filled and not events else ("complete" if filled >= total else "partial")
    return {
        "status": e.status if e else "draft",
        "fill": fill, "filled_count": filled, "item_count": total,
        "version": e.version if e else 0,
        "updated_at": _iso(e.updated_at) if e else None,
        "updated_by": (e.updated_by.display_name if (e and e.updated_by) else None),
        "validated_at": _iso(e.validated_at) if e else None,
        "validated_by": (e.validated_by.display_name if (e and e.validated_by) else None),
        "revised_at": _iso(e.revised_at) if e else None,
    }


@router.get("/board")
def board(year: int = Query(..., ge=2000, le=2100), tribe_id: int | None = Query(None),
          db: Session = Depends(get_db), user: User = Depends(RUNNER)):
    """The Steerco leader's entry board: one row per platform the caller runs, one
    cell per month of ``year`` (January to December), each with its state."""
    keys = [f"{year:04d}-{m:02d}" for m in range(1, 13)]
    out = []
    for p in _readable_platforms(db, user, tribe_id):
        if not acc.runs(db, user, p.tribe_id):
            continue
        tpl = plat.normalize_template(p.template)
        rows = {e.period: e for e in db.query(SteercoEntry)
                .filter(SteercoEntry.platform_id == p.id, SteercoEntry.period.in_(keys)).all()}
        out.append({"platform_id": p.id, "platform_name": p.name, "tribe_id": p.tribe_id,
                    "tribe_name": p.tribe.name if p.tribe else None,
                    "steerco_enabled": p.steerco_enabled,
                    "months": [{"period": k, **_state(tpl, rows.get(k))} for k in keys]})
    return {"year": year, "platforms": out}


@router.get("/entries")
def list_entries(period: str = PERIOD, tribe_id: int | None = Query(None),
                 db: Session = Depends(get_db), user: User = Depends(READER)):
    """Every platform of the pack for a period, with where its month stands (the
    consolidation screen)."""
    out = []
    for p in _enabled_platforms(db, user, tribe_id):
        e = _entry(db, p.id, period)
        tpl = plat.normalize_template(p.template)
        out.append({
            "platform_id": p.id, "platform_name": p.name, "tribe_id": p.tribe_id,
            "tribe_name": p.tribe.name if p.tribe else None,
            "data": (e.data if e else {}),
            "filled": bool(e and e.data),
            "can_run": acc.runs(db, user, p.tribe_id),
            "can_edit": acc.edits(db, user, p),
            **_state(tpl, e),
        })
    return out


@router.get("/platform/{platform_id}")
def get_platform_entry(platform_id: int, period: str = PERIOD, db: Session = Depends(get_db),
                       user: User = Depends(READER)):
    """One platform's monthly snapshot, with its template and its state."""
    p = _readable_platform(db, user, platform_id)
    e = _entry(db, platform_id, period)
    tpl = plat.normalize_template(p.template)
    return {
        "platform_id": platform_id, "platform_name": p.name, "tribe_id": p.tribe_id,
        "period": period, "template": tpl,
        "squads": [{"id": s.id, "name": s.name} for s in sorted(p.contributors, key=lambda x: x.name)],
        "can_run": acc.runs(db, user, p.tribe_id),
        "can_edit": acc.edits(db, user, p),
        "data": e.data if (e and e.data) else plat.blank_data(tpl),
        "filled": bool(e and e.data),
        **_state(tpl, e),
    }


def _refuse_validated(e: SteercoEntry | None, period: str) -> None:
    if e is not None and e.status == "validated":
        raise HTTPException(status_code=409,
                            detail=f"Le mois {period} est validé : rouvrez-le avant de le modifier")


@router.put("/platform/{platform_id}")
def upsert_platform_entry(platform_id: int, period: str = PERIOD,
                          body: dict = Body(default=None), db: Session = Depends(get_db),
                          user: User = Depends(EDITOR)):
    """Write a platform's month. Body: ``{"data": {...}, "version": n}``.

    ``version`` is the one the form was loaded with: if another Steerco leader saved
    in between, the call is refused with 409 rather than replacing their figures
    without either of them knowing. A validated month is refused too (409).
    Steerco leaders and the platform's contributors."""
    p = _edit_platform(db, user, platform_id)
    body = body or {}
    data = body.get("data") if "data" in body else body
    version = body.get("version") if "data" in body else None
    e = _entry(db, platform_id, period)
    _refuse_validated(e, period)
    current = e.version if e else 0
    if version is not None:
        try:
            sent = int(version)
        except (TypeError, ValueError):
            sent = -1
        if sent != current:
            who = e.updated_by.display_name if (e and e.updated_by) else None
            if who:
                raise HTTPException(status_code=409, detail=(
                    f"Ce mois a été modifié entre-temps par {who} : rechargez avant d'enregistrer"))
            raise HTTPException(status_code=409,
                                detail="Ce mois a été modifié entre-temps : rechargez avant d'enregistrer")
    tpl = plat.normalize_template(p.template)
    merged = _sanitized(plat.merge_values(data or {}, tpl))
    if e is None:
        e = SteercoEntry(platform_id=platform_id, period=period, data=merged,
                         updated_by_user_id=user.id, status="draft", version=1)
        db.add(e)
    else:
        e.data = merged
        e.updated_by_user_id = user.id
        e.version = (e.version or 0) + 1
        if e.revised_at is not None:
            e.revised_at = _now()
    db.flush()
    record_audit(db, user.id, "steerco.upsert", entity="steerco", entity_id=e.id,
                 detail={"platform_id": platform_id, "period": period})
    db.commit()
    db.refresh(e)
    return {"platform_id": platform_id, "period": period, "data": e.data, **_state(tpl, e)}


def _validate(db: Session, user: User, p: Platform, period: str) -> bool:
    """Validate one platform's month; False when there is nothing to validate."""
    e = _entry(db, p.id, period)
    if e is None or not e.data or e.status == "validated":
        return False
    e.status = "validated"
    e.validated_at = _now()
    e.validated_by_user_id = user.id
    e.version = (e.version or 0) + 1
    record_audit(db, user.id, "steerco.validate", entity="steerco", entity_id=e.id,
                 detail={"platform_id": p.id, "period": period})
    return True


@router.post("/platform/{platform_id}/validate")
def validate_month(platform_id: int, period: str = PERIOD, db: Session = Depends(get_db),
                   user: User = Depends(RUNNER)):
    """Validate a platform's month: it becomes read-only, what the committee sees.
    400 when the month has nothing in it. Audited."""
    p = _run_platform(db, user, platform_id)
    e = _entry(db, platform_id, period)
    if e is not None and e.status == "validated":
        raise HTTPException(status_code=409, detail="Ce mois est déjà validé")
    if not _validate(db, user, p, period):
        raise HTTPException(status_code=400, detail="Rien à valider : le mois est vide")
    db.commit()
    tpl = plat.normalize_template(p.template)
    return {"platform_id": platform_id, "period": period, **_state(tpl, _entry(db, platform_id, period))}


@router.post("/validate")
def validate_all(period: str = PERIOD, tribe_id: int | None = Query(None),
                 db: Session = Depends(get_db), user: User = Depends(RUNNER)):
    """Validate the month of every platform of the pack the caller runs (of one
    tribe with ``tribe_id``). Empty months are left as they are and counted."""
    done, empty = [], []
    for p in _enabled_platforms(db, user, tribe_id):
        if not acc.runs(db, user, p.tribe_id):
            continue
        e = _entry(db, p.id, period)
        if e is not None and e.status == "validated":
            continue
        (done if _validate(db, user, p, period) else empty).append(p.name)
    db.commit()
    return {"period": period, "validated": done, "empty": empty}


@router.post("/platform/{platform_id}/reopen")
def reopen_month(platform_id: int, period: str = PERIOD, payload: dict = Body(...),
                 db: Session = Depends(get_db), user: User = Depends(RUNNER)):
    """Reopen a validated month (``{"reason": "..."}``, required). Back to draft;
    the exported document of that month then says "revised on ...". Audited with
    the reason."""
    p = _run_platform(db, user, platform_id)
    reason = " ".join(str((payload or {}).get("reason") or "").split())
    if len(reason) < 3:
        raise HTTPException(status_code=400, detail="Indiquez le motif de la réouverture")
    e = _entry(db, platform_id, period)
    if e is None or e.status != "validated":
        raise HTTPException(status_code=409, detail="Ce mois n'est pas validé")
    e.status = "draft"
    e.revised_at = _now()
    e.version = (e.version or 0) + 1
    record_audit(db, user.id, "steerco.reopen", entity="steerco", entity_id=e.id,
                 detail={"platform_id": platform_id, "period": period, "reason": reason[:500]})
    db.commit()
    tpl = plat.normalize_template(p.template)
    return {"platform_id": platform_id, "period": period, **_state(tpl, _entry(db, platform_id, period))}


# --------------------------------------------------------------------------
# Calendar-year history (backfill + read), for the auto-built charts
# --------------------------------------------------------------------------

def month_keys(period: str, n: int = 12) -> list[str]:
    """The n month keys ("YYYY-MM") ending at ``period`` (oldest first)."""
    y, m = (int(x) for x in period.split("-")[:2])
    keys = []
    for i in range(n - 1, -1, -1):
        mm, yy = m - i, y
        while mm <= 0:
            mm += 12
            yy -= 1
        keys.append(f"{yy:04d}-{mm:02d}")
    return keys


def year_months(period: str) -> list[str]:
    """The 12 month keys of ``period``'s calendar year, January to December.

    This is the window the whole Steerco feature works on: the charts, the SLA
    average, the backfill grid, the wizard columns and the Excel columns all cover
    January to December of the report's year, so the one-pager charts always start in
    January and the months you enter line up with the months you see charted."""
    y = int(period.split("-")[0])
    return [f"{y:04d}-{m:02d}" for m in range(1, 13)]


def _month_short(key: str) -> str:
    y, m = key.split("-")[:2]
    return f"{m}/{y[2:]}"


def _period_long(period: str, L: dict) -> str:
    """"2026-07" -> "July 2026" / "juillet 2026" (spelled-out month, per language)."""
    try:
        y, m = period.split("-")[:2]
        return f"{L['months'][int(m) - 1]} {y}"
    except (ValueError, IndexError, KeyError):
        return period


@router.get("/platform/{platform_id}/history")
def get_history(platform_id: int, period: str = PERIOD, db: Session = Depends(get_db),
                user: User = Depends(READER)):
    """The report year's 12 monthly snapshots, January to December, plus the month
    before January (what "take over the previous month" copies for a January)."""
    _readable_platform(db, user, platform_id)
    keys = year_months(period)
    prev = month_keys(period, 2)[0]
    rows = {e.period: e for e in db.query(SteercoEntry)
            .filter(SteercoEntry.platform_id == platform_id,
                    SteercoEntry.period.in_(set(keys) | {prev})).all()}
    return {"platform_id": platform_id, "period": period,
            "previous": {"period": prev, "data": (rows[prev].data or {}) if prev in rows else {}},
            "months": [{"period": k, "data": (rows[k].data or {}) if k in rows else {},
                        "status": rows[k].status if k in rows else "draft"} for k in keys]}


@router.get("/platform/{platform_id}/messages")
def get_reporting_messages(platform_id: int, period: str = PERIOD, db: Session = Depends(get_db),
                           user: User = Depends(EDITOR)):
    """The key messages the platform's squads concerned wrote in their reportings of
    the period's year, newest first: what the events step offers to take over, so a
    fact said once in the reporting need not be typed again for the committee.
    The same text said in several reportings of a squad comes once (the newest)."""
    p = _edit_platform(db, user, platform_id)
    names = {s.id: s.name for s in p.contributors}
    if not names:
        return []
    rows = (db.query(KeyMessage)
            .filter(KeyMessage.squad_id.in_(list(names)), KeyMessage.year == int(period[:4]))
            .order_by(KeyMessage.created_at.desc(), KeyMessage.id.desc()).all())
    out, seen = [], set()
    for m in rows:
        key = (m.squad_id, " ".join(m.text.split()).lower())
        if key in seen:
            continue
        seen.add(key)
        out.append({"id": m.id, "squad_id": m.squad_id, "squad_name": names[m.squad_id],
                    "kind": m.kind, "text": m.text, "created_at": m.created_at,
                    "open": m.snapshot_id is None})
    return out


@router.put("/platform/{platform_id}/history")
def upsert_history(platform_id: int, months: dict = Body(..., embed=True),
                   db: Session = Depends(get_db), user: User = Depends(EDITOR)):
    """Backfill several months at once. Body: ``{"months": {"2026-06": {...}, ...}}``.
    Validated months are left untouched and listed in ``skipped``."""
    p = _edit_platform(db, user, platform_id)
    tpl = plat.normalize_template(p.template)
    bad = [k for k in (months or {}) if not re.match(PERIOD_RE, str(k))]
    if bad:
        raise HTTPException(status_code=422, detail=f"Période invalide : {bad[0]} (attendu AAAA-MM)")
    skipped = []
    for period, snap in (months or {}).items():
        e = _entry(db, platform_id, period)
        if e is not None and e.status == "validated":
            skipped.append(period)
            continue
        merged = _sanitized(plat.merge_values(snap or {}, tpl))
        if e is None:
            db.add(SteercoEntry(platform_id=platform_id, period=period, data=merged,
                                updated_by_user_id=user.id, status="draft", version=1))
        else:
            e.data = merged
            e.updated_by_user_id = user.id
            e.version = (e.version or 0) + 1
    record_audit(db, user.id, "steerco.history", entity="steerco", entity_id=platform_id,
                 detail={"platform_id": platform_id, "months": list((months or {}).keys()),
                         "skipped": skipped})
    db.commit()
    return {"platform_id": platform_id, "count": len(months or {}) - len(skipped), "skipped": skipped}


# --------------------------------------------------------------------------
# Excel import (the Steerco leader's offline collection)
# --------------------------------------------------------------------------

_XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@router.get("/import/template")
def download_import_template(platform_id: int | None = Query(None), db: Session = Depends(get_db),
                             user: User = Depends(EDITOR)):
    """GET /api/steerco/import/template?platform_id= : the Steerco workbook to fill.
    With ``platform_id`` it is built for that platform (name pre-filled, its KPI and
    SLA rows); without, the standard structure."""
    from ..steerco_import import structure_for_platform, template_bytes
    kpis = services = None
    name = ""
    if platform_id is not None:
        p = _edit_platform(db, user, platform_id)
        kpis, services = structure_for_platform(db, platform_id)
        name = p.name
    slug = "".join(c if c.isalnum() else "-" for c in name).strip("-").lower() or "template"
    return Response(content=template_bytes(None, kpis, services, name), media_type=_XLSX_MIME,
                    headers={"Content-Disposition": f'attachment; filename="steerco.{slug}.xlsx"'})


@router.post("/import")
async def import_workbook(file: UploadFile = File(...), db: Session = Depends(get_db),
                          user: User = Depends(EDITOR)):
    """POST /api/steerco/import : upload a filled workbook into the platform it names
    (one the caller runs). Idempotent per (platform, period); validated months are
    left untouched and listed in ``skipped_validated``. 400 on a wrong file. Audited."""
    from ..steerco_import import import_steerco
    content = await file.read()
    try:
        summary = import_steerco(db, content, user_id=user.id,
                                 tribe_ids=acc.led_tribe_ids(db, user),
                                 platform_ids=acc.contributed_platform_ids(db, user))
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:  # malformed cells, etc.
        db.rollback()
        raise HTTPException(status_code=400, detail=f"Import impossible : {exc}")
    record_audit(db, user.id, "steerco.import", entity="platform",
                 entity_id=summary.get("platform_id"), detail=summary)
    db.commit()
    return summary


# --------------------------------------------------------------------------
# Aggregation: build the render-data (charts + year-average SLA) from the year
# --------------------------------------------------------------------------

def _num(v) -> float | None:
    try:
        return float(str(v).replace("%", "").replace(",", ".").strip())
    except (TypeError, ValueError):
        return None


def _round_up(x: float) -> int:
    x = max(x, 1.0)
    mag = 10 ** (len(str(int(x))) - 1)
    return int(math.ceil(x / mag) * mag)


# A Software Factory counting its builds in thousands and a DBaaS counting its
# instances in tens do not belong on the same graduation: the second is a flat line
# lying on the axis. Past this ratio between two groups of curves, the big ones move
# to a scale of their own, read on the right edge.
SECONDARY_AXIS_RATIO = 5.0


def _split_axes(series: list[dict]) -> None:
    """Flag the high-magnitude series so they are plotted against a right-hand axis.

    The cut is found, not configured: series are ordered by their peak value and split
    at the widest multiplicative gap, when that gap reaches SECONDARY_AXIS_RATIO. Below
    it the curves already share a readable scale and a second axis would only add a
    column of numbers to read. Series that stay flat at zero never open a gap, since a
    zero peak has no scale of its own and would send everything else to the right."""
    peaks = []
    for s in series:
        vals = [abs(v) for v in (s.get("data") or []) if v is not None]
        if vals:
            peaks.append((max(vals), s))
    if len(peaks) < 2:
        return
    peaks.sort(key=lambda p: p[0])
    cut, widest = 0, 1.0
    for i in range(1, len(peaks)):
        low = peaks[i - 1][0]
        if low <= 0:
            continue
        ratio = peaks[i][0] / low
        if ratio > widest:
            cut, widest = i, ratio
    if not cut or widest < SECONDARY_AXIS_RATIO:
        return
    for _, s in peaks[cut:]:
        s["axis"] = "right"


def _axis_max(series: list[dict]) -> int:
    """Top graduation of one axis: the highest point of its series, rounded up."""
    vals = [v for s in series for v in (s.get("data") or []) if v is not None]
    return _round_up(max(vals + [10]))


# --- Auto-computed indicators (never entered by the squad leader) -------------
# SLA colour: above 90% green, 80 to 90% amber, below 80% red.
SLA_GREEN, SLA_AMBER = 90.0, 80.0


def _sla_status(v) -> str | None:
    """RAG status of an SLA value, derived from the number itself (None when empty)."""
    n = _num(v)
    if n is None:
        return None
    return "ok" if n > SLA_GREEN else "warn" if n >= SLA_AMBER else "ko"


def _fmt_delta(d: float) -> str:
    r = round(d, 1)
    if r == 0:
        return "0"
    return (f"{r:+.10g}").replace(".", ",")


def _kpi_change(cur, prev) -> tuple[str, str]:
    """A KPI's (trend, delta) vs the previous month, computed from both values."""
    c, p = _num(cur), _num(prev)
    if c is None or p is None:
        return "flat", ""
    d = c - p
    return ("up" if d > 0 else "down" if d < 0 else "flat"), _fmt_delta(d)


def _kpi_value(snap: dict, label: str):
    """That month's value for a KPI label (case-insensitive), None when absent."""
    target = (label or "").strip().lower()
    for k in (snap.get("kpis") or []):
        if (k.get("label") or "").strip().lower() == target:
            return k.get("value")
    return None


def _aggregate(db: Session, platform_id: int, period: str, override: dict | None = None,
               display: dict | None = None) -> dict:
    """Assemble the one-pager render-data for a platform+month over the report's calendar
    year (January to December): KPI cards + events from the current month; SLA table
    (current row + year-average row); KPI and incident charts as the Jan-to-Dec series,
    so the charts always start in January.

    ``override`` (optional) replaces the current month's snapshot in memory only (never
    persisted) so the wizard can preview unsaved edits before submitting.

    ``display`` (optional) replaces the platform's saved rendering choices, for the
    live preview of a choice not saved yet."""
    p = db.get(Platform, platform_id)
    tpl = plat.normalize_template(p.template) if p is not None else None
    keys = year_months(period)
    # The vs-M-1 delta needs the month right before the report month, which for a
    # January report is December of the previous year (outside the calendar window).
    prev_key = month_keys(period, 2)[0]
    load = set(keys) | {prev_key, period}
    rows = (db.query(SteercoEntry)
            .filter(SteercoEntry.platform_id == platform_id, SteercoEntry.period.in_(load)).all())
    by_period = {e.period: (e.data or {}) for e in rows}
    cur_row = next((e for e in rows if e.period == period), None)
    revised = cur_row.revised_at if (cur_row is not None and cur_row.revised_at) else None
    if override is not None:
        by_period[period] = _sanitized(override)
    cur = by_period.get(period, {}) or {}
    prev = by_period.get(prev_key, {}) or {}
    # Le mois le plus recent qui porte des KPI (ou des colonnes SLA): un mois pas
    # encore saisi n'efface pas les courbes de janvier a aout, il leur manque
    # seulement leur dernier point.
    def latest(pick):
        if pick(cur):
            return cur
        return next((by_period[k] for k in reversed(keys)
                     if k <= period and pick(by_period.get(k) or {})), {})
    ref_kpis = latest(lambda d: d.get("kpis"))
    ref_sla = latest(lambda d: (d.get("sla") or {}).get("services"))

    # KPI change vs M-1: computed here from the two snapshots, so the squad leader
    # never types a variation and it can never go stale.
    kpis = []
    for k in (cur.get("kpis") or []):
        trend, delta = _kpi_change(k.get("value"), _kpi_value(prev, k.get("label") or ""))
        kpis.append({**k, "trend": trend, "delta": delta})

    sla_cur = cur.get("sla") or {}
    services = sla_cur.get("services") or (ref_sla.get("sla") or {}).get("services") or []
    # SLA colour: computed from each value (see _sla_status), never chosen by hand.
    # An SLA column not filled this month reads "-", as in the average row below it
    # (it was an empty cell over a "-").
    cur_cells = [{**(c or {}), "v": _clamp_pct((c or {}).get("v")) or "-",
                  "s": _sla_status(_clamp_pct((c or {}).get("v")))}
                 for c in (sla_cur.get("cells") or [])]
    cur_cells += [{"v": "-", "s": None} for _ in range(len(services) - len(cur_cells))]
    avg_cells = []
    for i in range(len(services)):
        vals = []
        for k in keys:
            if k > period:  # the months after the report are not in its average
                continue
            cells = (by_period.get(k, {}).get("sla") or {}).get("cells") or []
            if i < len(cells):
                pv = _num(cells[i].get("v"))
                if pv is not None:
                    vals.append(min(max(pv, 0.0), 100.0))
        if vals:
            a = sum(vals) / len(vals)
            avg_cells.append({"v": f"{a:.1f}".replace(".", ",") + "%", "s": _sla_status(a)})
        else:
            avg_cells.append({"v": "-", "s": None})
    sla = {"services": services, "rows": [
        {"period": "__current__", "cells": cur_cells},
        {"period": "__trailing__", "cells": avg_cells},
    ]}

    labels = [_month_short(k) for k in keys]
    kpi_series = []
    for idx, k in enumerate(kpis or (ref_kpis.get("kpis") or [])):
        label = k.get("label")
        # Plot the RAW monthly values (case-insensitive label match, same as the vs-M-1
        # delta so a KPI typed "K8aaS" then "K8AAS" stays one series). These are the exact
        # figures shown on the KPI cards. We deliberately do NOT index to base 100: a metric
        # ramping up from zero (e.g. DBaaS 1 -> 5) would explode to 100 -> 500 and dominate
        # the shared axis, and each series would be indexed off a different first month, so
        # the curves were not even comparable.
        data = [_num(_kpi_value(by_period.get(key, {}), label or "")) if key <= period else None
                for key in keys]
        kpi_series.append({"name": label, "color": SERIES_COLORS[idx % len(SERIES_COLORS)], "data": data})
    # The rendering chosen for this platform (or tried in the preview): which KPIs
    # the chart shows, and how. Colours were given above, over every KPI, so a curve
    # keeps its colour whatever the selection.
    shown = plat.normalize_display(display if display is not None else (tpl or {}).get("display"),
                                   [s["name"] for s in kpi_series])
    if shown["chart_kpis"]:
        keep = set(shown["chart_kpis"])
        kpi_series = [s for s in kpi_series if s["name"] in keep]
    mode = shown["kpi_chart"]
    if mode == "auto":
        mode = "lines" if len(kpi_series) <= plat.LINES_MAX_SERIES else "small_multiples"
    # Two orders of magnitude on one axis flatten the small curves; the big ones get
    # their own graduation on the right (see _split_axes). Only the curves share a plot.
    if mode == "lines":
        _split_axes(kpi_series)
    right = [s for s in kpi_series if s.get("axis") == "right"]
    kpi_chart = {"labels": labels, "y_min": 0, "series": kpi_series, "mode": mode,
                 "y_max": _axis_max([s for s in kpi_series if s.get("axis") != "right"])}
    if right:
        kpi_chart["y2_min"], kpi_chart["y2_max"] = 0, _axis_max(right)

    inc_data = [_num(by_period.get(k, {}).get("incidents")) if k <= period else None for k in keys]
    inc_ymax = _round_up(max([v for v in inc_data if v is not None] + [10]))

    return {
        "kpis": kpis,
        "filled": bool(cur),
        "missing": [],
        # A validated month reopened and corrected: the document says so, so what
        # the committee saw and what it reads now are never silently different.
        "revised": revised.strftime("%d/%m/%Y") if revised else None,
        "sla": sla,
        "kpi_chart": kpi_chart,
        "incidents_chart": {"labels": labels, "y_max": inc_ymax, "y_min": 0,
                            "series": [{"name": "Incidents", "color": "#D24545", "data": inc_data}]},
        "last_events": cur.get("last_events") or [],
        "next_events": cur.get("next_events") or [],
    }


# --------------------------------------------------------------------------
# One-pager rendering (HTML + PPTX), language-aware (default English)
# --------------------------------------------------------------------------

_PAGE_CSS = """
/* Palette aligned on the app theme (theme.css) so the in-app view feels native.
   The PPTX export keeps its own colours (rendered in _render_pptx). */
:root{--navy:#1E2761;--navy2:#141B47;--ice:#CADCFC;--ice-light:#E8F0FE;--ice-line:#CADCFC;
--bg:#F5F7FA;--card:#FFFFFF;--line:#E2E8F0;--txt:#1E293B;--muted:#64748B;--green:#027A48;--amber:#B54708;--red:#B42318;}
*{box-sizing:border-box;margin:0;padding:0;}
body{font-family:Calibri,"Segoe UI",system-ui,sans-serif;background:var(--bg);color:var(--txt);padding:22px;font-size:14px;}
.page{max-width:1280px;margin:0 auto;}
.page + .page{margin-top:26px;}
/* Compact, discreet header (no heavy band). */
.hdr{display:flex;align-items:baseline;justify-content:space-between;margin:2px 2px 12px;}
.hdr h1{font-size:19px;font-weight:700;letter-spacing:.3px;color:var(--navy);}
.hdr .date{color:var(--muted);font-size:12px;font-weight:600;text-align:right;}
.hdr .revised{font-size:11px;font-weight:400;font-style:italic;}
/* 2x2 grid + events row: identical 16px gutters so every column lines up. */
.grid{display:grid;grid-template-columns:1fr 1fr;gap:16px;margin-bottom:16px;align-items:stretch;}
.events-grid{display:grid;grid-template-columns:1fr 1fr;gap:16px;}
/* Every block is the same panel: tinted header strip + body. */
.panel{display:flex;flex-direction:column;background:var(--card);border:1px solid var(--line);border-radius:12px;overflow:hidden;box-shadow:0 1px 2px rgba(16,37,66,.05);}
.panel .hd{display:flex;align-items:center;gap:8px;background:var(--ice-light);color:var(--navy);font-size:13.5px;font-weight:700;text-transform:uppercase;letter-spacing:.5px;padding:10px 14px;border-bottom:1px solid var(--ice-line);}
.panel .hd::before{content:"";width:8px;height:8px;border-radius:2px;background:var(--navy);flex:0 0 auto;}
.panel .hd .sub{color:var(--muted);text-transform:none;letter-spacing:0;font-weight:400;font-size:11px;}
.panel .bd{padding:12px 14px;flex:1;display:flex;flex-direction:column;min-height:0;}
/* Users alone and wider on top; the 4 others in a row below. */
.kpi-wrap{display:flex;flex-direction:column;gap:10px;height:100%;}
.kpi-hero-row{display:flex;justify-content:center;}
.kpi-row{flex:1;display:grid;grid-template-columns:repeat(4,1fr);gap:10px;}
/* 3 lines: number, name (single line), trend at the bottom-left. */
.kpi{background:#fff;border:1px solid #AFC0D6;border-radius:10px;padding:10px 12px;display:flex;flex-direction:column;}
.kpi.hero{width:44%;min-width:190px;padding:14px;}
.kpi .num{font-size:21px;font-weight:800;color:var(--navy);line-height:1.05;}
.kpi.hero .num{font-size:32px;}
.kpi .num .unit{font-size:12px;font-weight:400;color:var(--muted);margin-left:1px;}
.kpi .lbl{font-size:10px;font-weight:700;color:var(--navy2);text-transform:uppercase;letter-spacing:.3px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;margin-top:3px;}
.kpi.hero .lbl{font-size:14px;}
.kpi .t{font-size:11px;font-weight:600;margin-top:auto;padding-top:8px;}
.kpi-sub{display:flex;flex-wrap:wrap;gap:2px 8px;font-size:9px;color:var(--muted);margin-top:6px;line-height:1.3;}
.kpi-sub b{color:var(--navy);font-weight:700;}
.up{color:var(--green);}.down{color:var(--red);}.flat{color:var(--muted);}
/* SLA table fills the whole panel body; rows share the height evenly. */
table{width:100%;border-collapse:collapse;font-size:13px;height:100%;}
.bd > table{flex:1;}
th,td{padding:8px 10px;text-align:center;border:1px solid var(--line);vertical-align:middle;}
thead th{background:var(--navy);color:#fff;font-weight:600;}
tbody th{background:var(--ice-light);color:var(--navy);font-weight:700;text-align:left;}
/* Whole SLA cell is filled with the status colour, computed from the value (matches the PPTX). */
td.b-ok,td.b-warn,td.b-ko{font-weight:700;}
.b-ok{background:#E4F3EA;color:var(--green);}
.b-warn{background:#FBF0D9;color:#9c7212;}
.b-ko{background:#F7E0E0;color:var(--red);}
.b-none{color:var(--muted);}
.chart{flex:1;min-height:0;display:flex;}
.chart svg{width:100%;height:100%;display:block;}
.legend{display:flex;flex-wrap:wrap;gap:12px;margin-top:8px;font-size:11px;color:var(--muted);}
/* Many KPIs: an equal grid of compact cards. */
.kpi-grid{display:grid;gap:8px;height:100%;}
.kpi-grid .kpi{padding:7px 9px;}
.kpi-grid .kpi .num{font-size:17px;}
.kpi-grid .kpi .lbl{font-size:9px;}
.kpi-grid .kpi .t{font-size:10px;padding-top:4px;}
/* Small multiples: one small chart per KPI, each on its own scale. */
.sm-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(118px,1fr));gap:8px;align-content:start;}
.sm{border:1px solid var(--line);border-radius:8px;padding:6px 8px;}
.sm-hd{display:flex;justify-content:space-between;align-items:baseline;gap:6px;font-size:10.5px;}
.sm-name{color:var(--navy2);font-weight:700;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
.sm-hd b{color:var(--navy);font-size:12px;}
.sm svg{width:100%;height:30px;display:block;margin-top:3px;}
/* KPI table: months in columns. */
.kt-wrap{overflow:auto;}
table.kt{font-size:11px;height:auto;}
.kt-split{display:grid;gap:10px;align-items:start;}
/* Many KPIs: a compact list, name / value / change. */
.kpi-list{display:grid;gap:4px 14px;align-content:start;}
table.kl{font-size:11px;height:auto;}
table.kl th,table.kl td{border:0;border-bottom:1px solid var(--line);padding:3px 4px;text-align:left;}
table.kl th{background:none;color:var(--navy2);font-weight:700;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:160px;}
table.kl td.v{text-align:right;font-weight:800;color:var(--navy);white-space:nowrap;}
table.kl td{white-space:nowrap;font-size:10px;font-weight:600;text-align:right;}
table.kt th,table.kt td{padding:4px 6px;}
table.kt tbody th{white-space:nowrap;}
table.kt tbody th i{display:inline-block;width:10px;height:3px;border-radius:2px;margin-right:5px;vertical-align:middle;}
.legend span{display:flex;align-items:center;gap:5px;}
/* Le nom d'une echelle, en tete de son groupe de courbes. */
.legend .legend-grp{font-weight:700;color:var(--navy2);margin-left:4px;}
.legend .legend-grp:first-child{margin-left:0;}
.legend i{width:14px;height:3px;border-radius:2px;display:inline-block;}
/* Uniform event row: date / type (colour chip) / description. */
.ev-list{list-style:none;}
.ev-list li{display:flex;align-items:center;gap:10px;padding:9px 2px;border-bottom:1px solid var(--line);}
.ev-list li:last-child{border-bottom:none;}
.ev-date{color:var(--muted);font-size:12px;font-weight:700;width:52px;flex:0 0 auto;}
.ev-type{font-size:11.5px;font-weight:700;color:var(--navy2);background:var(--ice-light);border:1px solid var(--ice-line);padding:2px 9px;border-radius:5px;flex:0 0 auto;min-width:52px;text-align:center;white-space:nowrap;}
.ev-desc{flex:1;font-size:13px;color:var(--txt);}
.muted{color:var(--muted);}
.empty{color:var(--muted);font-size:12px;font-style:italic;padding:6px 2px;}
"""


def _svg_line_chart(chart: dict, empty: str) -> str:
    """Server-render a multi-series line chart as SVG. Missing points (None) are gaps.

    A chart carrying ``y2_max`` has two scales: the series flagged ``axis: "right"``
    are plotted against it and its graduations are written along the right edge. The
    grid stays shared, so both scales are cut in the same four steps and the curves
    keep a common horizontal reference."""
    series = [s for s in (chart.get("series") or []) if any(v is not None for v in (s.get("data") or []))]
    labels = chart.get("labels") or []
    y_max = float(chart.get("y_max") or 100) or 100
    y_min = float(chart.get("y_min") or 0)
    span = (y_max - y_min) or 1
    if not series:
        return f"<div class='empty'>{escape(empty)}</div>"
    two = bool(chart.get("y2_max")) and any(s.get("axis") == "right" for s in series)
    y2_max = float(chart.get("y2_max") or 100) or 100
    y2_min = float(chart.get("y2_min") or 0)
    span2 = (y2_max - y2_min) or 1
    # The right graduations need their own margin, otherwise they would sit on the curves.
    W, H, pl, pt, pb = 560, 190, 34, 12, 24
    pr = 34 if two else 14
    iw, ih = W - pl - pr, H - pt - pb
    n = max(len(labels), max((len(s["data"]) for s in series), default=0), 2)

    def x(i):
        return pl + (iw * i / (n - 1))

    def y(v, right=False):
        if right:
            return pt + ih - (ih * (float(v) - y2_min) / span2)
        return pt + ih - (ih * (float(v) - y_min) / span)

    out = []
    for g in range(5):
        yy = pt + ih * g / 4
        out.append(f'<line x1="{pl}" y1="{yy:.1f}" x2="{W-pr}" y2="{yy:.1f}" stroke="#E7ECF2" stroke-width="1"/>')
        out.append(f'<text x="{pl-6}" y="{yy+3:.1f}" font-size="9" fill="#6B7C90" text-anchor="end">{round(y_max - span*g/4)}</text>')
        if two:
            out.append(f'<text x="{W-pr+6}" y="{yy+3:.1f}" font-size="9" fill="#6B7C90" text-anchor="start">{round(y2_max - span2*g/4)}</text>')
    out.append(f'<line x1="{pl}" y1="{pt}" x2="{pl}" y2="{pt+ih}" stroke="#B7C2CF" stroke-width="1"/>')
    out.append(f'<line x1="{pl}" y1="{pt+ih}" x2="{W-pr}" y2="{pt+ih}" stroke="#B7C2CF" stroke-width="1"/>')
    if two:
        out.append(f'<line x1="{W-pr}" y1="{pt}" x2="{W-pr}" y2="{pt+ih}" stroke="#B7C2CF" stroke-width="1"/>')
    for i, m in enumerate(labels):
        out.append(f'<text x="{x(i):.1f}" y="{H-8}" font-size="9" fill="#6B7C90" text-anchor="middle">{escape(str(m))}</text>')
    for s in series:
        color = escape(str(s.get("color") or NAVY))
        right = two and s.get("axis") == "right"
        pts = [(i, v) for i, v in enumerate(s["data"]) if v is not None]
        if pts:
            # Line only (no point markers).
            d = " ".join(("M" if j == 0 else "L") + f"{x(i):.1f} {y(v, right):.1f}" for j, (i, v) in enumerate(pts))
            out.append(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="2.2" stroke-linejoin="round" stroke-linecap="round"/>')
            # The latest month is marked: a single month (a platform's first steerco)
            # drew nothing at all, a line needs two points.
            li, lv = pts[-1]
            out.append(f'<circle cx="{x(li):.1f}" cy="{y(lv, right):.1f}" r="3.2" fill="{color}"/>')
    return f'<svg viewBox="0 0 {W} {H}" preserveAspectRatio="none" width="100%">{"".join(out)}</svg>'


def _series_name(s: dict, right_note: str) -> str:
    """A series name, telling which scale reads it when the chart has two.

    Sert au PPTX, dont la legende est celle de PowerPoint: on n'y range rien, la
    seule place pour le dire est le nom de la serie. C'est aussi l'usage d'Excel."""
    name = str(s.get("name") or "")
    return f"{name} ({right_note})" if right_note and s.get("axis") == "right" else name


def _legend(series: list[dict], L: dict | None = None) -> str:
    """La legende d'un graphe, en HTML.

    A deux echelles, elle se **range en deux groupes nommes** au lieu de repeter
    « axe droit » derriere chaque courbe concernee: avec deux courbes a droite la
    mention etait ecrite deux fois pour dire une seule chose, et la legende passait
    a trois lignes en rognant d'autant la hauteur du graphe."""
    drawn = [s for s in (series or []) if any(v is not None for v in (s.get("data") or []))]

    def chip(s: dict) -> str:
        return (f'<span><i style="background:{escape(str(s.get("color") or NAVY))}"></i>'
                f'{escape(str(s.get("name") or ""))}</span>')

    if not L or not any(s.get("axis") == "right" for s in drawn):
        return "".join(chip(s) for s in drawn)
    out = []
    for key, on_right in (("axis_left", False), ("axis_right", True)):
        group = [s for s in drawn if (s.get("axis") == "right") is on_right]
        if group:
            out.append(f'<span class="legend-grp">{escape(L[key])}</span>'
                       + "".join(chip(s) for s in group))
    return "".join(out)


def _grid_cols(n: int) -> int:
    """Columns for n equal tiles in a half-slide panel: at most 5 wide."""
    return min(5, max(3, -(-n // 3)))


def _sm_cols(n: int) -> int:
    """Columns of the small multiples: 6 wide past 25 KPIs, so the rows keep a
    readable height."""
    if n <= 4:
        return max(1, n)
    return 6 if n > 25 else _grid_cols(n)


def _list_cols(n: int) -> int:
    """Columns of the compact KPI list (past CARDS_GRID_MAX KPIs)."""
    return 2 if n <= 24 else 3


# The body of a half-slide panel on the standard slide, in inches (see the grid of
# _render_pptx). The HTML preview lays its tables out on the same geometry, so the
# preview splits a table where the slide does.
STD_BODY_W, STD_BODY_H = 5.83, 1.84
# Width of one bold Calibri character per point of font size, in inches: names are
# cut on it. Measured on PowerPoint's rendering (0.0062 let bold names wrap).
BOLD_CHAR_IN = 0.0074
TABLE_MIN_ROW_IN = 0.135
MONTH_COL_IN = 0.46


def _name_width_in(names, size) -> float:
    longest = max((len(str(n or "")) for n in names), default=6)
    return 0.12 + longest * BOLD_CHAR_IN * _fs(size)


def _table_plan(names: list[str], months: list, w_in: float, h_in: float) -> dict:
    """How the month-by-month table fits a panel: how many side-by-side tables
    (as many as the KPIs need rows for), how wide the name column, and which
    months (the most recent that fit). Nothing is ever drawn past the panel."""
    rows_per = max(1, int(h_in / TABLE_MIN_ROW_IN) - 1)
    ntab = max(1, -(-len(names) // rows_per))
    size = 9 if ntab == 1 and len(names) <= 9 else (8 if len(names) <= 13 or ntab > 1 else 7)
    gap = 0.12
    tw = (w_in - gap * (ntab - 1)) / ntab
    name_w = min(tw * 0.5, _name_width_in(names, size))
    fit = max(1, int((tw - name_w) / MONTH_COL_IN))
    per = -(-len(names) // ntab)
    return {"ntab": ntab, "per": per, "size": size, "tw": tw, "gap": gap,
            "name_w": name_w, "months": list(months)[-fit:]}


def _compact_num(v, dec: str = ".") -> str:
    """A value for a narrow cell: 1488889 reads 1.49 M, 20100 reads 20.1 k. Below
    10 000 the value is written as is."""
    if v is None:
        return "-"
    f = float(v)
    a = abs(f)
    if a >= 1_000_000:
        txt, unit = f"{f / 1_000_000:.2f}", "M"
    elif a >= 100_000:
        txt, unit = f"{f / 1000:.0f}", "k"
    elif a >= 10_000:
        txt, unit = f"{f / 1000:.1f}", "k"
    else:
        return _fmt_num(f).replace(".", dec)
    if "." in txt:
        txt = txt.rstrip("0").rstrip(".")
    return txt.replace(".", dec) + "\u00a0" + unit


def _dec(L: dict) -> str:
    return "," if L is I18N.get("fr") else "."


def _kpi_card_html(k: dict, hero: bool = False) -> str:
    """3 lines: (1) the number, (2) the name on a single line, (3) the trend at the
    bottom-left. Software Factory additionally shows its sub-metrics small."""
    trend = k.get("trend") or "flat"
    arrow = TREND_ARROW.get(trend, "▬")
    unit = f"<span class='unit'>{escape(str(k.get('unit')))}</span>" if k.get("unit") else ""
    delta = f"{arrow} {escape(str(k.get('delta')))}" if k.get("delta") else ""
    label = escape(str(k.get("label") or "-").upper())
    val = escape(str(k.get("value") or "-"))
    trend_html = f"<div class='t {TREND_CLASS.get(trend, 'flat')}'>{delta}</div>" if delta else ""
    sub = k.get("sub") or []
    sub_html = ""
    if sub:
        parts = "".join(
            f"<span>{escape(str(s.get('label') or ''))} <b>{escape(str(s.get('value') or '-'))}</b></span>"
            for s in sub
        )
        sub_html = f"<div class='kpi-sub'>{parts}</div>"
    return (f"<div class='kpi{' hero' if hero else ''}'>"
            f"<div class='num'>{val}{unit}</div>"
            f"<div class='lbl'>{label}</div>"
            f"{sub_html}{trend_html}</div>")


# Beyond this many KPIs, the cards drop the hero and shrink into a grid: every KPI
# stays on the slide (the PPTX used to keep the first five and drop the rest).
CARDS_HERO_MAX = 5
# Beyond this many, compact cards would need a third row, too short for a number
# and its change side by side: the KPIs become a list (name, value, change) in
# two or three columns.
CARDS_GRID_MAX = 10


def _card_cols(n: int) -> int:
    """Columns of the compact card grid: two rows at most."""
    return min(5, -(-n // 2))


def _compact_text(v, dec: str) -> str:
    """A typed value or change written compact when it is a plain number
    ("+54321" reads "+54,3 k"); anything else is kept as typed."""
    txt = str(v or "").strip()
    raw = txt.replace("\u00a0", "").replace(" ", "").replace(",", ".")
    sign = raw[:1] if raw[:1] in "+-" else ""
    try:
        num = float(raw[1:] if sign else raw)
    except ValueError:
        return txt
    return sign + _compact_num(num, dec)


def _kpi_cards(kpis: list[dict], L: dict) -> str:
    """First KPI (Users) on its own, centred and wider at the top; the rest in a row
    below (Landing Zone / K8aaS / DBaaS / Software Factory, the last with sub-metrics).
    More than CARDS_HERO_MAX: a compact grid of equal cards, all of them."""
    if not kpis:
        return f"<div class='empty'>{escape(L['no_kpi'])}</div>"
    if len(kpis) > CARDS_GRID_MAX:
        cols = _list_cols(len(kpis))
        per = -(-len(kpis) // cols)
        # Three columns are narrow, as on the slide: numbers compact, and the change
        # becomes a coloured arrow before the value.
        narrow = cols > 2

        def row(k):
            trend = k.get("trend") or "flat"
            cls = TREND_CLASS.get(trend, "flat")
            if narrow:
                arrow = f"<span class='{cls}'>{TREND_ARROW.get(trend, '')}</span> " if k.get("delta") else ""
                return (f"<tr><th>{escape(str(k.get('label') or '-'))}</th>"
                        f"<td class='v'>{arrow}{escape(_compact_text(k.get('value') or '-', _dec(L)))}</td></tr>")
            delta = f"{TREND_ARROW.get(trend, '')} {escape(str(k.get('delta')))}" if k.get("delta") else ""
            return (f"<tr><th>{escape(str(k.get('label') or '-'))}</th>"
                    f"<td class='v'>{escape(str(k.get('value') or '-'))}</td>"
                    f"<td class='{cls}'>{delta}</td></tr>")
        blocks = "".join(f"<table class='kl'><tbody>{''.join(row(k) for k in kpis[c * per:(c + 1) * per])}</tbody></table>"
                         for c in range(cols))
        return f"<div class='kpi-list' style='grid-template-columns:repeat({cols},1fr)'>{blocks}</div>"
    if len(kpis) > CARDS_HERO_MAX:
        cols = _card_cols(len(kpis))
        cards = "".join(_kpi_card_html({**k, "sub": []}) for k in kpis)
        return f"<div class='kpi-grid' style='grid-template-columns:repeat({cols},1fr)'>{cards}</div>"
    hero = _kpi_card_html(kpis[0], hero=True)
    rest = "".join(_kpi_card_html(k) for k in kpis[1:])
    return (f"<div class='kpi-wrap'>"
            f"<div class='kpi-hero-row'>{hero}</div>"
            f"<div class='kpi-row'>{rest}</div></div>")


def _row_label(period: str, L: dict) -> str:
    return {"__current__": L["current"], "__trailing__": L["trailing"]}.get(period, period)


def _sla_table(sla: dict, L: dict) -> str:
    services = (sla or {}).get("services") or []
    rows = (sla or {}).get("rows") or []
    if not services or not rows:
        return f"<div class='empty'>{escape(L['no_sla'])}</div>"
    head = "".join(f"<th>{escape(str(s))}</th>" for s in services)
    body = []
    for r in rows:
        cells = r.get("cells") or []
        tds = []
        for i in range(len(services)):
            c = cells[i] if i < len(cells) else {}
            v = escape(str((c or {}).get("v") or "-"))
            cls = SLA_CLASS.get((c or {}).get("s"), "b-none")
            tds.append(f'<td class="{cls}">{v}</td>')
        body.append(f"<tr><th>{escape(_row_label(str(r.get('period') or '-'), L))}</th>{''.join(tds)}</tr>")
    return (f"<table><thead><tr><th>{escape(L['period'])}</th>{head}</tr></thead>"
            f"<tbody>{''.join(body)}</tbody></table>")


def _as_event(e) -> dict:
    """Ramener un evenement a la forme que les rendus attendent.

    Le relevé est un blob sans schema: on peut y trouver une chaine la ou l'ecran
    ecrit un dictionnaire (un import, un appel d'API, une version anterieure). La
    lire comme un texte sans date ni type rend un document incomplet; refuser de la
    lire n'en rend aucun.
    """
    if isinstance(e, dict):
        return e
    return {"text": "" if e is None else str(e)}


def _events_list(events: list, L: dict) -> str:
    """Uniform event row: date / type (colour chip) / description. The chip is tinted
    with the event's severity (the "Gravité" entered in the wizard / the Excel)."""
    if not events:
        return f"<div class='empty'>{escape(L['no_event'])}</div>"
    items = []
    for raw in events:
        e = _as_event(raw)
        typ = escape(str(e.get("tag") or "-"))
        sev = e.get("sev") if e.get("sev") in SEV_FG else None
        chip = (f' style="background:{SEV_BG[sev]};color:{SEV_FG[sev]};border-color:{SEV_FG[sev]}"'
                if sev else "")
        items.append(
            f'<li><span class="ev-date">{escape(str(e.get("date") or ""))}</span>'
            f'<span class="ev-type"{chip}>{typ}</span>'
            f'<span class="ev-desc">{escape(str(e.get("text") or ""))}</span></li>'
        )
    return f'<ul class="ev-list">{"".join(items)}</ul>'


def _panel(title: str, sub: str, body: str) -> str:
    subhtml = f' <span class="sub">{sub}</span>' if sub else ""
    return f'<div class="panel"><div class="hd">{title}{subhtml}</div><div class="bd">{body}</div></div>'


def _fmt_num(v) -> str:
    """A value as the cards show it: no trailing .0, thousands kept compact."""
    if v is None:
        return "-"
    f = float(v)
    return str(int(f)) if f.is_integer() else f"{f:.1f}"


def _last(data: list):
    return next((v for v in reversed(data or []) if v is not None), None)


def _sparkline_svg(s: dict) -> str:
    """One KPI's year as a small curve on its own scale (small multiples)."""
    pts = [(i, v) for i, v in enumerate(s.get("data") or []) if v is not None]
    n = max(len(s.get("data") or []), 2)
    if not pts:
        return ""
    lo, hi = min(v for _, v in pts), max(v for _, v in pts)
    span = (hi - lo) or 1
    W, H = 100, 30
    xy = [(W * i / (n - 1), H - 3 - (H - 6) * (v - lo) / span) for i, v in pts]
    d = " ".join(("M" if j == 0 else "L") + f"{x:.1f} {y:.1f}" for j, (x, y) in enumerate(xy))
    lx, ly = xy[-1]
    color = escape(str(s.get("color") or NAVY))
    return (f'<svg viewBox="0 0 {W} {H}" preserveAspectRatio="none">'
            f'<path d="{d}" fill="none" stroke="{color}" stroke-width="2" vector-effect="non-scaling-stroke"/>'
            f'<circle cx="{lx:.1f}" cy="{ly:.1f}" r="2.2" fill="{color}"/></svg>')


def _small_multiples_html(chart: dict, L: dict) -> str:
    series = [s for s in (chart.get("series") or []) if any(v is not None for v in (s.get("data") or []))]
    if not series:
        return f"<div class='empty'>{escape(L['no_data'])}</div>"
    cells = "".join(
        f"<div class='sm'><div class='sm-hd'><span class='sm-name'>{escape(str(s.get('name') or ''))}</span>"
        f"<b>{escape(_compact_num(_last(s.get('data')), _dec(L)))}</b></div>{_sparkline_svg(s)}</div>"
        for s in series)
    # Same columns as the slide (small_multiples in _render_pptx): the preview is the export.
    cols = _sm_cols(len(series))
    return f"<div class='sm-grid' style='grid-template-columns:repeat({cols},minmax(0,1fr))'>{cells}</div>"


def _chart_table_html(chart: dict, L: dict) -> str:
    """The KPIs month by month: one row per KPI, the months that carry a value.
    Split as the slide splits it (_table_plan on the standard panel)."""
    series = [s for s in (chart.get("series") or []) if any(v is not None for v in (s.get("data") or []))]
    if not series:
        return f"<div class='empty'>{escape(L['no_data'])}</div>"
    labels = chart.get("labels") or []
    cols = [i for i in range(len(labels)) if any(i < len(s["data"]) and s["data"][i] is not None for s in series)]
    plan = _table_plan([s.get("name") for s in series], cols, STD_BODY_W, STD_BODY_H)
    dec = _dec(L)

    def table(part, months):
        head = "".join(f"<th>{escape(labels[i])}</th>" for i in months)
        rows = "".join(
            f"<tr><th><i style='background:{escape(str(s.get('color') or NAVY))}'></i>{escape(str(s.get('name') or ''))}</th>"
            + "".join(f"<td>{escape(_compact_num(s['data'][i] if i < len(s['data']) else None, dec))}</td>" for i in months)
            + "</tr>" for s in part)
        return f"<table class='kt'><thead><tr><th></th>{head}</tr></thead><tbody>{rows}</tbody></table>"

    per = plan["per"]
    blocks = "".join(table(series[t * per:(t + 1) * per], plan["months"]) for t in range(plan["ntab"]))
    return (f"<div class='kt-wrap kt-split' style='grid-template-columns:repeat({plan['ntab']},minmax(0,1fr))'>"
            f"{blocks}</div>")


def _chart_body(chart: dict, L: dict) -> str:
    mode = chart.get("mode") or "lines"
    if mode == "small_multiples":
        return _small_multiples_html(chart, L)
    if mode == "table":
        return _chart_table_html(chart, L)
    # Deux echelles sans marque, et un lecteur n'a aucun moyen de savoir ce que
    # vaut une ligne: la legende dit donc quelle courbe se lit de quel cote.
    return (f'<div class="chart">{_svg_line_chart(chart, L["no_data"])}</div>'
            f'<div class="legend">{_legend(chart.get("series") or [], L)}</div>')


def _onepager(squad_name: str, period: str, data: dict, L: dict) -> str:
    """One squad's KPI one-pager: header band, then a 2x2 panel grid (row 1 = KPIs |
    KPI chart, row 2 = SLA | incidents chart) with identical panels/gutters, then the
    last/next events row - every column and row edge lines up."""
    d = data or {}
    # The charts span the report's calendar year: their sub-labels show that year.
    year = period.split("-")[0]
    kpi_sub = L["kpi_chart_sub"].format(year=year)
    inc_sub = L["inc_chart_sub"].format(year=year)
    return (
        '<div class="page">'
        f'<div class="hdr"><h1>{escape(squad_name)}</h1><div class="date">{escape(_period_long(period, L))}'
        + (f'<div class="revised">{escape(L["revised"].format(date=d["revised"]))}</div>' if d.get("revised") else "")
        + '</div></div>'
        '<div class="grid">'
        + _panel(escape(L["key_figures"]), "", _kpi_cards(d.get("kpis") or [], L))
        + _panel(escape(L["kpi_chart"]), escape(kpi_sub), _chart_body(d.get("kpi_chart") or {}, L))
        + _panel(L["sla"], "", _sla_table(d.get("sla") or {}, L))
        + _panel(escape(L["inc_chart"]), escape(inc_sub), _chart_body(d.get("incidents_chart") or {}, L))
        + '</div>'
        '<div class="events-grid">'
        + _panel(escape(L["last_events"]), "", _events_list(d.get("last_events") or [], L))
        + _panel(escape(L["next_events"]), "", _events_list(d.get("next_events") or [], L))
        + '</div>'
        '</div>'
    )


def _document(title: str, body: str, lang: str) -> str:
    return (f"<!doctype html><html lang='{lang}'><head><meta charset='utf-8'>"
            f"<meta name='viewport' content='width=device-width, initial-scale=1.0'>"
            f"<title>{escape(title)}</title><style>{_PAGE_CSS}</style></head><body>{body}</body></html>")


def _footer_reserve(prs) -> float:
    """Inches to keep free at the bottom of each slide for the template's footer band
    (logo, page number, legal line). Zero for the plain default deck. Read from the
    master's own non-placeholder shapes that sit in the lower part of the slide, so the
    dense Steerco one-pager does not paint over the uploaded template's branding."""
    h = (prs.slide_height or 0) / 914400.0 or 7.5
    reserve = 0.0
    try:
        for sh in prs.slide_masters[0].shapes:
            if sh.is_placeholder:      # placeholders are not rendered on a blank layout
                continue
            top = (sh.top or 0) / 914400.0
            if top > h * 0.6:          # a shape anchored in the bottom 40% = footer zone
                reserve = max(reserve, h - top)
    except Exception:                  # pragma: no cover - defensive
        pass
    return min(reserve, h * 0.2)       # cap so a pathological template can't eat the slide


# Axis ids of the secondary pair. Any value works as long as it is unique inside the
# chart part; python-pptx draws its own from a range that never reaches these.
_AX_CAT2, _AX_VAL2 = "424242003", "424242004"


def _pptx_second_axis(ch, on_right: list[bool], chart: dict) -> None:
    """Replot the flagged series against a second value axis, drawn on the right.

    python-pptx exposes no secondary axis, so the chart part is edited directly: the
    series marked ``axis: "right"`` move into a second line group pointing at a fresh
    axis pair. That pair's value axis is drawn on the right edge with the y2 scale, and
    its category axis is hidden, the months being already written under the first one.
    The chart is cosmetic, so a template python-pptx lays out differently than expected
    loses the second axis rather than the export."""
    from copy import deepcopy
    from pptx.oxml.ns import qn

    def setval(parent, tag, value):
        el = parent.find(qn(tag))
        if el is not None:
            el.set("val", str(value))

    try:
        plot = ch._chartSpace.find(qn("c:chart")).find(qn("c:plotArea"))
        grp, cat_ax, val_ax = (plot.find(qn(t)) for t in ("c:lineChart", "c:catAx", "c:valAx"))
        if grp is None or cat_ax is None or val_ax is None:  # pragma: no cover - defensive
            return
        grp2, cat_ax2, val_ax2 = deepcopy(grp), deepcopy(cat_ax), deepcopy(val_ax)
        # Split the series: the left group keeps its own, the copy keeps the others.
        for group, wanted in ((grp, False), (grp2, True)):
            for i, ser in enumerate(group.findall(qn("c:ser"))):
                if on_right[i] is not wanted:
                    group.remove(ser)
        # The copied group is read by the new axis pair (cat first, val second).
        for el, axid in zip(grp2.findall(qn("c:axId")), (_AX_CAT2, _AX_VAL2)):
            el.set("val", axid)
        setval(cat_ax2, "c:axId", _AX_CAT2)
        setval(cat_ax2, "c:crossAx", _AX_VAL2)
        setval(cat_ax2, "c:delete", 1)          # the months are already under the first axis
        setval(val_ax2, "c:axId", _AX_VAL2)
        setval(val_ax2, "c:crossAx", _AX_CAT2)
        setval(val_ax2, "c:axPos", "r")
        setval(val_ax2, "c:crosses", "max")     # what puts it on the right edge
        gridlines = val_ax2.find(qn("c:majorGridlines"))
        if gridlines is not None:
            val_ax2.remove(gridlines)           # one grid is enough, the two scales share it
        scaling = val_ax2.find(qn("c:scaling"))
        for tag, value in (("c:max", chart.get("y2_max")), ("c:min", chart.get("y2_min") or 0)):
            el = scaling.find(qn(tag))
            if el is None:                      # pragma: no cover - set just above by python-pptx
                el = scaling.makeelement(qn(tag), {})
                scaling.append(el)
            el.set("val", str(float(value or 0)))
        grp.addnext(grp2)
        val_ax.addnext(cat_ax2)
        cat_ax2.addnext(val_ax2)
    except Exception:  # pragma: no cover - defensive
        pass


def _render_pptx(squads: list[dict], period: str, L: dict) -> bytes:
    """Native PPTX: one 16:9 slide per squad, same layout as the HTML (left KPIs+SLA,
    right KPI chart over incidents chart, bottom events). Built on the uploaded export
    template when one is configured (Admin), so slides carry the org's branding."""
    from .. import pptxtpl
    prs = pptxtpl.new_deck()
    steerco_deck(prs, squads, period, L)["platform"](None)
    return pptxtpl.save_deck(prs)


def steerco_deck(prs, squads: list[dict], period: str, L: dict) -> dict:
    """The platform section drawer bound to one deck (one slide per platform), and
    each panel of the one-pager as a part a free layout can place in any frame."""
    from .. import pptxtpl
    from ..exportspec import block_on, sparam
    from pptx.chart.data import CategoryChartData
    from pptx.dml.color import RGBColor
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
    from pptx.util import Emu, Inches, Pt

    def rgb(h):
        h = (h or "#000000").lstrip("#")
        return RGBColor(int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))

    NAVY = pptxtpl.color("primary", globals()["NAVY"])

    def add_text(slide, x, y, w, h, text, size=12, bold=False, color="#1B2A3D"):
        tf = slide.shapes.add_textbox(x, y, w, h).text_frame
        tf.word_wrap = True
        r = tf.paragraphs[0].add_run(); r.text = text
        r.font.size = Pt(_fs(size)); r.font.bold = bold; r.font.color.rgb = rgb(color)
        return tf

    def no_shadow(s):
        s.shadow.inherit = False

    def panel(slide, x, y, w, h):
        p = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, x, y, w, h)
        p.fill.solid(); p.fill.fore_color.rgb = rgb("#FFFFFF")
        p.line.color.rgb = rgb("#E1E7EF"); p.line.width = Pt(0.75); no_shadow(p)
        return p

    def titled_panel(slide, x, y, w, h, title, sub=""):
        """Panel + tinted header strip (navy title). x/y/w/h are inches; returns the
        inner body box (bx, by, bw, bh) in inches."""
        panel(slide, Inches(x), Inches(y), Inches(w), Inches(h))
        strip = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(0.34))
        strip.fill.solid(); strip.fill.fore_color.rgb = rgb("#EDF2F8")
        strip.line.fill.background(); no_shadow(strip)
        tf = strip.text_frame; tf.word_wrap = True
        tf.margin_left = Inches(0.14); tf.margin_top = Inches(0.03); tf.margin_bottom = Inches(0.02)
        r = tf.paragraphs[0].add_run(); r.text = title.upper()
        r.font.size = Pt(_fs(12)); r.font.bold = True; r.font.color.rgb = rgb(NAVY)
        if sub:
            rs = tf.paragraphs[0].add_run(); rs.text = "  " + sub.replace("&amp;", "&")
            rs.font.size = Pt(_fs(10)); rs.font.color.rgb = rgb("#6B7C90")
        return x + 0.14, y + 0.44, w - 0.28, h - 0.56

    def kpi_card(slide, x, y, w, h, k, hero=False, compact=False):
        """3 lines: (1) number, (2) name on one line, (3) trend at the bottom-left.
        Software Factory also shows its sub-metrics small. x/y/w/h in EMU."""
        card = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, x, y, w, h)
        card.fill.solid(); card.fill.fore_color.rgb = rgb("#FFFFFF")
        card.line.color.rgb = rgb("#AFC0D6"); card.line.width = Pt(1.0); no_shadow(card)
        num_sz = 24 if hero else (14 if compact else 19)
        lbl_sz = 13 if hero else (8 if compact else 9)
        pad = Inches(0.1)
        iw = w - Inches(0.16)
        unit = str(k.get("unit")) if k.get("unit") else ""
        trend = k.get("trend") if k.get("trend") in ("up", "down", "flat") else "flat"
        tcolor = {"up": "#2E9E5B", "down": "#D24545", "flat": "#6B7C90"}[trend]

        def box(yy, hh, wrap=False):
            tf = slide.shapes.add_textbox(x + pad, yy, iw, hh).text_frame
            tf.word_wrap = wrap
            tf.margin_left = 0; tf.margin_right = 0; tf.margin_top = Emu(9000); tf.margin_bottom = Emu(9000)
            return tf

        yy = y + Inches(0.05 if compact else 0.07)
        num_h = Inches(0.36 if hero else (0.24 if compact else 0.28))
        nbox = box(yy, num_h)
        rn = nbox.paragraphs[0].add_run(); rn.text = f"{k.get('value') or '-'}{unit}"
        rn.font.size = Pt(_fs(num_sz)); rn.font.bold = True; rn.font.color.rgb = rgb(NAVY)
        yy += num_h
        # Name: dedicated box, no wrap -> always a single line.
        lbox = box(yy, Inches(0.2))
        # La casse saisie est gardee: en majuscules, « K8aaS » devenait « K8AAS ».
        label = str(k.get("label") or "-")
        if compact:
            label = _cut(label, max(4, int((w / 914400 - 0.18) / (0.0064 * _fs(lbl_sz)))))
        rl = lbox.paragraphs[0].add_run(); rl.text = label
        rl.font.size = Pt(_fs(lbl_sz)); rl.font.bold = True; rl.font.color.rgb = rgb("#141B47")
        yy += Inches(0.2)
        sub = k.get("sub") or []
        if sub:
            # Un libelle et sa valeur ne se separent jamais (espace insecable):
            # coupes par le retour a la ligne, on lisait « Artifactory » puis
            # « 730 SonarQube 878 », la valeur sous le mauvais nom. La boite
            # s'arrete au bord de la carte.
            sbox = box(yy, max(Inches(0.2), y + h - yy - Inches(0.06)), wrap=True)
            p = sbox.paragraphs[0]
            for i, s in enumerate(sub):
                label = str(s.get("label") or "").replace(" ", "\u00a0")
                rl2 = p.add_run(); rl2.text = ("  " if i else "") + f"{label}\u00a0"
                rl2.font.size = Pt(_fs(7)); rl2.font.color.rgb = rgb("#64748B")
                rv2 = p.add_run(); rv2.text = f"{s.get('value') or '-'}"
                rv2.font.size = Pt(_fs(7)); rv2.font.bold = True; rv2.font.color.rgb = rgb(NAVY)
        # Trend: inline for the hero (right under the name), bottom-left otherwise.
        # A card with sub-metrics has them at the bottom: its trend goes on the
        # number's line, at the right, instead of over « GitLab 325 ».
        if k.get("delta"):
            ty = yy if hero else (y + h - Inches(0.26))
            # A compact card keeps its trend on a line of its own when the card is
            # tall enough, else on the number's line, at the right and smaller.
            tight = compact and h < Inches(0.68)
            if compact and not tight:
                ty = y + h - Inches(0.22)
            if (sub or tight) and not hero:
                ty = y + Inches(0.07 if tight else 0.1)
            tbox = box(ty, Inches(0.22))
            if (sub or tight) and not hero:
                tbox.paragraphs[0].alignment = PP_ALIGN.RIGHT
            rt = tbox.paragraphs[0].add_run(); rt.text = f"{TREND_ARROW.get(trend, '▬')} {k.get('delta')}".strip()
            rt.font.size = Pt(_fs(10 if hero else (7 if tight else 9))); rt.font.bold = True; rt.font.color.rgb = rgb(tcolor)

    def set_cell(cell, fill, color, size=10, bold=False):
        cell.fill.solid(); cell.fill.fore_color.rgb = rgb(fill)
        cell.vertical_anchor = MSO_ANCHOR.MIDDLE
        cell.margin_top = Emu(14000); cell.margin_bottom = Emu(14000)
        for p in cell.text_frame.paragraphs:
            p.alignment = PP_ALIGN.CENTER
            for r in p.runs:
                r.font.size = Pt(_fs(size)); r.font.bold = bold; r.font.color.rgb = rgb(color)

    def sla_table(slide, x, y, w, h, sla):
        services = sla.get("services") or []
        rows = sla.get("rows") or []
        if not services or not rows:
            return
        nrows, ncols = len(rows) + 1, len(services) + 1
        tbl = slide.shapes.add_table(nrows, ncols, x, y, w, Inches(h)).table
        # Header a touch shorter, data rows share the rest so the table fills the box.
        head_h = min(0.42, h / nrows)
        data_h = (h - head_h) / (nrows - 1) if nrows > 1 else head_h
        tbl.rows[0].height = Inches(head_h)
        for i in range(1, nrows):
            tbl.rows[i].height = Inches(data_h)
        for j, txt in enumerate([L["period"]] + [str(s) for s in services]):
            tbl.cell(0, j).text = txt
            set_cell(tbl.cell(0, j), NAVY, "#FFFFFF", bold=True)
        fills = {"ok": "#E4F3EA", "warn": "#FBF0D9", "ko": "#F7E0E0"}
        texts = {"ok": "#2E9E5B", "warn": "#9C7212", "ko": "#D24545"}
        for i, r in enumerate(rows):
            tbl.cell(i + 1, 0).text = _row_label(str(r.get("period", "-")), L)
            set_cell(tbl.cell(i + 1, 0), "#EEF4F8", NAVY, bold=True)
            cells = r.get("cells") or []
            for j in range(len(services)):
                cell = cells[j] if j < len(cells) else {}
                s = (cell or {}).get("s")
                v = str((cell or {}).get("v", "-"))
                if L is I18N["en"]:
                    v = v.replace(",", ".")   # 99.1%, not the French 99,1%
                tbl.cell(i + 1, j + 1).text = v
                set_cell(tbl.cell(i + 1, j + 1), fills.get(s, "#FFFFFF"), texts.get(s, "#6B7C90"), bold=True)

    def sla_fits(sla, w):
        """The table holds when every service name sits in its column on two
        lines at most, without breaking a word. Past that, PowerPoint wrapped the
        headers letter by letter and the table ran out of its card."""
        services = [str(s) for s in sla.get("services") or []]
        col = (w - 1.2) / max(1, len(services))
        cw = BOLD_CHAR_IN * _fs(10)
        cpl = int((col - 0.1) / cw)
        for name in services:
            words = name.split() or [""]
            if max(len(x) for x in words) > cpl or wrap_lines(name, max(1, cpl)) > 2:
                return False
        return True

    def sla_list(slide, x, y, w, h, sla):
        """Many services: one line each (service, then a value per row of the
        table), in two or three columns of native tables, like the KPI list. What
        the panel cannot hold goes to the detail slide."""
        services = [str(s) for s in sla.get("services") or []]
        rows = sla.get("rows") or []
        size = 8
        row_h = 0.22
        per_max = max(1, int((h - row_h) / row_h))
        cols = 2 if len(services) <= 2 * per_max else 3
        cap = cols * per_max
        items = list(range(len(services)))
        note = None
        if len(services) > cap and over.get("on"):
            over["sla"] = sla
            items = items[:cap - 1]
            note = _more_next(len(services) - len(items))
        entries = items + ([None] if note else [])   # None: the « +N » line
        per = -(-len(entries) // cols)
        gap = 0.15
        tw = (w - gap * (cols - 1)) / cols
        val_w = min(0.75, tw * 0.24)
        fills = {"ok": "#E4F3EA", "warn": "#FBF0D9", "ko": "#F7E0E0"}
        texts = {"ok": "#2E9E5B", "warn": "#9C7212", "ko": "#D24545"}
        name_w = tw - val_w * len(rows)
        room = max(5, int((name_w - 0.08) / (BOLD_CHAR_IN * _fs(size))))
        short = {"__current__": L["current_short"], "__trailing__": L["trailing_short"]}
        svc_names = _cut_labels(services, room)
        heads = [L["h_service"]] + [short.get(str(r.get("period")), _row_label(str(r.get("period", "-")), L))
                                    for r in rows]
        for c in range(cols):
            part = entries[c * per:(c + 1) * per]
            extra = 1 if part and part[-1] is None else 0
            part = [si for si in part if si is not None]
            if not part and not extra:
                continue
            n = len(part) + extra + 1
            tbl = slide.shapes.add_table(n, 1 + len(rows), Inches(x + c * (tw + gap)), Inches(y),
                                         Inches(tw), Inches(row_h * n)).table
            tbl.columns[0].width = Inches(name_w)
            for j in range(len(rows)):
                tbl.columns[j + 1].width = Inches(val_w)
            for j, txt in enumerate(heads):
                cell = tbl.cell(0, j)
                cell.text = _cut(txt, room if j == 0 else 14)
                set_cell(cell, NAVY, "#FFFFFF", size=size - 1, bold=True)
            for r, si in enumerate(part, start=1):
                fill = "#FFFFFF" if r % 2 else "#F4F7FB"
                cell = tbl.cell(r, 0)
                cell.text = svc_names[si]
                set_cell(cell, fill, NAVY, size=size, bold=True)
                cell.text_frame.paragraphs[0].alignment = PP_ALIGN.LEFT
                for j, row in enumerate(rows):
                    cells = row.get("cells") or []
                    cv = cells[si] if si < len(cells) else {}
                    v = str((cv or {}).get("v", "-"))
                    if L is I18N["en"]:
                        v = v.replace(",", ".")
                    cell = tbl.cell(r, j + 1)
                    cell.text = v
                    s = (cv or {}).get("s")
                    set_cell(cell, fills.get(s, "#FFFFFF"), texts.get(s, "#6B7C90"), size=size, bold=True)
            if extra:
                r = len(part) + 1
                tbl.cell(r, 0).merge(tbl.cell(r, len(rows)))
                tbl.cell(r, 0).text = note
                set_cell(tbl.cell(r, 0), "#FFFFFF", "#6B7C90", size=size)
                tbl.cell(r, 0).text_frame.paragraphs[0].alignment = PP_ALIGN.LEFT
            for r in range(n):
                tbl.rows[r].height = Inches(row_h)
                for j in range(1 + len(rows)):
                    cl = tbl.cell(r, j)
                    cl.margin_top = cl.margin_bottom = Emu(0)
                    cl.margin_left = cl.margin_right = Inches(0.04)
                    cl.text_frame.word_wrap = False

    def mark_last(ps, s):
        """A dot on the latest month of a curve: with a single month (a platform's
        first steerco) the line chart drew nothing, a line needs two points."""
        from pptx.enum.chart import XL_MARKER_STYLE
        idx = [i for i, v in enumerate(s.get("data") or []) if v is not None]
        if not idx:
            return
        pt = ps.points[idx[-1]]
        pt.marker.style = XL_MARKER_STYLE.CIRCLE
        pt.marker.size = 6
        pt.marker.format.fill.solid()
        pt.marker.format.fill.fore_color.rgb = rgb(s.get("color") or NAVY)
        pt.marker.format.line.color.rgb = rgb(s.get("color") or NAVY)

    def legend(slide, x, bottom, w, series, two, box_h) -> int:
        """A compact legend at the bottom of the chart box: a coloured dash and the
        name of each curve, grouped under "left axis" / "right axis" when the chart
        has two scales. Its real height is computed (it wraps), the font shrinks
        until it takes at most 40 % of the box: it never runs off the panel.
        Returns the height it takes (EMU), which the chart gives up."""
        groups = [(None, series)]
        if two:
            groups = [(L[key], [s for s in series if (s.get("axis") == "right") is side])
                      for key, side in (("axis_left", False), ("axis_right", True))]
            groups = [g for g in groups if g[1]]

        def need(size):
            cpl = max(1, int((w / 914400 - 0.1) / (0.0068 * _fs(size))))
            widths = [len(g[0] or "") + 3 + sum(len(str(s.get("name") or "")) + 5 for s in g[1]) for g in groups]
            if sum(widths) + 6 * (len(widths) - 1) <= cpl:
                lines = 1
            else:
                lines = sum(-(-wd // cpl) for wd in widths)
            line_h = int(_fs(size) * 1.3 / 72 * 914400)
            return lines, lines * line_h + int(0.04 * 914400)

        size = 8
        lines, h = need(size)
        while h > box_h * 0.4 and size > 6:
            size -= 1
            lines, h = need(size)
        tf = slide.shapes.add_textbox(x, bottom - h, w, h).text_frame
        tf.word_wrap = True
        tf.margin_top = tf.margin_bottom = Emu(0)
        tf.margin_left = tf.margin_right = Inches(0.05)
        para = tf.paragraphs[0]
        para.alignment = PP_ALIGN.CENTER
        for gi, (label, items) in enumerate(groups):
            if gi and lines > 1:
                para = tf.add_paragraph(); para.alignment = PP_ALIGN.CENTER
            elif gi:
                sp = para.add_run(); sp.text = "      "; sp.font.size = Pt(_fs(size))
            if label:
                rl = para.add_run(); rl.text = label.upper() + "  "
                rl.font.size = Pt(_fs(max(6, size - 1))); rl.font.bold = True; rl.font.color.rgb = rgb("#6B7C90")
            for i, s in enumerate(items):
                rd = para.add_run(); rd.text = ("   " if i else "") + "\u2501 "
                rd.font.size = Pt(_fs(size)); rd.font.bold = True
                rd.font.color.rgb = rgb(s.get("color") or NAVY)
                rn = para.add_run(); rn.text = str(s.get("name") or "")
                rn.font.size = Pt(_fs(size)); rn.font.color.rgb = rgb("#3C4560")
        return h

    def line_chart(slide, x, y, w, h, chart):
        series = [s for s in (chart.get("series") or []) if any(v is not None for v in (s.get("data") or []))]
        if not series:
            add_text(slide, x, y, w, Inches(0.3), L["no_data"], size=10, color="#98A2B3")
            return
        on_right = [s.get("axis") == "right" for s in series]
        two = bool(chart.get("y2_max")) and any(on_right) and not all(on_right)
        # The legend is drawn by us, under the chart, grouped by axis like the HTML
        # one. PowerPoint's own legend sat over the plot (include_in_layout off), or
        # took a third of it once laid out, with "(right axis)" repeated after every
        # curve: three lines of legend for a chart of five.
        legend_h = legend(slide, x, y + h, w, series, two, h)
        cd = CategoryChartData()
        cd.categories = chart.get("labels") or [str(i + 1) for i in range(max(len(s["data"]) for s in series))]
        for s in series:
            cd.add_series(_series_name(s, L["axis_right"] if two else ""),
                          [None if v is None else float(v) for v in s["data"]])
        gf = slide.shapes.add_chart(XL_CHART_TYPE.LINE, x, y, w, h - legend_h, cd)
        ch = gf.chart
        ch.has_title = False
        ch.has_legend = False
        for i, ps in enumerate(ch.series):
            ps.format.line.color.rgb = rgb(series[i].get("color") or NAVY)
            ps.format.line.width = Pt(2)
            mark_last(ps, series[i])
        try:
            # The primary scale only has to hold the series that stayed on the left.
            ch.value_axis.maximum_scale = float(chart.get("y_max") or 100)
            ch.value_axis.minimum_scale = float(chart.get("y_min") or 0)
            ch.value_axis.tick_labels.font.size = Pt(_fs(8))
            ch.category_axis.tick_labels.font.size = Pt(_fs(8))
        except Exception:  # pragma: no cover
            pass
        if two:
            _pptx_second_axis(ch, on_right, chart)

    def kpi_chart(slide, x, y, w, h, chart):
        """The KPI panel's chart, drawn the way the platform chose (x/y/w/h in EMU)."""
        mode = chart.get("mode") or "lines"
        series = [s for s in (chart.get("series") or []) if any(v is not None for v in (s.get("data") or []))]
        if mode == "lines" or not series:
            line_chart(slide, x, y, w, h, chart)
        elif mode == "table":
            kpi_table(slide, x, y, w, h, chart, series)
        else:
            small_multiples(slide, x, y, w, h, chart, series)

    def small_multiples(slide, x, y, w, h, chart, series):
        """One small native chart per KPI, each on its own scale, name and last
        value above it. A dozen curves stay readable where one plot could not."""
        n = len(series)
        cols = _sm_cols(n)
        # Three rows at most: a fourth leaves each curve a few millimetres. The
        # rest, month by month, goes to the detail slide; the last cell says so.
        note = None
        if n > 3 * cols and over.get("on"):
            over["kpi_trend"] = (chart.get("labels") or [], series)
            note = _more_next(n - (3 * cols - 1))
            series = series[:3 * cols - 1]
            n = 3 * cols
        rows = -(-n // cols)
        gap = Inches(0.08)
        cw = (w - gap * (cols - 1)) // cols
        ch_h = (h - gap * (rows - 1)) // rows
        head = min(Inches(0.22), ch_h // 3)
        labels = chart.get("labels") or []
        vals = [_compact_num(_last(s.get("data")), _dec(L)) for s in series]
        room_all = int((cw / 914400 - 0.1) / (0.0058 * _fs(8))) - max((len(v) for v in vals), default=0) - 2
        names = _cut_labels([str(s.get("name") or "") for s in series], max(4, room_all))
        for i, s in enumerate(series):
            cx = x + (i % cols) * (cw + gap)
            cy = y + (i // cols) * (ch_h + gap)
            cell = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, cx, cy, cw, ch_h)
            cell.fill.background(); cell.line.color.rgb = rgb("#E1E7EF"); cell.line.width = Pt(0.5)
            no_shadow(cell)
            tf = slide.shapes.add_textbox(cx, cy, cw, head).text_frame
            tf.word_wrap = False
            tf.margin_left = tf.margin_right = Inches(0.05)
            tf.margin_top = tf.margin_bottom = Emu(0)
            p = tf.paragraphs[0]
            val = _compact_num(_last(s.get("data")), _dec(L))
            room = int((cw / 914400 - 0.1) / (0.0058 * _fs(8))) - len(val) - 2
            rn = p.add_run(); rn.text = names[i]
            rn.font.size = Pt(_fs(8)); rn.font.bold = True; rn.font.color.rgb = rgb("#141B47")
            rv = p.add_run(); rv.text = "  " + val
            rv.font.size = Pt(_fs(9)); rv.font.bold = True; rv.font.color.rgb = rgb(s.get("color") or NAVY)
            cd = CategoryChartData()
            cd.categories = labels or [str(k + 1) for k in range(len(s["data"]))]
            cd.add_series(str(s.get("name") or ""), [None if v is None else float(v) for v in s["data"]])
            gf = slide.shapes.add_chart(XL_CHART_TYPE.LINE, cx, cy + head, cw, ch_h - head, cd)
            c = gf.chart
            c.has_title = False; c.has_legend = False
            c.value_axis.visible = False; c.category_axis.visible = False
            c.value_axis.has_major_gridlines = False
            # Each small chart on its own scale, fitted to its values: from zero,
            # a KPI moving from 1200 to 1400 drew a flat line.
            vals = [float(v) for v in s["data"] if v is not None]
            lo, hi = min(vals), max(vals)
            pad = (hi - lo) * 0.15 or max(abs(hi) * 0.1, 1)
            c.value_axis.minimum_scale = lo - pad
            c.value_axis.maximum_scale = hi + pad
            ps = c.series[0]
            ps.format.line.color.rgb = rgb(s.get("color") or NAVY)
            ps.format.line.width = Pt(1.75)
            ps.smooth = False
            mark_last(ps, s)
        if note:
            i = n - 1
            add_text(slide, x + (i % cols) * (cw + gap), y + (i // cols) * (ch_h + gap) + Inches(0.04),
                     cw, ch_h, note, size=8, color="#6B7C90")

    def kpi_table(slide, x, y, w, h, chart, series):
        """The KPIs month by month, native tables: one row per KPI, as many tables
        side by side as the rows need, each with the most recent months that fit
        (_table_plan, shared with the HTML preview)."""
        labels = chart.get("labels") or []
        cols = [i for i in range(len(labels)) if any(i < len(s["data"]) and s["data"][i] is not None for s in series)]
        plan = _table_plan([s.get("name") for s in series], cols, w / 914400, h / 914400)
        per, tw, gap = plan["per"], Inches(plan["tw"]), Inches(plan["gap"])
        for t in range(plan["ntab"]):
            part = series[t * per:(t + 1) * per]
            if part:
                one_table(slide, x + t * (tw + gap), y, tw, h, part, plan["months"], labels,
                          plan["size"], Inches(plan["name_w"]))

    def one_table(slide, x, y, w, h, series, cols, labels, size, first_w):
        nrows, ncols = len(series) + 1, len(cols) + 1
        row_h = min(Inches(0.3), h // nrows)
        shape = slide.shapes.add_table(nrows, ncols, x, y, w, row_h * nrows)
        tbl = shape.table
        tbl.columns[0].width = first_w
        for j in range(1, ncols):
            tbl.columns[j].width = (w - first_w) // max(1, ncols - 1)
        for r in range(nrows):
            tbl.rows[r].height = row_h
        dec = _dec(L)
        tbl.cell(0, 0).text = ""
        set_cell(tbl.cell(0, 0), NAVY, "#FFFFFF", size=size, bold=True)
        for j, i in enumerate(cols):
            tbl.cell(0, j + 1).text = str(labels[i])
            set_cell(tbl.cell(0, j + 1), NAVY, "#FFFFFF", size=size, bold=True)
        for r, s in enumerate(series):
            # The name is cut to its column: a wrapped name doubled its row.
            room = max(4, int((first_w / 914400 - 0.08) / (BOLD_CHAR_IN * _fs(size))))
            tbl.cell(r + 1, 0).text = _cut(str(s.get("name") or ""), room)
            set_cell(tbl.cell(r + 1, 0), "#EEF4F8", NAVY, size=size, bold=True)
            tbl.cell(r + 1, 0).text_frame.paragraphs[0].alignment = PP_ALIGN.LEFT
            for j, i in enumerate(cols):
                tbl.cell(r + 1, j + 1).text = _compact_num(s["data"][i] if i < len(s["data"]) else None, dec)
                set_cell(tbl.cell(r + 1, j + 1), "#FFFFFF", "#3C4560", size=size)
        # One line per cell: with the default margins, "01/26" broke in two in a
        # narrow column, the header grew and pushed the last rows off the panel.
        for r in range(nrows):
            for j in range(ncols):
                c = tbl.cell(r, j)
                c.margin_left = c.margin_right = Inches(0.03)
                c.margin_top = c.margin_bottom = Emu(0)
                c.text_frame.word_wrap = False
                # An empty cell keeps PowerPoint's 18 pt otherwise, and its row with it.
                c.text_frame.paragraphs[0].font.size = Pt(_fs(size))

    def kpi_list(slide, x, y, w, h, kpis):
        """Many KPIs: name, value and change, one line each, in 2 or 3 columns of
        native tables. Every KPI is on the slide, none is cut by a card edge. In
        three columns there is no room for the change: a coloured arrow before the
        value says which way it went, and numbers are written compact."""
        cols = _list_cols(len(kpis))
        # Below 0.2 inch a line no longer reads: what the panel cannot hold at
        # that height goes to the detail slide, and the last line says so.
        cap = cols * max(1, int(h / Inches(0.2)))
        all_kpis = kpis
        if len(kpis) > cap and over.get("on"):
            over["kpis"] = all_kpis
            kpis = kpis[:cap - 1] + [{"label": _more_next(len(all_kpis) - cap + 1), "_note": True}]
        per = -(-len(kpis) // cols)
        narrow = cols > 2
        dec = _dec(L)
        gap = Inches(0.15)
        tw = (w - gap * (cols - 1)) // cols
        row_h = min(Inches(0.26), h // per)
        size = 8 if per <= 12 else 7
        for c in range(cols):
            part = kpis[c * per:(c + 1) * per]
            if not part:
                continue
            ncol = 2 if narrow else 3
            tbl = slide.shapes.add_table(len(part), ncol, x + c * (tw + gap), y, tw, row_h * len(part)).table
            widths = [0.36] if narrow else [0.28, 0.22]
            val_ws = [int(tw * f) for f in widths]
            tbl.columns[0].width = tw - sum(val_ws)
            for j, vw in enumerate(val_ws):
                tbl.columns[j + 1].width = vw
            room = max(4, int(((tw - sum(val_ws)) / 914400 - 0.08) / (BOLD_CHAR_IN * _fs(size))))
            names = dict(zip(map(id, kpis), _cut_labels([str(k.get("label") or "-") for k in kpis], room)))
            for r, k in enumerate(part):
                tbl.rows[r].height = row_h
                trend = k.get("trend") if k.get("trend") in ("up", "down", "flat") else "flat"
                tcolor = {"up": "#2E9E5B", "down": "#D24545", "flat": "#6B7C90"}[trend]
                fill = "#FFFFFF" if r % 2 else "#F4F7FB"
                cells = [(names.get(id(k), str(k.get("label") or "-")), NAVY, PP_ALIGN.LEFT)]
                if k.get("_note"):
                    cells = [(str(k["label"]), "#6B7C90", PP_ALIGN.LEFT)] + [("", NAVY, PP_ALIGN.RIGHT)] * (1 if narrow else 2)
                elif narrow:
                    cells.append((_compact_text(k.get("value") or "-", dec), NAVY, PP_ALIGN.RIGHT))
                else:
                    cells.append((str(k.get("value") or "-"), NAVY, PP_ALIGN.RIGHT))
                    cells.append((f"{TREND_ARROW.get(trend, '')} {k.get('delta')}".strip() if k.get("delta") else "",
                                  tcolor, PP_ALIGN.RIGHT))
                if k.get("_note"):
                    tbl.cell(r, 0).merge(tbl.cell(r, ncol - 1))
                for j, (txt, color, align) in enumerate(cells):
                    if k.get("_note") and j:
                        continue
                    cell = tbl.cell(r, j)
                    cell.text = txt
                    set_cell(cell, fill, color, size=size, bold=True)
                    para = cell.text_frame.paragraphs[0]
                    para.alignment = align
                    if narrow and j == 1 and k.get("delta"):
                        # The arrow, in the colour of the change, before the value.
                        ra = para.runs[0]._r
                        arrow = para.add_run()
                        arrow.text = TREND_ARROW.get(trend, "") + " "
                        arrow.font.size = Pt(_fs(size - 1)); arrow.font.bold = True
                        arrow.font.color.rgb = rgb(tcolor)
                        ra.addprevious(arrow._r)
                    cell.margin_left = cell.margin_right = Inches(0.04)
                    cell.margin_top = cell.margin_bottom = Emu(0)
                    cell.text_frame.word_wrap = False
                    para.font.size = Pt(_fs(size))

    def events(slide, x, y, w, h, evs, key=None):
        """One event per line, as many as the panel holds, the rest counted.

        Written in one text box without a limit, the list ran out of its card
        and off the slide: two events of four were visible, cut by the edge."""
        tf = slide.shapes.add_textbox(x, y, w, h).text_frame
        tf.word_wrap = False
        tf.margin_top = Emu(0)
        size = 11
        line_h = _fs(size) * 1.2 / 72 + 2 / 72          # the line and its space_after
        room = max(1, int((h / 914400 + 0.06) / line_h))
        cpl = int((w / 914400 - 0.2) / (0.0060 * _fs(size)))
        if not evs:
            re = tf.paragraphs[0].add_run(); re.text = L["no_event"]
            re.font.size = Pt(_fs(size)); re.font.italic = True; re.font.color.rgb = rgb("#6B7C90")
            return
        shown = evs if len(evs) <= room else evs[:room - 1]
        for i, raw in enumerate(shown):
            e = _as_event(raw)
            pe = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            pe.space_after = Pt(2)
            date = str(e.get("date") or "")
            tag = str(e.get("tag") or "")
            rd = pe.add_run(); rd.text = f"{date}   " if date else ""
            rd.font.size = Pt(_fs(size)); rd.font.bold = True; rd.font.color.rgb = rgb("#6B7C90")
            if tag:
                # Type coloured by the event's severity, like the HTML chip.
                rtp = pe.add_run(); rtp.text = f"{tag}   "
                rtp.font.size = Pt(_fs(size)); rtp.font.bold = True
                rtp.font.color.rgb = rgb(SEV_FG.get(e.get("sev"), "#13315C"))
            left = max(10, cpl - len(date) - len(tag) - 6)
            rt = pe.add_run(); rt.text = _cut(str(e.get("text", "")), left)
            rt.font.size = Pt(_fs(size)); rt.font.color.rgb = rgb("#1B2A3D")
        if len(shown) < len(evs):
            extra = len(evs) - len(shown)
            pm = tf.add_paragraph()
            rm = pm.add_run()
            if key and over.get("on"):
                # Every event, in full, on the platform's detail slide.
                over[key] = evs
                rm.text = _more_next(extra)
            else:
                rm.text = L["more_events_one"] if extra == 1 else L["more_events"].format(n=extra)
            rm.font.size = Pt(_fs(size)); rm.font.color.rgb = rgb("#6B7C90")

    def not_filled(slide, x, y, w, d):
        """An empty month says so, and who still owes their part."""
        tf = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(0.8)).text_frame
        tf.word_wrap = True
        r = tf.paragraphs[0].add_run()
        r.text = L["not_filled"].format(month=_period_long(period, L))
        r.font.size = Pt(_fs(11)); r.font.italic = True; r.font.color.rgb = rgb("#6B7C90")
        if d.get("missing"):
            p2 = tf.add_paragraph(); r2 = p2.add_run()
            r2.text = L["expected_from"].format(names=", ".join(d["missing"]))
            r2.font.size = Pt(_fs(11)); r2.font.bold = True; r2.font.color.rgb = rgb("#9C7212")

    # What a platform slide cannot show (KPIs past the list, SLA services past
    # the list, events past their panel) goes to a detail slide right after it,
    # in full, instead of a bare « +N ». ``on`` is set while a platform slide is
    # drawn: a panel placed alone in a free layout keeps its count.
    over: dict = {}

    def _more_next(n):
        return L["more_next_one"] if n == 1 else L["more_next"].format(n=n)

    def platform_detail(s, d):
        LINE = _fs(10) * 0.0170
        CW = 0.0071 * _fs(10)
        W = 13.333 - 2 * LM
        top, bottom = 1.1, 7.5 - (foot or 0) - 0.25

        def lines(text, width):
            return wrap_lines(text or " ", max(6, int((width - 0.12) / CW)))

        sections = []   # (title, headers, widths, rows of [(text, color, bold, fill)])
        if over.get("kpis"):
            rows = []
            for k in over["kpis"]:
                trend = k.get("trend") if k.get("trend") in ("up", "down", "flat") else "flat"
                tc = {"up": "#2E9E5B", "down": "#D24545", "flat": "#6B7C90"}[trend]
                unit = str(k.get("unit") or "")
                rows.append([(str(k.get("label") or "-"), NAVY, True, None),
                             (f"{k.get('value') or '-'}{unit}", NAVY, True, None),
                             (f"{TREND_ARROW.get(trend, '')} {k.get('delta')}".strip() if k.get("delta") else "",
                              tc, True, None)])
            sections.append((L["key_figures"], [L["h_name"], L["h_value"], L["h_change"]], [0.6, 0.2, 0.2], rows))
        if over.get("kpi_trend"):
            labels, series = over["kpi_trend"]
            rows = [[(str(s.get("name") or "-"), NAVY, True, None)]
                    + [(_compact_num(v, _dec(L)) if v is not None else "-", s.get("color") or NAVY, False, None)
                       for v in (s.get("data") or [])]
                    for s in series]
            n = len(labels)
            sections.append((L["kpi_chart"], [L["h_name"]] + list(labels),
                             [0.28] + [0.72 / max(1, n)] * n, rows))
        if over.get("sla"):
            sla = over["sla"]
            srows = sla.get("rows") or []
            fills = {"ok": "#E4F3EA", "warn": "#FBF0D9", "ko": "#F7E0E0"}
            texts = {"ok": "#2E9E5B", "warn": "#9C7212", "ko": "#D24545"}
            rows = []
            for si, name in enumerate(sla.get("services") or []):
                line = [(str(name), NAVY, True, None)]
                for r in srows:
                    cells = r.get("cells") or []
                    cv = cells[si] if si < len(cells) else {}
                    v = str((cv or {}).get("v", "-"))
                    if L is I18N["en"]:
                        v = v.replace(",", ".")
                    st = (cv or {}).get("s")
                    line.append((v, texts.get(st, "#6B7C90"), True, fills.get(st)))
                rows.append(line)
            n = len(srows)
            sections.append((L["sla"], [L["h_service"]] + [_row_label(str(r.get("period", "-")), L) for r in srows],
                             [0.6] + [0.4 / max(1, n)] * n, rows))
        for key in ("last_events", "next_events"):
            if over.get(key):
                rows = []
                for raw in over[key]:
                    e = _as_event(raw)
                    rows.append([(str(e.get("date") or ""), "#6B7C90", True, None),
                                 (str(e.get("tag") or ""), SEV_FG.get(e.get("sev"), "#13315C"), True, None),
                                 (str(e.get("text") or ""), "#1B2A3D", False, None)])
                sections.append((L[key], [L["h_date"], L["h_type"], L["h_event"]], [0.1, 0.18, 0.72], rows))

        # Pages: a section never starts at the foot of a slide, and a page that
        # continues one repeats its title and its column headers.
        pages, cur, used = [], [], 0.0
        head_h = LINE + 0.1
        title_h = LINE + 0.16
        for title, headers, widths, rows in sections:
            chunk, cont = [], False
            for row in rows:
                rh = max(lines(t, W * f) for (t, *_), f in zip(row, widths)) * LINE + 0.1
                start = title_h + head_h if not chunk else 0
                if used + start + rh > bottom - top and (cur or chunk):
                    if chunk:
                        cur.append((title, headers, widths, chunk, cont))
                    pages.append(cur)
                    cur, chunk, used, cont = [], [], 0.0, bool(chunk) or cont
                    start = title_h + head_h
                chunk.append((row, rh))
                used += start + rh
            if chunk:
                cur.append((title, headers, widths, chunk, cont))
                used += 0.18
        if cur:
            pages.append(cur)

        for k, page in enumerate(pages):
            slide = pptxtpl.add_slide(prs)
            band = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, prs.slide_width, Inches(0.86))
            band.fill.solid(); band.fill.fore_color.rgb = rgb(NAVY); band.line.fill.background(); no_shadow(band)
            tf = band.text_frame; tf.margin_left = Inches(LM); tf.vertical_anchor = MSO_ANCHOR.MIDDLE
            title = L["detail_title"].format(name=s["squad_name"] or "")
            if k:
                title += f' ({L["continued"]})'
            tf.paragraphs[0].alignment = PP_ALIGN.LEFT
            r = tf.paragraphs[0].add_run(); r.text = title
            r.font.size = Pt(_fs(20)); r.font.bold = True; r.font.color.rgb = rgb("#FFFFFF")
            rp = tf.paragraphs[0].add_run(); rp.text = "   " + _period_long(period, L)
            rp.font.size = Pt(_fs(12)); rp.font.color.rgb = rgb("#C7D2FE")
            y = top
            for title, headers, widths, chunk, cont in page:
                t = title.upper() + (f' ({L["continued"]})' if cont else "")
                add_text(slide, Inches(LM), Inches(y), Inches(W), Inches(title_h), t, size=12, bold=True, color=NAVY)
                y += title_h
                n = len(chunk) + 1
                tbl = slide.shapes.add_table(n, len(headers), Inches(LM), Inches(y), Inches(W),
                                             Inches(head_h + sum(rh for _, rh in chunk))).table
                for j, f in enumerate(widths):
                    tbl.columns[j].width = Inches(W * f)
                tbl.rows[0].height = Inches(head_h)
                for j, txt in enumerate(headers):
                    tbl.cell(0, j).text = txt
                    set_cell(tbl.cell(0, j), "#EDF2F8", NAVY, bold=True)
                    if j == 0 or widths[-1] > 0.5:
                        tbl.cell(0, j).text_frame.paragraphs[0].alignment = PP_ALIGN.LEFT
                for i, (row, rh) in enumerate(chunk, start=1):
                    tbl.rows[i].height = Inches(rh)
                    zebra = "#F8FAFC" if i % 2 == 0 else "#FFFFFF"
                    for j, (txt, color, bold, fill) in enumerate(row):
                        cell = tbl.cell(i, j)
                        cell.text = txt or " "
                        set_cell(cell, fill or zebra, color, bold=bold)
                        cell.text_frame.word_wrap = True
                        # Text reads from the left; figures stay centred.
                        if j == 0 or widths[-1] > 0.5:
                            cell.text_frame.paragraphs[0].alignment = PP_ALIGN.LEFT
                for i in range(n):
                    for j in range(len(headers)):
                        cl = tbl.cell(i, j)
                        cl.margin_left = Inches(0.08); cl.margin_right = Inches(0.06)
                y += head_h + sum(rh for _, rh in chunk) + 0.18

    # Leave the uploaded template's footer band (logo, page number) uncovered so it
    # actually shows through the one-pager. 0 for the plain default deck (full slide).
    foot = _footer_reserve(prs)

    # Symmetric grid geometry (inches): equal columns, equal gutters, aligned rows.
    LM = 0.45
    GUT = 0.22
    COLW = (13.333 - 2 * LM - GUT) / 2          # left/right column width
    LX, RX = LM, LM + COLW + GUT
    year = period.split("-")[0]
    kpi_sub = L["kpi_chart_sub"].format(year=year)
    inc_sub = L["inc_chart_sub"].format(year=year)

    # ----- the panels, each in a frame (inches) ------------------------------------
    def panel_kpis(slide, d, x, y, w, h):
        """Row 1 left: KPI panel. Users (hero) centred on top, the rest in a row below."""
        bx, by, bw, bh = titled_panel(slide, x, y, w, h, L["key_figures"])
        kpis = d.get("kpis") or []
        if not kpis:
            not_filled(slide, bx, by, bw, d)
        if len(kpis) > CARDS_GRID_MAX:
            kpi_list(slide, Inches(bx), Inches(by), Inches(bw), Inches(bh), kpis)
        elif len(kpis) > CARDS_HERO_MAX:
            # Many KPIs: an equal grid, every one of them, no sub-metrics.
            cg = 0.08
            cols = _card_cols(len(kpis))
            nrows = -(-len(kpis) // cols)
            cw = (bw - cg * (cols - 1)) / cols
            rh = (bh - cg * (nrows - 1)) / nrows
            # Cut together, so that labels sharing a long start stay apart.
            names = _cut_labels([str(k.get("label") or "-") for k in kpis],
                                max(4, int((cw - 0.18) / (0.0064 * _fs(8)))))
            for i, k in enumerate(kpis):
                kpi_card(slide, Inches(bx + (i % cols) * (cw + cg)), Inches(by + (i // cols) * (rh + cg)),
                         Inches(cw), Inches(rh), {**k, "label": names[i], "sub": []}, compact=True)
        elif kpis:
            cg = 0.1
            hero_h = min(0.92, bh * 0.48)
            hero_w = bw * 0.46
            kpi_card(slide, Inches(bx + (bw - hero_w) / 2), Inches(by), Inches(hero_w), Inches(hero_h), kpis[0], hero=True)
            rest = kpis[1:5]
            if rest:
                ry = by + hero_h + cg
                rh = bh - hero_h - cg
                cw = (bw - cg * (len(rest) - 1)) / len(rest)
                for i, k in enumerate(rest):
                    kpi_card(slide, Inches(bx + i * (cw + cg)), Inches(ry), Inches(cw), Inches(rh), k)

    def panel_kpi_chart(slide, d, x, y, w, h):
        """Row 1 right: KPI chart."""
        bx, by, bw, bh = titled_panel(slide, x, y, w, h, L["kpi_chart"], kpi_sub)
        kpi_chart(slide, Inches(bx), Inches(by), Inches(bw), Inches(bh), d.get("kpi_chart") or {})

    def panel_sla(slide, d, x, y, w, h):
        """Row 2 left: SLA table."""
        bx, by, bw, bh = titled_panel(slide, x, y, w, h, L["sla"])
        if (d.get("sla") or {}).get("services"):
            sla = d.get("sla") or {}
            if sla_fits(sla, bw):
                sla_table(slide, Inches(bx), Inches(by), Inches(bw), bh, sla)
            else:
                sla_list(slide, bx, by, bw, bh, sla)
        else:
            add_text(slide, Inches(bx), Inches(by), Inches(bw), Inches(0.3), L["no_sla"], size=11,
                     color="#6B7C90")

    def panel_incidents(slide, d, x, y, w, h):
        """Row 2 right: incidents chart."""
        bx, by, bw, bh = titled_panel(slide, x, y, w, h, L["inc_chart"], inc_sub)
        line_chart(slide, Inches(bx), Inches(by), Inches(bw), Inches(bh), d.get("incidents_chart") or {})

    def panel_last_events(slide, d, x, y, w, h):
        bx, by, bw, bh = titled_panel(slide, x, y, w, h, L["last_events"])
        events(slide, Inches(bx), Inches(by), Inches(bw), Inches(bh), d.get("last_events") or [], "last_events")

    def panel_next_events(slide, d, x, y, w, h):
        bx, by, bw, bh = titled_panel(slide, x, y, w, h, L["next_events"])
        events(slide, Inches(bx), Inches(by), Inches(bw), Inches(bh), d.get("next_events") or [], "next_events")

    PANELS = {"kpis": panel_kpis, "kpi_chart": panel_kpi_chart, "sla": panel_sla,
              "incidents": panel_incidents, "last_events": panel_last_events,
              "next_events": panel_next_events}

    def platform_header(slide, s):
        # Compact, discreet header: navy name (left) + muted period (right).
        # Le corps descend d'un cran pour un nom long avant de le couper: la
        # place existe, le nom etait coupe vers 50 caracteres.
        pname = s["squad_name"] or ""
        for t_fs in (19, 17, 15):
            t_cpl = int(8.8 / (0.0068 * _fs(t_fs)))
            if len(pname) <= t_cpl:
                break
        add_text(slide, Inches(LM), Inches(0.26), Inches(8.8), Inches(0.4),
                 _cut(pname, t_cpl), size=t_fs, bold=True, color=NAVY)
        pmeta = slide.shapes.add_textbox(Inches(13.333 - LM - 4), Inches(0.32), Inches(4), Inches(0.3)).text_frame
        pp = pmeta.paragraphs[0]; pp.alignment = PP_ALIGN.RIGHT
        rp = pp.add_run(); rp.text = _period_long(period, L); rp.font.size = Pt(_fs(12)); rp.font.bold = True; rp.font.color.rgb = rgb("#6B7C90")
        if (s.get("data") or {}).get("revised"):
            rv = pp.add_run(); rv.text = "  (" + L["revised"].format(date=s["data"]["revised"]) + ")"
            rv.font.size = Pt(_fs(10)); rv.font.italic = True; rv.font.color.rgb = rgb("#6B7C90")

    def platform_slide(s, sec=None):
        over.clear()
        over["on"] = True
        try:
            platform_page(s, sec)
        finally:
            over["on"] = False
        if any(over.get(k) for k in ("kpis", "kpi_trend", "sla", "last_events", "next_events")):
            platform_detail(s, s["data"] or {})

    def platform_page(s, sec=None):
        slide = pptxtpl.add_slide(prs)
        d = s["data"] or {}
        head_on = block_on(sec, "header")
        if head_on:
            platform_header(slide, s)
        # 2x2 grid: row 1 = KPIs | KPI chart, row 2 = SLA | incidents chart. When a
        # template reserves a footer, compress the grid + events to sit above it.
        gy, vg = 0.92, 0.18
        if foot:
            eh = 1.15
            ey = 7.5 - foot - 0.08 - eh
            gb = ey - 0.16
        else:
            gb, ey, eh = 5.9, 6.06, 1.28
        swap = sparam(sec, "swap_columns", False)
        rows = [[b for b in pair if block_on(sec, b)]
                for pair in (("kpis", "kpi_chart"), ("sla", "incidents"))]
        ev = [b for b in ("last_events", "next_events") if block_on(sec, b)]
        if not head_on:
            gy = 0.30
        if not ev:
            gb = ey + eh
        rows = [r for r in rows if r]
        full_w = 13.333 - 2 * LM

        def lay(row, y, h):
            order = list(reversed(row)) if swap else row
            if len(order) == 1:
                PANELS[order[0]](slide, d, LX, y, full_w, h)
                return
            PANELS[order[0]](slide, d, LX, y, COLW, h)
            PANELS[order[1]](slide, d, RX, y, COLW, h)

        if rows:
            row_h = (gb - gy - vg * (len(rows) - 1)) / len(rows)
            y = gy
            for row in rows:
                lay(row, y, row_h)
                y = y + row_h + vg
        # Bottom: events row, same two columns (ey/eh set above with the footer reserve).
        if ev:
            if not rows:
                ey, eh = gy, ey + eh - gy
            lay(ev, ey, eh)

    def platform_section(sec, variant=None):
        for s in squads:
            platform_slide(s, (variant(s) if variant else None) or sec)
        if not squads:
            slide = pptxtpl.add_slide(prs)
            add_text(slide, Inches(0.5), Inches(0.5), Inches(9), Inches(0.6), f"Steerco {_period_long(period, L)}",
                     size=24, bold=True, color=NAVY)
            add_text(slide, Inches(0.5), Inches(1.3), Inches(9), Inches(0.5), L["no_squads"], size=12, color="#6B7C90")

    return {"platform": platform_section,
            "parts": {f"platform_{k}": (lambda f: (lambda slide, s, X, Y, W, H: f(slide, s["data"] or {}, X, Y, W, H)))(f)
                      for k, f in PANELS.items()}}


# --------------------------------------------------------------------------
# Document endpoints
# --------------------------------------------------------------------------

def _enabled_platforms(db: Session, user: User, tribe_id: int | None = None) -> list[Platform]:
    """The platforms of the pack: in the reader's scope, switched on, and of one
    tribe when ``tribe_id`` is given."""
    return [p for p in _readable_platforms(db, user)
            if p.steerco_enabled and (tribe_id is None or p.tribe_id == tribe_id)]


def _display_override(chart: str | None, chart_kpis: list[str] | None) -> dict | None:
    """A rendering tried in the preview (``chart`` and repeated ``chart_kpis``), or
    None to use the one saved on the platform."""
    if chart is None and not chart_kpis:
        return None
    return {"kpi_chart": chart or "auto", "chart_kpis": [k for k in (chart_kpis or []) if k]}


@router.get("/onepager.html", response_class=HTMLResponse)
def onepager_html(platform_id: int = Query(...), period: str = PERIOD,
                  lang: str | None = Query(None), chart: str | None = Query(None),
                  chart_kpis: list[str] | None = Query(None), db: Session = Depends(get_db),
                  user: User = Depends(READER)):
    """One platform's KPI one-pager (auto-built from the year's monthly snapshots).
    ``chart`` / ``chart_kpis`` preview a rendering not saved yet."""
    p = _readable_platform(db, user, platform_id)
    L = I18N[_lang(lang)]
    body = _onepager(p.name, period, _aggregate(db, platform_id, period,
                                                display=_display_override(chart, chart_kpis)), L)
    return HTMLResponse(_document(f"Steerco {p.name} {period}", body, _lang(lang)))


@router.post("/platform/{platform_id}/preview.html", response_class=HTMLResponse)
def preview_html(platform_id: int, period: str = PERIOD, data: dict = Body(...),
                 lang: str | None = Query(None), db: Session = Depends(get_db),
                 user: User = Depends(EDITOR)):
    """Live preview of the one-pager for the wizard, using the still-unsaved snapshot
    (``data``) as the current month. Nothing is persisted. Steerco leaders and the
    platform's contributors."""
    p = _edit_platform(db, user, platform_id)
    L = I18N[_lang(lang)]
    body = _onepager(p.name, period, _aggregate(db, platform_id, period, override=data), L)
    return HTMLResponse(_document(f"Steerco {p.name} {period}", body, _lang(lang)))


@router.get("/document.html", response_class=HTMLResponse)
def document_html(period: str = PERIOD, lang: str | None = Query(None),
                  tribe_id: int | None = Query(None), db: Session = Depends(get_db),
                  user: User = Depends(READER)):
    """Consolidated steerco (all enabled platforms, of one tribe with ``tribe_id``)
    as HTML one-pagers."""
    L = I18N[_lang(lang)]
    pages = "".join(_onepager(p.name, period, _aggregate(db, p.id, period), L)
                    for p in _enabled_platforms(db, user, tribe_id))
    if not pages:
        pages = f"<div class='page'><p class='empty'>{escape(L['no_squads'])}</p></div>"
    return HTMLResponse(_document(f"Steerco {period}", pages, _lang(lang)))


def _fname(name: str) -> str:
    """A file-name-safe platform name."""
    import re as _re
    import unicodedata as _ud
    flat = _ud.normalize("NFKD", name or "").encode("ascii", "ignore").decode()
    return _re.sub(r"[^A-Za-z0-9]+", "_", flat).strip("_") or "plateforme"


def render_pack_pptx(db: Session, user: User, period: str, lang: str | None,
                     platform_id: int | None = None, tribe_id: int | None = None,
                     display: dict | None = None, template_id: int | None = None) -> tuple[bytes, str]:
    """The pack as PPTX, one slide per platform (or only ``platform_id``).
    Raises ModuleNotFoundError without python-pptx, LookupError on an unknown model."""
    from .. import exportstore
    L = I18N[_lang(lang)]
    squads = [{"squad_name": p.name, "platform_id": p.id,
               "data": _aggregate(db, p.id, period, display=display)}
              for p in _enabled_platforms(db, user, tribe_id)
              if platform_id is None or p.id == platform_id]
    legacy = "steerco_{}{}.pptx".format(
        period, f"_{_fname(squads[0]['squad_name'])}" if platform_id is not None and squads else "")
    payload, filename, _m = exportstore.render(
        db, user, "steerco", {"steerco": lambda: (squads, period, L)},
        chain=exportstore.chain_for(db, platform_id=platform_id,
                                    tribe_id=tribe_id if tribe_id is not None else user.tribe_id),
        lang=_lang(lang), scope_name=squads[0]["squad_name"] if platform_id is not None and squads else "Steerco",
        year=int(period[:4]), period=period, template_id=template_id, legacy_name=legacy)
    return payload, filename


@router.get("/document.pptx")
def document_pptx(period: str = PERIOD, lang: str | None = Query(None),
                  platform_id: int | None = Query(None), chart: str | None = Query(None),
                  chart_kpis: list[str] | None = Query(None),
                  template_id: int | None = Query(None), tribe_id: int | None = Query(None),
                  db: Session = Depends(get_db), user: User = Depends(READER)):
    """Consolidated steerco as PPTX, one slide per platform (or only the chosen
    one, as the HTML one-pager). With ``platform_id``, ``chart`` / ``chart_kpis``
    export the rendering being previewed. 501 without python-pptx."""
    if platform_id is not None:
        _readable_platform(db, user, platform_id)
    tried = _display_override(chart, chart_kpis) if platform_id is not None else None
    try:
        payload, filename = render_pack_pptx(db, user, period, lang, platform_id, tribe_id,
                                             tried, template_id)
    except ModuleNotFoundError:
        raise HTTPException(status_code=501, detail="Generation PPTX indisponible (python-pptx non installe)")
    except LookupError:
        raise HTTPException(status_code=404, detail="Modèle introuvable")
    db.commit()
    return Response(
        content=payload,
        media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# --------------------------------------------------------------------------
# Mails: the monthly reminder's settings, and sending the pack to the committee
# --------------------------------------------------------------------------

def _mail_tribe(db: Session, user: User, tribe_id: int | None) -> int:
    tid = _leaders_tribe(db, user, tribe_id)
    acc.ensure_runs(db, user, tid)
    return tid


@router.get("/mail")
def read_mail_settings(tribe_id: int | None = Query(None), db: Session = Depends(get_db),
                       user: User = Depends(RUNNER)):
    """The tribe's Steerco mail settings: the monthly reminder (on, day) and the
    pack's recipients."""
    from .. import steercomail
    tid = _mail_tribe(db, user, tribe_id)
    return {"tribe_id": tid, **steercomail.get_config(db, tid)}


@router.put("/mail")
def update_mail_settings(payload: dict = Body(...), tribe_id: int | None = Query(None),
                         db: Session = Depends(get_db), user: User = Depends(RUNNER)):
    """Set the reminder (``reminder_enabled``, ``reminder_day`` 1 to 28) and the
    pack's ``recipients``. Audited."""
    from .. import steercomail
    tid = _mail_tribe(db, user, tribe_id)
    try:
        cfg = steercomail.set_config(db, tid, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    record_audit(db, user.id, "steerco.mail", entity="tribe", entity_id=tid,
                 detail={k: cfg[k] for k in ("reminder_enabled", "reminder_day")}
                 | {"recipients": len(cfg["recipients"])})
    db.commit()
    return {"tribe_id": tid, **cfg}


@router.post("/send")
def send_pack(period: str = PERIOD, tribe_id: int | None = Query(None),
              lang: str | None = Query(None), db: Session = Depends(get_db),
              user: User = Depends(RUNNER)):
    """Send the month's pack (summary + PPTX) to the tribe's recipients. Refused
    (409) while a platform of the pack is not validated: what leaves for the
    committee is what was validated. Audited."""
    from .. import steercomail
    from ..mail import last_error, send_email
    from ..smtpconfig import get_smtp
    tid = _mail_tribe(db, user, tribe_id)
    cfg = steercomail.get_config(db, tid)
    if not cfg["recipients"]:
        raise HTTPException(status_code=400, detail="Aucun destinataire : ajoutez-en dans les réglages d'envoi")
    if not steercomail.pack_platforms(db, tid):
        raise HTTPException(status_code=400, detail="Aucune plateforme dans la présentation")
    waiting = steercomail.pending(db, tid, period)
    if waiting:
        raise HTTPException(status_code=409, detail="Plateformes non validées : "
                            + ", ".join(w["name"] for w in waiting))
    tribe = db.get(Tribe, tid)
    lg = _lang(lang)
    try:
        pptx, filename = render_pack_pptx(db, user, period, lg, tribe_id=tid)
    except ModuleNotFoundError:
        raise HTTPException(status_code=501, detail="Generation PPTX indisponible (python-pptx non installe)")
    subject, html = steercomail.pack_mail(db, tribe, period, lg, user.display_name or user.email)
    attachment = (filename, pptx, "application",
                  "vnd.openxmlformats-officedocument.presentationml.presentation")
    smtp = get_smtp(db)
    sent, failed = [], []
    for to in cfg["recipients"]:
        (sent if send_email(smtp, to, subject, html, attachment=attachment, html=True, lang=lg)
         else failed).append(to)
    record_audit(db, user.id, "steerco.send", entity="tribe", entity_id=tid,
                 detail={"period": period, "sent": len(sent), "failed": len(failed)})
    db.commit()
    if not sent:
        raise HTTPException(status_code=502, detail=f"Envoi impossible : {last_error() or 'SMTP'}")
    return {"period": period, "sent": sent, "failed": failed}
