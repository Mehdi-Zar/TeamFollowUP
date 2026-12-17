"""Weekly report: combined dashboard + progress-review, rendered to HTML and PPTX.

Used both for on-demand downloads/emails (routers/reports.py) and for the
automatic weekly send driven by the in-process scheduler (send_due_weekly_reports).
"""
from __future__ import annotations

import html
import os
from datetime import datetime, timedelta, timezone

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from . import pptxtpl
from . import status as st
from .generalconfig import get_general, reference_year
from .models import ReportSnapshot, Squad, Tribe, current_key_messages, stage_tag, utcnow
from .serializers import annual_progress, budget_out, dependency_entries, dependency_label

# Shared with the PPTX renderers; see reportcommon.
from .reportcommon import (_people_line, _sep, fmt_date, fmt_datetime, fmt_money, MOOD_EMOJI, STAGE_COLOR, _DEP_T, _INIT_T, _MONTHS, _lang,  # noqa: F401
                           _status_label, _status_rag, group_by_initiative, mood_cloud_svg,
                           mood_label, rt, timeline_groups,
                           version_suffix, nature_label, natures_text, quarter_short)
# Re-exported so `from .report import render_pptx` keeps working; the decks
# themselves live in reportpptx.
from .reportpptx import (_pptx_toolkit, render_dependencies_pptx,  # noqa: F401
                         render_initiatives_pptx, render_pptx, render_roadmap_pptx)


def _budget_for_report(squad, year: int, viewer) -> dict | None:
    """Budget figures for a report, only when the viewer may see this squad's
    budget (admin / its tribe leader / its own squad leader) and it is enabled."""
    if viewer is None or not squad.budget_enabled:
        return None
    from .deps import is_squad_privileged
    if not is_squad_privileged(viewer, squad):
        return None
    b = budget_out(squad, year)
    return {
        "total": b.total, "spent": b.spent, "forecast": b.forecast,
        "status": b.status, "spent_pct": b.spent_pct, "forecast_pct": b.forecast_pct,
        "overrun": b.overrun, "overrun_pct": b.overrun_pct, "comment": b.comment,
    }


def _aware(dt: datetime | None) -> datetime | None:
    """Coerce a datetime to timezone-aware UTC (naive values are treated as UTC).

    Snapshots/models may store naive datetimes; comparisons and formatting here
    must be tz-aware to avoid mixing naive and aware values."""
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


# ----- RAG / status presentation -------------------------------------------------
# Presentation-layer maps and helpers that turn raw status codes into colours and
# localized labels. RAG = Red/Amber/Green (+ grey for "unknown").

RAG_COLOR = {"red": "#dc2626", "amber": "#d97706", "green": "#16a34a", "grey": "#6b7280"}


# Roadmap milestone palette (mirrors the reference "Global Roadmap" slide):
# navy ink for titles/themes, gold for EA, green for GA.
RM_INK = "#002060"


_CHANGE_LABELS = {
    "fr": {"jalon_added": "Nouveau jalon", "jalon_status": "Jalon",
           "quarter_pct": "Progression", "kpi_trend": "KPI"},
    "en": {"jalon_added": "New milestone", "jalon_status": "Milestone",
           "quarter_pct": "Progress", "kpi_trend": "KPI"},
}


# Leave types are stored as French labels; in English show "English (French)".
_LEAVE_TYPE_EN = {
    "Congés payés": "Paid leave", "RTT": "RTT", "Maladie": "Sick leave",
    "Formation": "Training", "Autre": "Other",
}


def leave_type_label(label: str, lang: str) -> str:
    """Localize a leave-type label. Leave types are stored in French; for an
    English report keep the French original in parentheses so it stays recognizable."""
    if _lang(lang) != "en":
        return label
    en = _LEAVE_TYPE_EN.get(label)
    return f"{en} ({label})" if en and en != label else label


def _change_text(ch: dict, lang: str = "fr") -> str:
    """Render one change record (from the per-squad 'changes' list) as a localized
    sentence, e.g. 'Milestone X: At risk → Blocked'. Handles added items and
    from/to transitions, adapting the separator to the language."""
    kind = ch.get("kind", "")
    label = ch.get("label", "")
    frm, to = ch.get("from"), ch.get("to")
    prefix = _CHANGE_LABELS[_lang(lang)].get(kind, kind)
    sep = " : " if _lang(lang) == "fr" else ": "
    if kind == "jalon_added":
        return f"{prefix}{sep}{label}"
    if to is not None and frm is not None:
        return f"{prefix} {label}{sep}{_status_label(str(frm), lang)} → {_status_label(str(to), lang)}"
    if to is not None:
        return f"{prefix} {label} → {_status_label(str(to), lang)}"
    return f"{prefix} {label}".strip()


# ----- Data assembly --------------------------------------------------------------

def build_report_data(db: Session, scope_tribe: int | None, year: int | None = None,
                      since_days: int = 7, now: datetime | None = None,
                      squad_id: int | None = None, lang: str | None = None,
                      squad_ids: list[int] | None = None, viewer=None, led_by=None) -> dict:
    """Assemble the combined dashboard + weekly-review data for the given scope.

    squad_id, when set, narrows the report to a single squad (ignoring scope_tribe).
    squad_ids, when set, restricts the report to that subset of squads (still within
    the caller's tribe scope) - used to pick which squads appear in a global roadmap.
    lang, when set, picks the report language; otherwise the general default_lang.
    led_by, when set, adds the squads that person leads outside ``scope_tribe`` (a
    leader may lead a squad of another tribe, and reads it like their own).
    """
    now = now or utcnow()
    cfg = get_general(db)
    threshold = cfg.get("staleness_threshold_days")
    year = year or reference_year(db)
    lang = _lang(lang or cfg.get("default_lang"))

    tribes = {t.id: t for t in db.scalars(select(Tribe)).all()}
    q = select(Squad).order_by(Squad.display_order, Squad.id).options(
        selectinload(Squad.roadmap_items),
        selectinload(Squad.quarter_progress), selectinload(Squad.kpis),
        selectinload(Squad.snapshots).load_only(ReportSnapshot.id, ReportSnapshot.squad_id, ReportSnapshot.submitted_at),
        selectinload(Squad.leader),
        selectinload(Squad.co_leaders), selectinload(Squad.contributors),
        selectinload(Squad.budgets), selectinload(Squad.key_messages),
    )
    id_filter = set(squad_ids) if squad_ids else None
    led: set[int] = set()
    if led_by is not None and getattr(led_by, "role", None) != "admin":
        from .deps import led_squad_ids
        led = set(db.scalars(led_squad_ids(db, led_by)).all())
    squads = []
    from .modulesconfig import get_modules, is_active
    kpis_on = is_active(get_modules(db), "squad_content", "kpis")
    for s in db.scalars(q).all():
        if squad_id is not None:
            if s.id == squad_id:
                squads.append(s)
            continue
        if scope_tribe is not None and s.tribe_id != scope_tribe and s.id not in led:
            continue  # tribe scope is the security boundary (plus the squads one leads)
        if id_filter is not None and s.id not in id_filter:
            continue  # caller-chosen subset
        squads.append(s)

    sq_ids = [s.id for s in squads]
    # The jalons' initiatives (docs/41): one lookup for every squad of the report.
    from .models import Initiative
    init_ids = {r.initiative_id for s in squads for r in s.roadmap_items if r.year == year}
    inits = ({i.id: i for i in db.scalars(select(Initiative).where(Initiative.id.in_(init_ids))).all()}
             if init_ids else {})

    def _init_of(r) -> dict:
        i = inits.get(r.initiative_id)
        return {"initiative_id": r.initiative_id, "initiative_tag": i.tag if i else None,
                "initiative_title": i.title if i else None}

    by_tribe: dict[int | None, list[dict]] = {}
    totals = {"squads": 0, "blocked": 0, "at_risk": 0, "stale": 0, "progress_sum": 0}

    for s in squads:
        c = st.counts(s, year)
        f = st.freshness(s, threshold, now)
        prog = st.year_progress(s, year)
        na = st.quarter_na(s, year)
        ann = annual_progress(s, year)
        mine = sorted((r for r in s.roadmap_items if r.year == year),
                      key=lambda x: (x.quarter, x.month or 0, x.display_order, x.id))
        # The squad's initiatives are those of its jalons, in their first order.
        seen_init: dict[int, dict] = {}
        for r in mine:
            if r.initiative_id not in seen_init and r.initiative_id in inits:
                i = inits[r.initiative_id]
                seen_init[r.initiative_id] = {"id": i.id, "tag": i.tag, "title": i.title}
        # Full per-squad content (roadmap by quarter + advancement), so the
        # report/PPTX can show everything, not just the dashboard summary. No OTD:
        # it is confidential and lives in its own menu (docs/41).
        detail = {
            "year": year,
            "initiatives": list(seen_init.values()),
            "quarters": [
                {"q": q, "pct": prog[q], "na": q in na,
                 "items": [
                     {"id": r.id, "title": r.title, "status": r.status, "owner": r.owner,
                      "stage": stage_tag(r.release_stage), "month": r.month,
                      **_init_of(r),
                      "dependency": dependency_label(r),
                      "nature": r.nature, "waits": _waits(r)}
                     for r in mine if r.quarter == q
                 ]}
                for q in (1, 2, 3, 4)
            ],
            # The squad's KPIs, typed in the reporting's KPI step. They reached no
            # document: loaded, then never shown. Only when the module is on.
            "kpis": ([{"name": k.name, "unit": k.unit or "",
                       "current": None if k.current_value is None else float(k.current_value),
                       "target": None if k.target_value is None else float(k.target_value),
                       "trend": k.trend_status}
                      for k in sorted(s.kpis, key=lambda x: (getattr(x, "display_order", 0) or 0, x.id))]
                     if kpis_on else []),
            # Hand-curated key messages (success / alert / risk) for this squad/year.
            "key_messages": [
                {"kind": m.kind, "text": m.text,
                 "created_at": _aware(m.created_at).isoformat() if m.created_at else None}
                for m in current_key_messages(s.key_messages, year)
            ],
            # Budget readout - only for a viewer allowed to see this squad's figures.
            "budget": _budget_for_report(s, year, viewer),
            # Lets a document tell "no budget follow-up" from "not shown here".
            "budget_enabled": bool(s.budget_enabled),
        }
        row = {
            "squad_id": s.id,
            "name": s.name,
            "leader": s.leader.display_name if s.leader else "",
            # The rest of the squad's leadership and who does its reporting: the
            # squad page names them, the document does too.
            "co_leaders": [u.display_name for u in sorted(s.co_leaders, key=lambda x: x.display_name or "")],
            "contributors": [u.display_name for u in sorted(s.contributors, key=lambda x: x.display_name or "")],
            "status": st.squad_status(s, year),
            "status_rag": _status_rag(st.squad_status(s, year)),
            # Le moral declare par la squad: la seule donnee du rapport qu'aucun
            # calcul ne produit, et celle qui explique souvent les autres.
            "mood": s.mood,
            "mood_at": _aware(s.mood_at).date().isoformat() if s.mood_at else None,
            "mood_comment": s.mood_comment,
            "quarters": {q: prog[q] for q in (1, 2, 3, 4)},
            "annual_pct": ann,
            "blocked": c["roadmap_blocked"],
            "at_risk": c["roadmap_at_risk"],
            "age_days": f.get("age_days"),
            "is_stale": bool(f.get("is_stale")),
            "delta": 0,
            "confidence": None,
            "note": None,
            "points_in_period": 0,
            "changes": [],
            "detail": detail,
        }
        by_tribe.setdefault(s.tribe_id, []).append(row)
        totals["squads"] += 1
        totals["blocked"] += row["blocked"]
        totals["at_risk"] += row["at_risk"]
        totals["stale"] += 1 if row["is_stale"] else 0
        # Only the squads that planned something count in the average.
        if c.get("roadmap_total", 0) > 0:
            totals["progress_sum"] += ann
            totals["planned"] = totals.get("planned", 0) + 1

    # Order squads within a tribe by severity: blocked, then at risk, then stale
    # reporting, then by name. (The old key sorted on
    # "delta", always 0, so the at-risk squads came out alphabetically and a cut
    # list could hide them behind green ones.)
    _severity = severity_key
    for rows in by_tribe.values():
        rows.sort(key=_severity)

    tribe_blocks = []
    for tid, rows in sorted(by_tribe.items(),
                            key=lambda kv: (tribes[kv[0]].display_order if kv[0] in tribes else 0,
                                            tribes[kv[0]].name if kv[0] in tribes else "")):
        tribe_blocks.append({
            "tribe_id": tid,
            "tribe_name": tribes[tid].name if tid in tribes else "-",
            "squads": rows,
        })

    # Attention list: blocked or regressing squads, across the whole scope.
    attention = [r for blk in tribe_blocks for r in blk["squads"]
                 if is_attention(r)]
    attention.sort(key=_severity)

    avg = round(totals["progress_sum"] / totals["planned"]) if totals.get("planned") else 0
    if squad_id is not None:
        sq = db.get(Squad, squad_id)
        # "Squad Castle", but "Squad A" and not "Squad Squad A".
        scope_name = ((sq.name if sq.name.lower().startswith("squad") else rt(lang, "squad_scope", name=sq.name))
                      if sq else rt(lang, "h_squad"))
    elif scope_tribe in tribes:
        scope_name = tribes[scope_tribe].name
    else:
        scope_name = rt(lang, "all_tribes")

    leaves_upcoming = _upcoming_leaves(db, scope_tribe, squad_id, sq_ids, now,
                                       whole_tribe=id_filter is None)

    return {
        "app_name": cfg.get("app_name") or "TeamFollowUP",
        "subtitle": cfg.get("app_subtitle") or "",
        "scope_name": scope_name,
        "squad_scoped": squad_id is not None,
        "lang": lang,
        "year": year,
        "since_days": since_days,
        "generated_at": now,
        "summary": {
            "squads_total": totals["squads"],
            "blocked": totals["blocked"],
            "at_risk": totals["at_risk"],
            "stale": totals["stale"],
            "avg_progress": avg,
        },
        "tribes": tribe_blocks,
        "attention": attention,
        "leaves_upcoming": leaves_upcoming,
        "leaves_enabled": _leaves_enabled(db),
    }


def _upcoming_leaves(db: Session, scope_tribe: int | None, squad_id: int | None,
                     sq_ids: list[int], now: datetime, *, whole_tribe: bool = True) -> list[dict]:
    """Approved/pending absences ending in the next 30 days, scoped like the report:
    the people of the squads it shows, plus the tribe's own people when it shows
    a whole tribe (``whole_tribe``). A report showing no squad shows no absence.
    Empty list when the leaves module is disabled."""
    from .modulesconfig import get_modules, is_active
    if not is_active(get_modules(db), "leaves"):
        return []
    from .leavesconfig import ACTIVE_STATUSES, leave_days
    from .models import Leave, Member, User

    today = now.date()
    horizon = today + timedelta(days=30)
    stmt = select(Leave).where(Leave.status.in_(ACTIVE_STATUSES),
                               Leave.end_date >= today, Leave.start_date <= horizon)
    if squad_id is not None:
        uids = list(db.scalars(select(Member.user_id).where(
            Member.squad_id == squad_id, Member.user_id.isnot(None))).all())
        stmt = stmt.where(Leave.user_id.in_(uids or [-1]))
    else:
        if not sq_ids:
            return []
        uids = list(db.scalars(select(Member.user_id).where(
            Member.squad_id.in_(sq_ids), Member.user_id.isnot(None))).all())
        if scope_tribe is not None and whole_tribe:
            stmt = stmt.where(or_(Leave.tribe_id == scope_tribe, Leave.user_id.in_(uids or [-1])))
        else:
            stmt = stmt.where(Leave.user_id.in_(uids or [-1]))

    out: list[dict] = []
    names: dict[int, str] = {}
    for lv in db.scalars(stmt.order_by(Leave.start_date, Leave.id)).all():
        if lv.user_id not in names:
            u = db.get(User, lv.user_id)
            names[lv.user_id] = u.display_name if u else f"#{lv.user_id}"
        out.append({
            "name": names[lv.user_id],
            "type_label": lv.type.label if lv.type else "",
            "detail": lv.detail or "",
            "type_color": lv.type.color if lv.type else "#6B7280",
            "start": lv.start_date.strftime("%d/%m"), "end": lv.end_date.strftime("%d/%m"),
            "days": leave_days(lv), "status": lv.status,
        })
    return out


# ----- HTML rendering -------------------------------------------------------------

def _bar(pct: int, rag: str = "green") -> str:
    """HTML progress bar clamped to 0..100, filled with the RAG colour."""
    pct = max(0, min(100, int(pct or 0)))
    color = RAG_COLOR.get(rag, RAG_COLOR["green"])
    return (
        f'<div class="bar"><div class="bar-fill" style="width:{pct}%;background:{color}"></div>'
        f'<span class="bar-label">{pct}%</span></div>'
    )


def _delta_html(delta: int) -> str:
    """Week-over-week delta as a coloured arrow (▲ green / ▼ red / → neutral)."""
    if delta > 0:
        return f'<span style="color:{RAG_COLOR["green"]}">▲ +{delta}</span>'
    if delta < 0:
        return f'<span style="color:{RAG_COLOR["red"]}">▼ {delta}</span>'
    return '<span style="color:#6b7280">→ 0</span>'


def _kpi_value(k: dict, lang: str) -> str:
    """ "9 / 12 clusters": the current value against its target, as typed."""
    def num(v):
        if v is None:
            return "-"
        return (str(int(v)) if float(v).is_integer() else f"{v:.1f}").replace(".", "," if lang != "en" else ".")
    unit = f" {k['unit']}" if k.get("unit") else ""
    target = f" / {num(k['target'])}" if k.get("target") is not None else ""
    return f"{num(k.get('current'))}{target}{unit}"


_KPI_RAG = {"on_target": "green", "under_pressure": "amber", "missed": "red"}


def _kpis_html(det: dict, lang: str, e) -> str:
    kpis = det.get("kpis") or []
    if not kpis:
        return ""
    rows = "".join(
        f'<li><span class="dot" style="background:{RAG_COLOR[_KPI_RAG.get(k["trend"], "grey")]}"></span>'
        f'<strong>{e(k["name"])}</strong>{_sep(lang)}{e(_kpi_value(k, lang))}'
        f' <span class="muted">({e(rt(lang, "kpi_" + k["trend"]))})</span></li>'
        for k in kpis)
    return f'<div class="d-sub">{e(rt(lang, "h_kpis"))}</div><ul class="d-obj">{rows}</ul>'


def _squad_detail_parts(r: dict, lang: str, e, *, with_title: bool = True) -> list[str]:
    """One squad's detail block, in the order of the squad page: the annual
    timeline (quarters, then the jalons boxed by initiative), then key messages
    and budget."""
    det = r.get("detail") or {}
    parts: list[str] = ['<div class="sq-detail">']
    if with_title:
        parts.append(f'<h3>{e(r["name"])} <span class="muted">({r["annual_pct"]}%)</span> '
                     f'{_mood_html(r, lang, e)}</h3>')
        if r.get("co_leaders") or r.get("contributors"):
            parts.append(f'<div class="muted small">{e(rt(lang, "h_leader"))}{_sep(lang)}{e(r.get("leader") or "-")}'
                         f'{_people_line(r, lang, e)}</div>')

    # La frise: les trimestres, puis les jalons ranges par initiative et poses a
    # leur date.
    parts.append(_timeline_html(det, lang, e, det.get("year") or 0))

    parts.append(_kpis_html(det, lang, e))

    # Key messages
    kms = det.get("key_messages") or []
    parts.append(f'<div class="d-sub">{e(rt(lang, "h_key_messages"))}</div>')
    if kms:
        km_rag = {"success": "green", "alert": "amber", "risk": "red"}
        parts.append('<ul class="d-obj">')
        for m in kms:
            rag = km_rag.get(m["kind"], "grey")
            ts = f' <span class="muted">({e(fmt_datetime(m["created_at"], lang))})</span>' if m.get("created_at") else ""
            parts.append(f'<li><span class="dot" style="background:{RAG_COLOR[rag]}"></span>'
                         f'<strong>{e(rt(lang, "km_" + m["kind"]))}</strong>{_sep(lang)}{e(m["text"])}{ts}</li>')
        parts.append('</ul>')
    else:
        parts.append(f'<div class="muted small">{e(rt(lang, "no_key_message"))}</div>')

    # Budget (present only when the viewer may see this squad's figures)
    bud = det.get("budget")
    if bud is not None:
        fmtn = lambda v: fmt_money(v, lang)
        st_rag = {"on_track": "green", "at_risk": "amber", "over": "red"}[bud["status"]]
        st_lbl = rt(lang, {"on_track": "b_on_track", "at_risk": "b_at_risk", "over": "b_over"}[bud["status"]])
        over = f' (+{fmtn(bud["overrun"])}, {bud["overrun_pct"]}%)' if bud["status"] == "over" else ""
        parts.append(f'<div class="d-sub">{e(rt(lang, "h_budget"))} '
                     f'<span class="dot" style="background:{RAG_COLOR[st_rag]}"></span> '
                     f'<span class="muted">{e(st_lbl)}{e(over)}</span></div>')
        if bud["total"] is None and bud["spent"] is None and bud["forecast"] is None:
            parts.append(f'<div class="muted small">{e(rt(lang, "no_budget"))}</div>')
        else:
            sp = f' <span class="muted">({bud["spent_pct"]}%)</span>' if bud.get("spent_pct") is not None else ""
            fp = f' <span class="muted">({bud["forecast_pct"]}%)</span>' if bud.get("forecast_pct") is not None else ""
            parts.append('<ul class="d-obj">')
            parts.append(f'<li>{e(rt(lang, "b_total"))}{_sep(lang)}<strong>{fmtn(bud["total"])}</strong></li>')
            parts.append(f'<li>{e(rt(lang, "b_spent"))}{_sep(lang)}<strong>{fmtn(bud["spent"])}</strong>{sp}</li>')
            parts.append(f'<li>{e(rt(lang, "b_forecast"))}{_sep(lang)}<strong>{fmtn(bud["forecast"])}</strong>{fp}</li>')
            if bud.get("comment"):
                parts.append(f'<li class="muted">{e(bud["comment"])}</li>')
            parts.append('</ul>')

    parts.append('</div>')  # .sq-detail
    return parts


_STATIC_ASSETS = os.path.join(os.path.dirname(__file__), "static", "assets")


_KM_BADGE = {"success": "badge-green", "alert": "badge-orange", "risk": "badge-red"}


_BUD_BADGE = {"on_track": "badge-green", "at_risk": "badge-orange", "over": "badge-red"}


def _app_css() -> str:
    """The application's own built stylesheet (served under /assets), so a
    single-squad export renders with the exact look of the squad page. Falls back
    to the report stylesheet when no build is present (e.g. tests)."""
    try:
        for fn in sorted(os.listdir(_STATIC_ASSETS)):
            if fn.endswith(".css"):
                with open(os.path.join(_STATIC_ASSETS, fn), encoding="utf-8") as fh:
                    return f"<style>{fh.read()}</style>"
    except OSError:
        pass
    return _CSS


def _squad_app_cards(det: dict, lang: str, e, year: int) -> list[str]:
    """The squad page's cards, in page order: the annual timeline, then key
    messages and budget, using the application's own component classes."""
    fmtn = lambda v: fmt_money(v, lang)
    C: list[str] = []

    # La frise annuelle, dans sa propre carte: le meme bloc unique que la page.
    C.append(f'<div class="card">{_timeline_html(det, lang, e, year)}</div>')

    # The squad's KPIs, when it has some.
    if det.get("kpis"):
        C.append(f'<div class="card">{_kpis_html(det, lang, e)}</div>')

    # Key messages
    C.append(f'<div class="card"><h2>{e(rt(lang, "h_key_messages"))}</h2>')
    kms = det.get("key_messages") or []
    if kms:
        for m in kms:
            ts = f'<div class="small muted">{e(fmt_datetime(m["created_at"], lang))}</div>' if m.get("created_at") else ""
            C.append(f'<div class="item-row"><span class="badge {_KM_BADGE.get(m["kind"], "badge-grey")}">'
                     f'{e(rt(lang, "km_" + m["kind"]))}</span>'
                     f'<div class="grow"><div class="small">{e(m["text"])}</div>{ts}</div></div>')
    else:
        C.append(f'<div class="small muted">{e(rt(lang, "no_key_message"))}</div>')
    C.append('</div>')

    # Budget (present only when the viewer may see the figures)
    bud = det.get("budget")
    if bud is not None:
        st_lbl = rt(lang, {"on_track": "b_on_track", "at_risk": "b_at_risk", "over": "b_over"}[bud["status"]])
        over = f' (+{fmtn(bud["overrun"])}, {bud["overrun_pct"]}%)' if bud["status"] == "over" else ""
        C.append(f'<div class="card"><div class="between"><h2 style="margin:0">{e(rt(lang, "h_budget"))}</h2>'
                 f'<span class="badge {_BUD_BADGE[bud["status"]]}">{e(st_lbl)}{e(over)}</span></div>')
        if bud["total"] is None and bud["spent"] is None and bud["forecast"] is None:
            C.append(f'<div class="small muted">{e(rt(lang, "no_budget"))}</div>')
        else:
            sp = f' ({bud["spent_pct"]}%)' if bud.get("spent_pct") is not None else ""
            fp = f' ({bud["forecast_pct"]}%)' if bud.get("forecast_pct") is not None else ""
            C.append('<div class="stack" style="gap:6px;margin-top:6px">'
                     f'<div class="between"><span class="small muted">{e(rt(lang, "b_total"))}</span>'
                     f'<span class="strong">{fmtn(bud["total"])}</span></div>'
                     f'<div class="between"><span class="small muted">{e(rt(lang, "b_spent"))}</span>'
                     f'<span class="strong">{fmtn(bud["spent"])}{sp}</span></div>'
                     f'<div class="between"><span class="small muted">{e(rt(lang, "b_forecast"))}</span>'
                     f'<span class="strong">{fmtn(bud["forecast"])}{fp}</span></div>')
            if bud.get("comment"):
                C.append(f'<div class="small muted" style="margin-top:4px">{e(bud["comment"])}</div>')
            C.append('</div>')
        C.append('</div>')

    return C


# ----- La frise annuelle (HTML) ---------------------------------------------------
#
# Le meme bloc que la page d'une squad, rendu en HTML autonome: son style ne
# depend pas de la feuille de l'application, parce que ce meme HTML sert aussi
# l'export JPG et le rapport multi-squads, qui eux ne la chargent pas. Les
# couleurs restent prises dans les variables du theme quand elles existent, pour
# qu'un export garde la charte choisie dans Administration > Personnalisation.

_TIMELINE_CSS = """<style>
/* La frise tient sur trois etages et un seul sens de lecture: les trimestres et
   les mois en tete, les engagements poses sur leur mois, puis les boites de
   jalons, reliees a leur date par un trait qui ne remonte jamais plus haut que
   les engagements. C'est ce qui garantit qu'aucun trait ne traverse un titre. */
.xtl{margin-top:10px}
.xtl-scroll{overflow-x:auto}
.xtl-scroll{overflow-x:auto;margin-top:10px}
.xtl-grid{min-width:920px}
/* Aucun ecart entre les colonnes: c'est ce qui permet a un repere de tomber
   exactement sur sa case de mois, d'une rangee a l'autre. L'air se prend en marge
   interne, dans les cellules. */
.xtl-row{display:grid;grid-template-columns:190px repeat(12,1fr);align-items:start}
.xtl-label{min-width:0;padding:4px 8px 4px 0;font-size:13px}
.xtl-q{background:var(--ice-soft,#E8F0FE);border:1px solid var(--line,#E2E8F0);border-radius:10px;
  padding:6px 8px;margin:0 6px 4px 0}
.xtl-q-head{display:flex;justify-content:space-between;align-items:baseline}
.xtl-q-head b{color:var(--navy,#1E2761);font-size:13px}
.xtl-q-head span{font-size:12px;color:var(--grey,#64748B)}
.xtl-bar{height:5px;background:var(--line,#E2E8F0);border-radius:99px;margin-top:5px;overflow:hidden}
.xtl-bar>span{display:block;height:100%;background:var(--accent,#175CD3);border-radius:99px}
.xtl-qc{margin-top:4px;font-size:12px;color:var(--grey,#64748B);overflow:hidden;
  text-overflow:ellipsis;white-space:nowrap}
.xtl-months{border-bottom:1px solid var(--line,#E2E8F0);padding-bottom:4px;margin-bottom:2px}
.xtl-m{text-align:center;font-size:12px;color:var(--grey,#64748B)}
/* Un engagement tient dans la largeur d'un mois, pas plus: son titre passe a la
   ligne. Etale a cote de son etoile, il courait sur trois ou quatre mois et on ne
   savait plus a quelle colonne il repondait. Deux engagements du meme mois se
   suivent dans la meme colonne, l'un sous l'autre. */
.xtl-otds{padding:6px 0 8px}
.xtl-otd-cell{display:flex;flex-direction:column;gap:6px;min-width:0;padding:0 3px}
.xtl-otd{display:flex;flex-direction:column;align-items:center;gap:2px;min-width:0;
  font-size:11.5px;font-weight:700;line-height:14px;text-align:center}
.xtl-otd .xtl-star{line-height:0}
.xtl-otd span{overflow-wrap:break-word;min-width:0}
/* Deux couleurs, et deux seulement: ce qui est peint ici n'est pas le statut
   (il se lit sur les jalons) mais QUI a pris l'engagement. */
.xtl-scope-management{color:#1E2761}
.xtl-scope-squad{color:#0E7490}
/* Le trait qui relie une boite a sa date: en pointille, d'une encre claire, et
   tout droit. Il traverse la bande des engagements par le couloir libre que
   laisse le bord de leur case, donc il ne croise aucun titre. Il est pose dans
   cette bande meme, etire sur toute sa hauteur, ce qui evite de la mesurer. */
.xtl-drop{align-self:stretch;width:0;border-left:1px dashed var(--line,#CBD5E1);
  position:relative;margin-bottom:-9px}
.xtl-drop::before{content:"";position:absolute;left:-3.5px;top:-9px;width:6px;height:6px;
  border-radius:50%;background:var(--line,#CBD5E1)}
.xtl-drop::after{content:"";position:absolute;left:-4px;bottom:-5px;width:0;height:0;
  border-left:4px solid transparent;border-right:4px solid transparent;
  border-top:5px solid var(--line,#CBD5E1)}
/* Une boite par engagement, ou par theme pour les jalons qui n'en tiennent aucun,
   avec son titre dedans et ses jalons l'un sous l'autre. Elle commence au bord de
   la case de son mois, ce qui est ce qui permet au trait d'etre droit. */
.xtl-boxes{align-items:start}
/* Les boites d'un trimestre s'empilent, elles ne se partagent pas sa largeur:
   une boite large porte un texte plus gros et ne coupe pas ses mots. Le deck
   suit la meme regle, et les deux supports doivent montrer le meme dessin. */
.xtl-quarter{display:flex;flex-direction:column;gap:8px;min-width:0;
  align-items:stretch;padding-right:8px}
.xtl-box{flex:0 0 auto;min-width:0;border:1px dashed var(--line,#CBD5E1);border-radius:8px;
  padding:7px 9px;background:#fff}
.xtl-box-title{font-weight:700;font-size:13px;line-height:16px;color:var(--navy,#1E2761);
  padding-bottom:4px;overflow-wrap:break-word}
/* La coche est a droite: la colonne de gauche est celle des titres, et un oeil
   qui descend une liste lit des titres alignes. */
.xtl-jal{display:flex;flex-direction:row-reverse;align-items:flex-start;gap:6px;
  font-size:12.5px;line-height:16px;padding:2px 0;overflow-wrap:break-word;min-width:0}
.xtl-jal>span{flex:1}
.xtl-jal>span{min-width:0}
.xtl-jal em{font-style:normal;font-size:11px;color:var(--grey,#64748B)}
.xtl-jal em.xtl-dep.late{color:var(--red,#B42318);font-weight:600}
/* La dependance sur sa propre ligne: a la suite du titre, elle prenait le pas sur
   lui alors que c'est le titre qu'on lit en premier. */
.xtl-dep{display:block}
/* La coche: pleine et cochee quand le jalon est livre, un anneau sinon. On voit
   d'un coup ce qui est fait, et la couleur dit le reste. */
.xtl-tick{flex:0 0 auto;width:14px;height:14px;margin-top:2px;border-radius:50%;
  border:2px solid currentColor;position:relative}
.xtl-jal.rag-green{color:var(--green,#027A48)}
.xtl-jal.rag-amber{color:var(--orange,#B54708)}
.xtl-jal.rag-red{color:var(--red,#B42318)}
.xtl-jal.rag-grey{color:var(--grey,#94A3B8)}
.xtl-jal>span{color:var(--ink,#111827)}
.xtl-jal.done .xtl-tick{background:currentColor}
.xtl-jal.done .xtl-tick::after{content:"";position:absolute;left:3px;top:0;width:4px;
  height:8px;border:solid #fff;border-width:0 2px 2px 0;transform:rotate(45deg)}
/* Trois etats, trois dessins: plein et coche = fait, un point au centre = en
   cours, vide = pas commence. La couleur seule ne se lit pas de loin. */
.xtl-jal:not(.done):not(.rag-grey) .xtl-tick::after{content:"";position:absolute;
  left:50%;top:50%;width:6px;height:6px;margin:-3px 0 0 -3px;border-radius:50%;
  background:currentColor}
.xtl-none{font-size:12px;color:var(--grey,#64748B);grid-column:span 12;padding:4px 0}
.xtl-legend{display:flex;gap:16px;flex-wrap:wrap;font-size:11px;color:var(--grey,#64748B);
  padding:8px 0 0}
.xtl-legend span{display:inline-flex;align-items:center;gap:6px}
.xtl-legend i{width:9px;height:9px;border-radius:50%}
.xtl-mood{display:inline-flex;align-items:center;gap:8px}
.xtl-mood .mood-cloud{display:block;flex:0 0 auto}
.xtl .between{display:flex;justify-content:space-between;gap:16px}
.xtl .small,.xtl-mood .small{font-size:12px}
.xtl .muted,.xtl-mood .muted{color:var(--grey,#64748B)}
.xtl .strong{font-weight:700}
.xtl h2{font-size:16px;margin:0 0 2px;padding:0;border:0;color:var(--navy,#1E2761);
  text-transform:none;letter-spacing:normal}
</style>"""


def _mood_html(r: dict, lang: str, e) -> str:
    """Le moral declare, avec sa date: un moral de mars affiche en septembre ment
    plus surement qu'une case vide."""
    mood = r.get("mood")
    # Un nuage dessine, pas un emoji: l'emoji depend de la police installee sur le
    # poste qui ouvre le document, et sort en carre la ou elle manque.
    face = mood_cloud_svg(mood, size=34)
    when = f' <span class="muted small">{e(rt(lang, "mood_at", d=fmt_date(r["mood_at"], lang)))}</span>' if r.get("mood_at") else ""
    note = f' <span class="muted small">{e(r["mood_comment"])}</span>' if r.get("mood_comment") else ""
    return (f'<span class="xtl-mood">{face}'
            f'<span class="small">{e(rt(lang, "h_mood"))}{_sep(lang)}{e(mood_label(mood, lang))}</span>'
            f'{when}{note}</span>')


def _page_min_width(data: dict) -> int:
    """La largeur minimale de la page, pour que la frise la plus large tienne.

    Sans elle, la frise defile a l'interieur de sa carte: a l'ecran c'est
    acceptable, mais le JPG est rendu a la largeur de la page et n'aurait montre
    que les premieres boites. Une page large defile, un document tronque ment.
    """
    widths = [_grid_width(r["detail"]) for blk in data.get("tribes") or []
              for r in blk["squads"] if r.get("detail")]
    return max(widths, default=920) + 56


def _grid_width(det: dict) -> int:
    """La largeur minimale de la frise, en pixels, selon le trimestre le plus charge.

    Les boites d'un trimestre s'empilent au lieu de se partager sa largeur, donc la
    frise ne s'elargit plus a chaque boite. Douze mois a quatre-vingt-dix pixels
    et la page reste a une largeur qu'un ecran montre en entier.
    """
    return max(920, 190 + 90 * 12)


def _timeline_html(det: dict, lang: str, e, year: int) -> str:
    """La frise: les trimestres, la bande des mois, puis les boites de jalons (une
    par initiative et par trimestre) reliees a leur date.

    Meme dessin et meme groupement que la slide (``timeline_groups``): deux mises
    en page qui se contrediraient sur la place d'un jalon seraient pires qu'une
    seule imparfaite.
    """
    months = _MONTHS[_lang(lang)]
    quarters = {qd["q"]: qd for qd in det.get("quarters") or []}
    P = [f'<div class="xtl"><div class="between" style="align-items:flex-start">'
         f'<div><h2 style="margin:0">{e(rt(lang, "h_timeline", year=year))}</h2>'
         f'<div class="small muted">{e(rt(lang, "tl_hint"))}</div></div>'
         f'<div class="xtl-legend">'
         f'<span><i style="background:{RAG_COLOR["grey"]}"></i>{e(_status_label("not_started", lang))}</span>'
         f'<span><i style="background:{RAG_COLOR["green"]}"></i>{e(_status_label("on_track", lang))}</span>'
         f'<span><i style="background:{RAG_COLOR["amber"]}"></i>{e(_status_label("at_risk", lang))}</span>'
         f'<span><i style="background:{RAG_COLOR["red"]}"></i>{e(_status_label("blocked", lang))}</span>'
         f'</div></div><div class="xtl-scroll">'
         f'<div class="xtl-grid" style="min-width:{_grid_width(det)}px">']

    # Les trimestres, avec l'avancement calcule de chacun.
    P.append('<div class="xtl-row"><div class="xtl-label"></div>')
    for q in (1, 2, 3, 4):
        qd = quarters.get(q) or {"pct": 0}
        pct = max(0, min(100, int(qd.get("pct") or 0)))
        planned = bool(qd.get("items"))
        # Nothing planned is not "0 % delivered": the annual figure ignores it too.
        # A quarter the squad is not concerned by says so, rather than "nothing planned".
        shown = f"{pct} %" if planned else e(rt(lang, "q_na" if qd.get("na") else "q_nothing"))
        P.append(f'<div style="grid-column:span 3"><div class="xtl-q">'
                 f'<div class="xtl-q-head"><b>Q{q}</b><span>{shown}</span></div>'
                 + (f'<div class="xtl-bar"><span style="width:{pct}%"></span></div>' if planned else "")
                 + '</div></div>')
    P.append('</div>')

    # Les mois, qui donnent la resolution de l'axe, juste sous les trimestres.
    P.append('<div class="xtl-row xtl-months"><div class="xtl-label"></div>')
    P.extend(f'<div class="xtl-m">{e(m)}</div>' for m in months)
    P.append('</div>')

    groups = timeline_groups(det)
    # Les traits descendent des mois vers les boites.
    if groups:
        P.append('<div class="xtl-row xtl-otds"><div class="xtl-label"></div><div class="xtl-cell"></div>')
        for g in groups:
            P.append(f'<i class="xtl-drop" aria-hidden="true"'
                     f' style="grid-column:{2 + g["month"]};grid-row:1"></i>')
        P.append('</div>')

    # Les traits, puis les boites. Les boites sont rangees dans l'ordre des dates
    # et de largeur egale: un trait relie chacune a son mois sans jamais croiser
    # son voisin.
    if groups:
        # Un trimestre, une cellule: ses boites s'en partagent la largeur et n'en
        # sortent pas. Une boite a cheval sur deux trimestres se lisait sous le
        # mauvais, et une boite de decembre n'avait nulle part ou s'etendre.
        by_quarter: dict[int, list] = {}
        for g in groups:
            by_quarter.setdefault(g["month"] // 3, []).append(g)
        P.append('<div class="xtl-row xtl-boxes"><div class="xtl-label"></div>')
        for quarter in range(4):
            P.append('<div class="xtl-quarter" style="grid-column:span 3">')
            for g in by_quarter.get(quarter, []):
                P.append('<div class="xtl-box">')
                if g["title"]:
                    P.append(f'<div class="xtl-box-title">{e(g["title"])}</div>')
                for it in g["items"]:
                    stage = f' <em>{e(it["stage"])}</em>' if it.get("stage") else ""
                    # La dependance est souvent la seule ligne qui explique un
                    # glissement. Elle reste en HTML, qui n'a pas de bas de page a
                    # tenir, sur sa propre ligne pour ne pas noyer le titre.
                    late = any(w.get("late") for w in it.get("waits") or [])
                    dep = (f'<em class="xtl-dep{" late" if late else ""}">{e(rt(lang, "dep"))} {e(it["dependency"])}'
                           + (f', {e(_DEP_T[_lang(lang)]["late"].lower())}' if late else "") + '</em>'
                           if it.get("dependency") else "")
                    done = " done" if it["status"] == "done" else ""
                    gear = (_GEAR_HTML + " ") if it.get("nature") == "tech" else ""
                    P.append(f'<div class="xtl-jal rag-{_status_rag(it["status"])}{done}"'
                             f' title="{e(_status_label(it["status"], lang))}, {e(nature_label(it.get("nature"), lang))}">'
                             f'<i class="xtl-tick"></i>'
                             f'<span>{gear}{e(it["title"])}{stage}{dep}</span></div>')
                P.append('</div>')
            P.append('</div>')
        P.append('</div>')
    else:
        P.append(f'<div class="xtl-row"><div class="xtl-label"></div>'
                 f'<div class="xtl-none">{e(rt(lang, "tl_empty"))}</div></div>')

    P.append('</div>')
    P.append('</div></div>')
    return "".join(P)

def severity_key(r: dict):
    """Order of squads in every document: blocked, then at risk, then stale
    reporting, then by name."""
    return (-r["blocked"], -r["at_risk"], not r.get("is_stale"), r["name"].lower())


def is_attention(r: dict) -> bool:
    """A squad the documents list under "attention points"."""
    return r["blocked"] > 0 or bool(r.get("is_stale"))


def _leaves_enabled(db: Session) -> bool:
    """Is the absences module on (the documents drop their absences column when not)?"""
    from .modulesconfig import get_modules, is_active
    return bool(is_active(get_modules(db), "leaves"))


def _render_squad_page(data: dict, standalone: bool, e, lang: str, changes: dict | None = None) -> str:
    """Single-squad export rendered with the application's own stylesheet and
    component markup, so it looks exactly like the squad page."""
    r = next((rr for blk in data["tribes"] for rr in blk["squads"] if rr.get("detail")), None)
    style = _app_css()
    if r is None:
        body = f'<div class="export-page"><h1>{e(data["scope_name"])}</h1></div>'
    else:
        year = data["year"]
        fresh_cls = "badge-grey" if r["is_stale"] else "badge-navy"
        fresh_lbl = rt(lang, "stale") if r["is_stale"] else rt(lang, "h_freshness_ok")
        badges = [f'<span class="badge badge-navy">{e(rt(lang, "h_progress_long"))} {r["annual_pct"]}%</span>']
        if r["blocked"]:
            badges.append(f'<span class="badge badge-red">{r["blocked"]} {e(rt(lang, "h_blocked"))}</span>')
        if r["at_risk"]:
            badges.append(f'<span class="badge badge-orange">{r["at_risk"]} {e(rt(lang, "h_atrisk"))}</span>')
        badges.append(f'<span class="badge {fresh_cls}">{e(fresh_lbl)}</span>')
        badges.append(_mood_html(r, lang, e))
        P = [f'<div class="export-page"><h1 style="color:var(--navy);margin:0 0 8px">{e(r["name"])}</h1>',
             f'<div class="inline" style="gap:10px;flex-wrap:wrap;margin-bottom:6px">{"".join(badges)}</div>',
             f'<div class="muted small" style="margin-bottom:16px">{e(rt(lang, "h_leader"))}{_sep(lang)}'
             f'<span class="strong">{e(r["leader"] or "-")}</span>, {e(rt(lang, "year"))} {year}'
             f'{_people_line(r, lang, e)}</div>',
             '<div class="stack" style="gap:18px">']
        # "What's new since your last report": a squad's own mail announced
        # "[3 new items]" in its subject and never showed them.
        if changes is not None and not changes.get("first"):
            from .mailbody import changes_block
            box = changes_block(changes, lang)
            if box:
                P.insert(-1, '<div style="border:1px solid #dbe4ff;background:#f5f8ff;'
                             f'border-radius:10px;padding:12px 16px;margin:0 0 16px">{box}</div>')
        P.extend(_squad_app_cards(r["detail"], lang, e, year))
        P.append('</div></div>')
        body = "\n".join(P)
    page_css = ('<style>body{background:var(--bg,#F5F7FA);margin:0;padding:24px;color:var(--text,#1E293B);'
                'font-family:-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif}'
                '.export-page{max-width:1040px;margin:0 auto}'
                '.init-tbl{width:100%;border-collapse:collapse}'
                '.init-tbl th,.init-tbl td{text-align:left;padding:6px 8px;border-bottom:1px solid var(--line,#E2E8F0)}</style>')
    if not standalone:
        return f'{style}{page_css}{_TIMELINE_CSS}{body}'
    title = e(r["name"]) if r else e(data["scope_name"])
    wide = _page_min_width(data)
    return (f'<!doctype html><html lang="{e(lang)}"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<title>{title}</title>{style}{page_css}{_TIMELINE_CSS}'
            f'<style>.export-page{{max-width:{wide - 48}px}}</style>'
            f'</head><body style="min-width:{wide}px">{body}</body></html>')


# =============================================================================
# "What's new since your last report" - change detection against a stored
# per-scope baseline (see models.ReportBaseline).
# =============================================================================

def _ms_lbl(status: str, lang: str) -> str:
    """Localized milestone-status label for the changelog (passes unknowns through)."""
    return rt(lang, {"not_started": "ms_not_started", "on_track": "ms_on_track", "at_risk": "ms_at_risk",
                     "blocked": "ms_blocked", "done": "ms_done"}.get(status, "h_status")) \
        if status in ("not_started", "on_track", "at_risk", "blocked", "done") else status


def report_signature(data: dict) -> dict:
    """Compact, diff-friendly snapshot of a report's per-squad state."""
    sig: dict = {}
    for blk in data.get("tribes", []):
        for r in blk.get("squads", []):
            d = r.get("detail", {}) or {}
            b = d.get("budget") or None
            sig[str(r["squad_id"])] = {
                "name": r["name"],
                "status": r.get("status"),
                "annual_pct": r.get("annual_pct", 0),
                "is_stale": bool(r.get("is_stale")),
                # By jalon id: two jalons may share a title (docs/41 lets them).
                # A baseline written before kept them by title ("milestones"):
                # diff_report still reads it.
                "jalons": {str(it["id"] if it.get("id") is not None else it["title"]):
                           [it["title"], it["status"]]
                           for q in d.get("quarters", []) for it in q.get("items", [])},
                "budget": {k: b.get(k) for k in ("total", "spent", "forecast", "status")} if b else None,
                "km": len(d.get("key_messages", [])),
            }
    return sig


def _sig_jalons(cur: dict, prev: dict) -> tuple[dict, dict]:
    """The jalons of one squad on both sides, ``{key: (title, status)}``, keyed
    alike. A baseline written before the jalons were keyed by id holds them by
    title (``milestones``): the current side is then keyed by title too, so the
    first report after the upgrade shows no change that did not happen."""
    def by_id(sig):
        return {k: (v[0], v[1]) for k, v in (sig.get("jalons") or {}).items()}

    def by_title(sig):
        if "jalons" in sig:
            return {v[0]: (v[0], v[1]) for v in sig["jalons"].values()}
        return {t: (t, s) for t, s in (sig.get("milestones") or {}).items()}
    if "jalons" in prev and "jalons" in cur:
        return by_id(cur), by_id(prev)
    return by_title(cur), by_title(prev)


def diff_report(prev: dict | None, cur: dict, lang: str) -> dict:
    """Compare two report signatures. Returns
    {first, count, summary, by_squad:[{name, items:[str]}]}."""
    if not prev:
        return {"first": True, "count": 0, "summary": "", "by_squad": []}
    by_squad: list[dict] = []
    tally = {"moved": 0, "delivered": 0, "blocked": 0, "stale": 0}
    for sid, c in cur.items():
        p = prev.get(sid)
        items: list[str] = []
        if p is None:
            items.append(rt(lang, "chg_new_squad", name=c["name"]))
        else:
            if c["annual_pct"] != p["annual_pct"]:
                d = c["annual_pct"] - p["annual_pct"]
                items.append(rt(lang, "chg_progress", d=(f"+{d}" if d > 0 else str(d))))
                tally["moved"] += 1
            if c.get("status") != p.get("status") and p.get("status"):
                items.append(rt(lang, "chg_status", frm=p["status"], to=c["status"]))
            cur_ms, prev_ms = _sig_jalons(c, p)
            for key, (title, stt) in cur_ms.items():
                if key not in prev_ms:
                    items.append(rt(lang, "chg_ms_new", title=title))
                elif prev_ms[key][1] != stt:
                    was = prev_ms[key][1]
                    items.append(rt(lang, "chg_ms_status", title=title,
                                    frm=_ms_lbl(was, lang), to=_ms_lbl(stt, lang)))
                    if stt == "done":
                        tally["delivered"] += 1
                    if stt == "blocked" and was != "blocked":
                        tally["blocked"] += 1
            for key, (title, _stt) in prev_ms.items():
                if key not in cur_ms:
                    items.append(rt(lang, "chg_ms_removed", title=title))
            if (c.get("budget") or {}) != (p.get("budget") or {}):
                items.append(rt(lang, "chg_budget"))
            if c.get("km", 0) > p.get("km", 0):
                items.append(rt(lang, "chg_km", n=c["km"] - p["km"]))
            if c["is_stale"] and not p["is_stale"]:
                items.append(rt(lang, "chg_stale"))
                tally["stale"] += 1
            elif not c["is_stale"] and p["is_stale"]:
                items.append(rt(lang, "chg_unstale"))
        if items:
            by_squad.append({"name": c["name"], "items": items})
    # Squads present in the baseline but gone from the current report (deleted /
    # moved out of scope) are reported as removals.
    for sid, p in prev.items():
        if sid not in cur:
            by_squad.append({"name": p["name"], "items": [rt(lang, "chg_squad_removed", name=p["name"])]})

    count = sum(len(s["items"]) for s in by_squad)
    parts = []
    if tally["moved"]:
        parts.append(rt(lang, "sum_moved", n=tally["moved"]))
    if tally["delivered"]:
        parts.append(rt(lang, "sum_delivered", n=tally["delivered"]))
    if tally["blocked"]:
        parts.append(rt(lang, "sum_blocked", n=tally["blocked"]))
    if tally["stale"]:
        parts.append(rt(lang, "sum_stale", n=tally["stale"]))
    return {"first": False, "count": count, "summary": ", ".join(parts), "by_squad": by_squad}


def subject_prefix(changes: dict | None, lang: str) -> str:
    """Subject tag: '[3 nouveautés] ' / '[à jour] ' / '' (first report)."""
    if not changes or changes.get("first"):
        return ""
    if changes["count"] == 0:
        return rt(lang, "subj_uptodate") + " "
    return rt(lang, "subj_changes", n=changes["count"]) + " "


def render_changes_html(changes: dict | None, lang: str) -> str:
    """Render the "What's new since your last report" box as HTML.

    Three states: first report (nothing to compare), no changes (up-to-date
    banner), or a per-squad list. Lists are capped (12 squads, 8 items each) to
    keep the email digestible. Returns '' when there is nothing to show."""
    if not changes:
        return ""
    e = html.escape
    head = f'<div class="chg-h">{e(rt(lang, "whatsnew"))}</div>'
    if changes.get("first"):
        return f'<div class="changes-box"><div class="chg-h">{e(rt(lang, "whatsnew"))}</div>' \
               f'<div class="chg-empty">{e(rt(lang, "first_report"))}</div></div>'
    if changes["count"] == 0:
        return f'<div class="changes-box uptodate">{head}' \
               f'<div class="chg-empty">✓ {e(rt(lang, "no_changes"))}</div></div>'
    out = [f'<div class="changes-box">{head}']
    if changes["summary"]:
        out.append(f'<div class="chg-sum">{e(changes["summary"])}</div>')
    for sq in changes["by_squad"][:12]:
        out.append(f'<div class="chg-sq"><span class="chg-sqn">{e(sq["name"])}</span><ul>')
        for it in sq["items"][:8]:
            out.append(f'<li>{e(it)}</li>')
        out.append('</ul></div>')
    out.append('</div>')
    return "".join(out)


def get_baseline(db, scope_key: str) -> dict | None:
    """Load the stored signature for a scope (used as the 'previous' side of a
    diff). scope_key identifies the recipient scope, e.g. 'global', 'tribe:3',
    'sub:12'. Returns None when no baseline exists yet (first report)."""
    from .models import ReportBaseline
    row = db.get(ReportBaseline, scope_key)
    return row.signature if row else None


def set_baseline(db, scope_key: str, signature: dict) -> None:
    """Persist the current signature as the new baseline for a scope (upsert).

    Called after a report is prepared so the next send diffs against this state.
    Does not commit - the caller controls the transaction."""
    from .models import ReportBaseline
    row = db.get(ReportBaseline, scope_key)
    if row is None:
        db.add(ReportBaseline(scope_key=scope_key, signature=signature, updated_at=utcnow()))
    else:
        row.signature = signature
        row.updated_at = utcnow()


def render_html(data: dict, *, standalone: bool = True, changes: dict | None = None) -> str:
    """Render the full weekly report as an HTML document.

    Layout: header → optional "what's new" box → summary KPI cards → attention
    list → upcoming absences → one table per tribe → full per-squad detail blocks.
    A single-squad export is delegated to _render_squad_page (it mirrors the squad
    page rather than the dashboard). standalone wraps the body in a full <html>
    document; otherwise only the report fragment (with inlined CSS) is returned so
    it can be embedded. changes, when given, injects the changelog box."""
    e = html.escape
    lang = data.get("lang", "fr")
    # A single-squad export mirrors the squad page, not the whole dashboard report.
    if data.get("squad_scoped"):
        return _render_squad_page(data, standalone, e, lang, changes)
    s = data["summary"]
    gen = data["generated_at"]
    gen_str = fmt_datetime(gen, lang) if isinstance(gen, datetime) else str(gen)
    gen_str += version_suffix(data, lang)

    parts: list[str] = []
    doc_title = rt(lang, "dashboard_doc" if data.get("doc") == "dashboard" else "report")
    parts.append(f'<div class="hdr"><h1>{e(data["app_name"])} | {e(doc_title)}</h1>')
    parts.append(f'<div class="sub">{e(data["scope_name"])}, {e(rt(lang, "year"))} {data["year"]}, '
                 f'{e(rt(lang, "generated"))} {e(gen_str)}'
                 + ("" if data.get("doc") == "dashboard" or data.get("as_of")
                    else f', {e(rt(lang, "window", n=data["since_days"]))}')
                 + '</div></div>')

    # "What's new since your last report" - right under the header.
    if changes is not None:
        parts.append(render_changes_html(changes, lang))

    # Summary cards
    cards = [
        (rt(lang, "k_squads"), s["squads_total"], "#111827"),
        (rt(lang, "k_progress"), f'{s["avg_progress"]}%', RAG_COLOR["green"]),
        (rt(lang, "k_blocked"), s["blocked"], RAG_COLOR["red"] if s["blocked"] else "#111827"),
        (rt(lang, "k_atrisk"), s["at_risk"], RAG_COLOR["amber"] if s["at_risk"] else "#111827"),
        (rt(lang, "k_stale"), s["stale"], RAG_COLOR["amber"] if s["stale"] else "#111827"),
    ]
    parts.append('<div class="cards">')
    for label, val, color in cards:
        parts.append(f'<div class="kpi"><div class="kpi-val" style="color:{color}">{e(str(val))}</div>'
                     f'<div class="kpi-lbl">{e(label)}</div></div>')
    parts.append('</div>')

    # Attention list
    if data["attention"]:
        parts.append(f'<h2>{e(rt(lang, "attention"))}</h2><ul class="attention">')
        for r in data["attention"][:12]:
            bits = []
            if r["blocked"]:
                bits.append(f'{r["blocked"]} {rt(lang, "blocked_n")}')
            if r["delta"] < 0:
                bits.append(f'{r["delta"]} pt')
            if r["is_stale"]:
                bits.append(rt(lang, "stale"))
            parts.append(f'<li><span class="dot" style="background:{RAG_COLOR["red"]}"></span>'
                         f'<strong>{e(r["name"])}</strong>{_sep(lang)}{e(", ".join(bits))}</li>')
        parts.append('</ul>')

    # Upcoming absences (next 30 days), when the leaves module is enabled.
    if data.get("leaves_upcoming"):
        parts.append(f'<h2>{e(rt(lang, "leaves_upcoming"))}</h2><ul class="attention">')
        for lv in data["leaves_upcoming"][:30]:
            pending = f' <span class="badge">{e(rt(lang, "leaves_pending"))}</span>' if lv["status"] == "pending" else ""
            parts.append(
                f'<li><span class="dot" style="background:{e(lv["type_color"])}"></span>'
                f'<strong>{e(lv["name"])}</strong>{_sep(lang)}{e(leave_type_label(lv["type_label"], lang))}'
                f'{e(" (" + lv["detail"] + ")") if lv.get("detail") else ""} '
                f'<span class="muted">({e(lv["start"])} → {e(lv["end"])}, {lv["days"]:g} {e(rt(lang, "days_short"))})</span>'
                f'{pending}</li>')
        parts.append('</ul>')

    # Per-tribe tables
    for blk in data["tribes"]:
        parts.append(f'<h2>{e(blk["tribe_name"])}</h2>')
        parts.append('<table><thead><tr>'
                     f'<th>{e(rt(lang, "h_squad"))}</th><th>{e(rt(lang, "h_leader"))}</th>'
                     f'<th>{e(rt(lang, "h_status"))}</th>'
                     f'<th>{e(rt(lang, "h_progress_long"))}</th>'
                     f'<th>{e(rt(lang, "h_blocked"))}</th>'
                     f'<th>{e(rt(lang, "h_atrisk"))}</th>'
                     '</tr></thead><tbody>')
        for r in blk["squads"]:
            # Who leads it, as on the squad page: leader, then co-leaders and contributors.
            stale_badge = f' <span class="badge">{e(rt(lang, "stale"))}</span>' if r["is_stale"] else ""
            parts.append(
                f'<tr><td><strong>{e(r["name"])}</strong>{stale_badge}</td>'
                f'<td>{e(r["leader"])}</td>'
                f'<td><span class="pill" style="background:{RAG_COLOR[r["status_rag"]]}">'
                f'{e(_status_label(r["status"], lang))}</span></td>'
                f'<td>{_bar(r["annual_pct"], r["status_rag"])}</td>'
                f'<td>{r["blocked"] or ""}</td><td>{r["at_risk"] or ""}</td></tr>'
            )
        parts.append('</tbody></table>')

    # --- Full detail per squad: roadmap/milestones by quarter.
    all_squads = [r for blk in data["tribes"] for r in blk["squads"]]
    if any(r.get("detail") for r in all_squads):
        parts.append(f'<h2 class="detail-h">{e(rt(lang, "detail_title"))}</h2>')
    for r in all_squads:
        if r.get("detail"):
            parts.extend(_squad_detail_parts(r, lang, e))

    body = "\n".join(parts)
    if not standalone:
        return f'<div class="tc-report">{_CSS}{_TIMELINE_CSS}{body}</div>'
    return (
        f'<!doctype html><html lang="{e(lang)}"><head><meta charset="utf-8">'
        f'<title>{e(data["app_name"])} | {e(rt(lang, "dashboard_doc" if data.get("doc") == "dashboard" else "report"))}</title>'
        f'{_CSS}{_TIMELINE_CSS}</head>'
        f'<body style="min-width:{_page_min_width(data)}px">'
        f'<div class="tc-report">{body}</div></body></html>'
    )


def render_roadmap_html(data: dict, *, standalone: bool = True) -> str:
    """Roadmap matrix web page: quarters in columns, squads (themes) in rows,
    milestone titles in the cells, colour-coded by status."""
    e = html.escape
    lang = data.get("lang", "fr")
    year = data["year"]
    gen = data["generated_at"]
    gen_str = fmt_datetime(gen, lang) if isinstance(gen, datetime) else str(gen)
    gen_str += version_suffix(data, lang)
    squads = [row for blk in data["tribes"] for row in blk["squads"]]

    parts: list[str] = []
    parts.append(f'<div class="hdr"><h1>{e(data["app_name"])} | {e(rt(lang, "roadmap_report"))}</h1>')
    parts.append(f'<div class="sub">{e(data["scope_name"])}, {e(rt(lang, "year"))} {year}, '
                 f'{e(rt(lang, "generated"))} {e(gen_str)}</div></div>')

    # EA/GA legend (status is no longer colour-coded in the roadmap view)
    parts.append('<div class="rm-legend">')
    parts.append(f'<span><b class="rm-ea">EA</b> {e(rt(lang, "stage_ea"))}</span>')
    parts.append(f'<span><b class="rm-ga">GA</b> {e(rt(lang, "stage_ga"))}</span>')
    parts.append(f'<span class="rm-tech">{_GEAR_HTML} {e(nature_label("tech", lang))}</span>')
    parts.append('</div>')

    months = _MONTHS[lang]
    parts.append('<table class="rm"><thead>')
    parts.append('<tr><th class="rm-corner" rowspan="2"></th>')
    for q in (1, 2, 3, 4):
        parts.append(f'<th class="rm-q" colspan="3">Q{q} {year}</th>')
    parts.append('</tr><tr>')
    for mi in range(12):
        parts.append(f'<th class="rm-m">{e(months[mi])}</th>')
    parts.append('</tr></thead><tbody>')
    for sq in squads:
        parts.append(f'<tr><th class="rm-row">{e(sq["name"])}</th>')
        qmap = {qd["q"]: qd["items"] for qd in (sq.get("detail") or {}).get("quarters", [])}
        for q in (1, 2, 3, 4):
            items = qmap.get(q, [])
            parts.append('<td colspan="3"><div class="rm-card">' if items else '<td colspan="3">')
            for theme, group in group_by_initiative(items):
                if theme:
                    parts.append(f'<div class="rm-theme">{e(theme)}</div>')
                for it in group:
                    stage = it.get("stage")
                    st_html = ""
                    if stage:
                        cls = "rm-ea" if stage == "EA" else "rm-ga"
                        st_html = f' (<span class="{cls}">{e(stage)}</span>)'
                    parts.append(_rm_jalon_html(it, st_html, lang))
            parts.append('</div></td>' if items else '</td>')
        parts.append('</tr>')
    parts.append('</tbody></table>')

    body = "\n".join(parts)
    if not standalone:
        return f'<div class="tc-report">{_CSS}{body}</div>'
    return (
        f'<!doctype html><html lang="{e(lang)}"><head><meta charset="utf-8">'
        f'<title>{e(data["app_name"])} | {e(rt(lang, "roadmap_report"))}</title>'
        f'{_CSS}</head><body><div class="tc-report">{body}</div></body></html>'
    )


_CSS = """<style>
.tc-report{font-family:-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;color:#111827;
  max-width:980px;margin:0 auto;padding:24px;line-height:1.45;background:#fff}
.tc-report h1{font-size:22px;margin:0 0 4px}
.tc-report h2{font-size:16px;margin:26px 0 10px;border-bottom:2px solid #e5e7eb;padding-bottom:4px}
.tc-report .sub{color:#6b7280;font-size:13px}
.tc-report .cards{display:flex;flex-wrap:wrap;gap:10px;margin-top:16px}
.tc-report .kpi{flex:1;min-width:120px;border:1px solid #e5e7eb;border-radius:10px;padding:12px 14px;background:#f9fafb}
.tc-report .kpi-val{font-size:24px;font-weight:700}
.tc-report .kpi-lbl{font-size:12px;color:#6b7280;margin-top:2px}
.tc-report table{width:100%;border-collapse:collapse;font-size:13px}
.tc-report th{text-align:left;background:#f3f4f6;padding:7px 9px;border-bottom:2px solid #e5e7eb;font-size:12px;color:#374151}
.tc-report td{padding:7px 9px;border-bottom:1px solid #eef0f3;vertical-align:top}
.tc-report .pill{color:#fff;border-radius:999px;padding:2px 9px;font-size:11px;white-space:nowrap}
.tc-report .bar{position:relative;background:#eef0f3;border-radius:6px;height:16px;width:120px;overflow:hidden}
.tc-report .bar-fill{position:absolute;left:0;top:0;bottom:0;border-radius:6px}
.tc-report .bar-label{position:relative;font-size:11px;padding-left:6px;line-height:16px;color:#111827}
.tc-report .changes{color:#374151;font-size:12px}
.tc-report .changes-box{border:1px solid #dbe4ff;background:#f5f8ff;border-radius:10px;padding:12px 16px;margin:16px 0}
.tc-report .changes-box.uptodate{border-color:#d1fae5;background:#f0fdf6;border-left-color:#059669}
.tc-report .chg-h{font-size:13px;font-weight:700;color:#1E2761;text-transform:uppercase;letter-spacing:.03em;margin-bottom:6px}
.tc-report .chg-sum{font-size:14px;font-weight:600;color:#111827;margin-bottom:8px}
.tc-report .chg-empty{font-size:13px;color:#4b5563}
.tc-report .chg-sq{margin:6px 0}
.tc-report .chg-sqn{font-weight:700;font-size:13px;color:#175CD3}
.tc-report .chg-sq ul{margin:2px 0 0;padding-left:18px}
.tc-report .chg-sq li{font-size:12.5px;padding:1px 0}
.tc-report .note{color:#4b5563}
.tc-report .muted{color:#9ca3af}
.tc-report .badge{background:#fef3c7;color:#92400e;border-radius:4px;padding:1px 5px;font-size:10px}
.tc-report ul.attention{list-style:none;padding:0;margin:0}
.tc-report ul.attention li{padding:5px 0;font-size:13px}
.tc-report .dot{display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:8px}
.tc-report h2.detail-h{margin-top:30px}
.tc-report .sq-detail{border:1px solid #e5e7eb;border-radius:10px;padding:12px 14px;margin:12px 0;background:#fff;break-inside:avoid}
.tc-report .sq-detail h3{margin:0 0 6px;font-size:15px}
.tc-report .d-sub{font-size:12px;font-weight:700;color:#374151;margin:10px 0 4px;text-transform:uppercase;letter-spacing:.03em}
.tc-report ul.d-obj{list-style:none;padding:0;margin:0}
.tc-report ul.d-obj li{padding:3px 0;font-size:13px}
.tc-report .rm-legend{display:flex;gap:16px;margin:14px 0 8px;font-size:12px;color:#374151}
.tc-report table.rm{table-layout:fixed;border-collapse:separate;border-spacing:3px}
.tc-report table.rm th.rm-q{background:#304957;color:#fff;text-align:center;font-size:15px;padding:7px}
.tc-report table.rm th.rm-m{background:#97A3AA;color:#fff;text-align:center;font-size:11px;font-weight:500;padding:3px}
.tc-report table.rm th.rm-corner{background:transparent;border:none}
.tc-report table.rm th.rm-row{background:#304957;color:#fff;text-align:center;width:58px;vertical-align:middle;font-size:12.5px;writing-mode:vertical-rl;transform:rotate(180deg);padding:7px 4px}
.tc-report table.rm td{vertical-align:top;padding:0}
.tc-report .rm-card{background:#F2F2F2;border-radius:8px;padding:8px 10px;height:100%;box-sizing:border-box}
.tc-report .rm-theme{font-size:13px;font-weight:800;color:#002060;margin:6px 0 1px;line-height:1.3}
.tc-report .rm-theme:first-child{margin-top:0}
.tc-report .rm-j{font-size:12.5px;padding:1px 0 1px 10px;line-height:1.32;color:#002060}
.tc-report .rm-legend b.rm-ea,.tc-report .rm-j .rm-ea{color:#FFC000;font-weight:800}
.tc-report .rm-legend b.rm-ga,.tc-report .rm-j .rm-ga{color:#00B050;font-weight:800}
.tc-report .late{color:#B42318;font-weight:700;font-size:12px}
.tc-report h3{font-size:14px;margin:16px 0 6px}
.tc-report .rm-j.rm-tech{color:#475467}
.tc-report .rm-j .rm-nat{font-size:11px;color:#667085}
.tc-report .rm-wait{display:block;font-size:11px;color:#667085;padding-left:10px}
.tc-report .rm-wait.late{color:#B42318;font-weight:600}
</style>"""


def build_initiative_list(db: Session, scope_tribe: int | None, year: int, lang: str = "fr") -> dict:
    """The initiatives in scope: tag, title, description, the squads of their
    jalons, how many jalons and their progress (docs/41)."""
    from .models import Initiative, RoadmapItem, Tribe
    from sqlalchemy.orm import selectinload as _sl
    tribes = {t.id: t.name for t in db.scalars(select(Tribe)).all()}
    q = (select(Initiative).where(Initiative.year == year)
         .options(_sl(Initiative.jalons).selectinload(RoadmapItem.squad))
         .order_by(Initiative.display_order, Initiative.tag))
    if scope_tribe is not None:
        q = q.where(Initiative.tribe_id == scope_tribe)
    items = [{"id": i.id, "tag": i.tag, "title": i.title, "description": i.description or "",
              "squads": sorted({j.squad.name for j in i.jalons}),
              "jalons": len(i.jalons), "progress": st.rollup_progress(i.jalons),
              # docs/42: how many of them are functional, technical, still to qualify.
              "func": sum(1 for j in i.jalons if j.nature == "func"),
              "tech": sum(1 for j in i.jalons if j.nature == "tech"),
              "unqualified": sum(1 for j in i.jalons if j.nature not in ("func", "tech"))}
             for i in db.scalars(q).all()]
    scope_name = tribes.get(scope_tribe) if scope_tribe is not None else rt(_lang(lang), "all_tribes")
    return {"year": year, "scope_name": scope_name or "-", "items": items}


def render_initiatives_html(data: dict, *, lang: str = "fr", standalone: bool = True) -> str:
    """Render the initiatives list (tag / title / squads / jalons / progress) as HTML."""
    e = html.escape
    lang = _lang(lang)
    T = _INIT_T[lang]
    parts = [f'<div class="hdr"><h1>{e(T["title"])} | {e(data["scope_name"])}</h1>',
             f'<div class="sub">{e(T["year"])} {data["year"]}</div></div>']
    if not data["items"]:
        parts.append(f'<div class="muted small">{e(T["none"])}</div>')
    else:
        parts.append('<table><thead><tr>'
                     f'<th>{e(T["h_tag"])}</th><th>{e(T["h_init"])}</th>'
                     f'<th>{e(T["h_squad"])}</th><th>{e(T["h_jalons"])}</th>'
                     f'<th>{e(T["h_natures"])}</th>'
                     f'<th>{e(T["h_progress"])}</th></tr></thead><tbody>')
        for it in data["items"]:
            desc = f'<div class="muted small">{e(it["description"])}</div>' if it.get("description") else ""
            parts.append(f'<tr><td><strong>{e(it["tag"])}</strong></td>'
                         f'<td>{e(it["title"])}{desc}</td>'
                         f'<td>{e(", ".join(it["squads"]) or "-")}</td>'
                         f'<td>{it["jalons"]}</td>'
                         f'<td>{e(natures_text(it, lang))}</td>'
                         f'<td>{it["progress"]} %</td></tr>')
        parts.append('</tbody></table>')
    body = "\n".join(parts)
    if not standalone:
        return f'<div class="tc-report">{_CSS}{body}</div>'
    return (f'<!doctype html><html lang="{e(lang)}"><head><meta charset="utf-8">'
            f'<title>{e(T["title"])}</title>{_CSS}</head>'
            f'<body><div class="tc-report">{body}</div></body></html>')


# ----- Automatic weekly send ------------------------------------------------------

def _iso_week_key(dt: datetime) -> str:
    """ISO week identifier 'YYYY-Www' used to make the weekly send idempotent."""
    y, w, _ = dt.isocalendar()
    return f"{y}-W{w:02d}"


def _squad_leader_emails(squad: Squad) -> list[str]:
    """The squad's named leader and co-leaders, active, with an email."""
    people = ([squad.leader] if squad.leader else []) + list(squad.co_leaders)
    return list(dict.fromkeys(u.email.strip() for u in people
                              if u is not None and (u.email or "").strip() and u.status == "active"))


def _file_slug(name: str) -> str:
    """A file-name-safe version of a squad or tribe name (accents flattened)."""
    import re as _re
    import unicodedata as _ud
    flat = _ud.normalize("NFKD", name or "").encode("ascii", "ignore").decode()
    return _re.sub(r"[^A-Za-z0-9]+", "_", flat).strip("_") or "squad"


def _file_base(lang: str, scope_label: str, day: str) -> str:
    """Attachment name without extension: what it is, for whom, of when
    ("Rapport_hebdomadaire_Squad_A_2026-09-26")."""
    return f"{_file_slug(rt(lang, 'report'))}_{_file_slug(scope_label)}_{day}"


_PPTX_MIME = ("application", "vnd.openxmlformats-officedocument.presentationml.presentation")


def report_mail(db: Session, smtp: dict, to: str, subject: str, data: dict, *, why: str,
                file_base: str, changes: dict | None = None, pptx: bytes = b"",
                cc: list[str] | None = None, notice_html: str = "", week: int | None = None,
                attach_pptx: bool = True, decks: list[tuple[str, bytes]] | None = None,
                sections: list[str] | None = None) -> bool:
    """Send one report mail: a summary every mail client renders, the full HTML
    document attached (it needs a browser), the PPTX next to it. ``decks`` (file
    name, bytes) replaces that single PPTX by the documents a schedule chose."""
    from .mail import send_email
    from .mailbody import app_link, footer, render_email
    lang = data.get("lang", "fr")
    rows = [r for blk in data.get("tribes") or [] for r in blk.get("squads") or []]
    path = f"/squads/{rows[0]['squad_id']}" if data.get("squad_scoped") and rows else "/"
    has_pptx = bool(decks) if decks is not None else (bool(pptx) and attach_pptx)
    link = app_link(db, path)
    body = render_email(data, changes=changes, notice_html=notice_html, link=link,
                        footer=footer(lang, why), has_pptx=has_pptx, week=week, sections=sections)
    atts = []
    if not link:
        atts.append((f"{file_base}.html", render_html(data, standalone=True, changes=changes).encode("utf-8"),
                     "text", "html"))
    if decks is not None:
        atts += [(name, blob, *_PPTX_MIME) for name, blob in decks]
    elif has_pptx:
        atts.append((f"{file_base}.pptx", pptx, *_PPTX_MIME))
    return send_email(smtp, to, subject, body, attachment=atts, html=True, cc=cc, lang=lang)


def _studio_deck(db: Session, data: dict) -> bytes:
    """The deck a mail attaches: the one its scope's template draws (docs/35)."""
    from .exportstore import render_report
    return render_report(db, data)


def local_now(now: datetime) -> datetime:
    """The scheduler's clock: Paris time, the one the settings screens show.
    (Comparing the chosen hour with UTC sent "8 h" at 10 h in summer.)"""
    from .reportcommon import _paris
    return _paris(now if now.tzinfo else now.replace(tzinfo=timezone.utc))


def send_squad_docs_to_leaders(db: Session, squads: list, now: datetime | None = None,
                               since: int = 7) -> dict:
    """Send each squad's own document (and nothing else) to its leaders, now.

    Behind the "send to the squad leaders" button: one mail per squad, To its
    leader and co-leaders. Returns {"sent": n, "skipped": [squads without a leader
    email], "failed": [squads whose mail the server refused], "smtp": bool}.
    Touches no baseline: it is not a scheduled send.
    """
    from .smtpconfig import get_smtp
    now = now or utcnow()
    smtp = get_smtp(db)
    if not smtp.get("enabled"):
        return {"sent": 0, "skipped": [], "failed": [], "smtp": False}
    pptxtpl.use(pptxtpl.get(db))
    year = reference_year(db)
    lang = _lang(get_general(db).get("default_lang"))
    local = local_now(now)
    week = local.isocalendar()[1]
    sent, skipped, failed = 0, [], []
    for squad in squads:
        to = _squad_leader_emails(squad)
        if not to:
            skipped.append(squad.name)
            continue
        data = build_report_data(db, None, year, since, now, squad_id=squad.id, lang=lang)
        try:
            pptx_bytes = _studio_deck(db, data)
        except Exception:
            pptx_bytes = b""
        if report_mail(db, smtp, ", ".join(to), rt(lang, "subject", scope=squad.name, w=week), data,
                       why="leaders", file_base=_file_base(lang, squad.name, local.date().isoformat()),
                       pptx=pptx_bytes, week=week):
            sent += 1
        else:
            failed.append(squad.name)
    return {"sent": sent, "skipped": skipped, "failed": failed, "smtp": True}


def send_due_weekly_reports(db: Session, now: datetime | None = None) -> int:
    """Send every diffusion that is due (reportconfig), the Direction's and the
    tribes'. Returns the number of emails sent.

    Each diffusion is idempotent within a day (its own last_sent_day). Safe to
    call repeatedly from the scheduler.
    """
    from .reportconfig import ensure_diffusions, list_diffusions
    from .smtpconfig import get_smtp
    from .modulesconfig import get_modules, is_active

    now = now or utcnow()
    mods = get_modules(db)
    on = {"report": is_active(mods, "review", "weekly_report"), "cs": is_active(mods, "customer_success")}
    if not any(on.values()):
        return 0
    smtp = get_smtp(db)
    if not smtp.get("enabled"):
        return 0
    if ensure_diffusions(db):
        db.commit()
    pptxtpl.use(pptxtpl.get(db))
    sent = 0
    for cfg in list_diffusions(db):
        if cfg["tribe_id"] is not None and db.get(Tribe, cfg["tribe_id"]) is None:
            continue
        if not on.get(cfg.get("content") or "report"):
            continue
        # One diffusion that fails (a document that does not render, a bad
        # address) must not stop the ones after it, nor the other hourly jobs.
        try:
            sent += _send_schedule(db, smtp, cfg, now)
        except Exception:
            import logging
            logging.getLogger("trt.report").exception("scheduled report diffusion %s failed", cfg.get("id"))
            db.rollback()
    return sent


# The file name of each kind of document a scheduled mail carries.
DOC_FILE = {
    "fr": {"weekly": "Rapport_hebdomadaire", "dashboard": "Tableau_de_bord", "roadmap": "Roadmap",
           "dependencies": "Dependances"},
    "en": {"weekly": "Weekly_report", "dashboard": "Dashboard", "roadmap": "Roadmap",
           "dependencies": "Dependencies"},
}


class _Sender:
    """Builds each document once and sends the mails of a plan (app/mailplan.py)."""

    def __init__(self, db: Session, smtp: dict, cfg: dict, now: datetime):
        self.db, self.smtp, self.cfg, self.now = db, smtp, cfg, now
        self.local = local_now(now)
        self.week = self.local.isocalendar()[1]
        self.today = self.local.date().isoformat()
        self.year = reference_year(db)
        self.lang = _lang(get_general(db).get("default_lang"))
        self.docs: dict[str, dict] = {}

    def deck(self, kind: str, mail: dict, data: dict) -> bytes:
        """One PowerPoint a mail carries, through its scope's template."""
        from .exportstore import chain_for, render, render_report
        if kind == "weekly":
            return _studio_deck(self.db, data)
        if kind == "dashboard":
            return render_report(self.db, {**data, "doc": "dashboard"}, "dashboard")
        if kind == "roadmap":
            return render_report(self.db, data, "roadmap")
        tribe = mail["tribe_id"]
        dd = build_dependencies_data(self.db, tribe, self.year,
                                     squad_ids=[mail["squad_id"]] if mail["squad_id"] else None, lang=self.lang)
        blob, _n, _m = render(self.db, None, "dependencies", {"dependencies": lambda: dd},
                              chain=chain_for(self.db, tribe_id=tribe, squad_id=mail["squad_id"]),
                              lang=self.lang, scope_name=mail["label"], year=self.year)
        return blob

    def doc(self, mail: dict, *, with_pptx: bool = True) -> dict:
        """The document of a mail: data, "what's new" against its baseline, and the
        PowerPoints its kind of mail carries (``mail["docs"]``)."""
        key = mail["key"]
        if key not in self.docs and mail["kind"] == "cs":
            from .csrecap import build
            self.docs[key] = {"data": {"lang": self.lang}, "decks": [], "file": "", "cs": True,
                              **build(self.db, self.cfg, mail, self.lang, self.now, get_baseline(self.db, key))}
        if key not in self.docs:
            scope = mail["tribe_id"] if mail["kind"] == "tribe" else None
            data = build_report_data(self.db, scope, self.year, self.cfg.get("since_days", 7), self.now,
                                     lang=self.lang, squad_id=mail["squad_id"])
            sig = report_signature(data)
            changes = diff_report(get_baseline(self.db, key), sig, self.lang)
            decks = []
            for kind in (mail.get("docs") or []) if with_pptx else []:
                try:
                    blob = self.deck(kind, mail, data)
                except Exception:
                    blob = b""
                if blob:
                    decks.append((f"{DOC_FILE[self.lang][kind]}_{_file_slug(mail['label'])}_{self.today}.pptx", blob))
            self.docs[key] = {"data": data, "sig": sig, "changes": changes, "decks": decks,
                              "subject": subject_prefix(changes, self.lang)
                              + rt(self.lang, "subject", scope=mail["label"], w=self.week),
                              "file": _file_base(self.lang, mail["label"], self.today)}
        return self.docs[key]

    def send(self, mail: dict, *, why: str = "tribe", to: list[str] | None = None,
             subject_suffix: str = "") -> bool:
        d = self.doc(mail)
        if to is None:
            to = [r["email"] for r in mail["recipients"] if r["role"] == "to"]
            cc = [r["email"] for r in mail["recipients"] if r["role"] == "cc"]
        else:
            cc = []
        if not to:
            return False
        if d.get("cs"):
            from .mail import send_email
            return send_email(self.smtp, ", ".join(to), d["subject"] + subject_suffix, d["html"], html=True,
                              cc=cc, lang=self.lang)
        # The squads still not updated after this cycle's reminder come first.
        from .reportreminder import late_note
        note = late_note(self.db, self.cfg, mail, self.now, self.lang) if why != "test" else ""
        return report_mail(self.db, self.smtp, ", ".join(to), d["subject"] + subject_suffix, d["data"],
                           why=why, file_base=d["file"], changes=d["changes"], cc=cc, notice_html=note,
                           week=self.week, decks=d["decks"], sections=mail.get("body"))


HISTORY_KEEP = 100


def log_send(db: Session, diffusion_id: int | None, trigger: str, *, sent: int = 0, attempted: int = 0,
             recipients: int = 0, failed: list[str] | None = None, missing: list[str] | None = None,
             error: str | None = None, at: datetime | None = None) -> None:
    """One line of a diffusion's history (models.ReportSend), the oldest beyond
    HISTORY_KEEP dropped. A draft never saved (no id) has no history."""
    from sqlalchemy import delete
    from .models import ReportSend
    if not diffusion_id:
        return
    trouble = bool(failed) or bool(attempted and not sent)
    db.add(ReportSend(diffusion_id=int(diffusion_id), at=at or utcnow(), trigger=trigger, sent=sent,
                      attempted=attempted, recipients=recipients, failed=failed or None,
                      missing=missing or None, error=(error or None) if trouble else None))
    db.flush()
    old = db.scalars(select(ReportSend.id).where(ReportSend.diffusion_id == int(diffusion_id))
                     .order_by(ReportSend.at.desc(), ReportSend.id.desc()).offset(HISTORY_KEEP)).all()
    if old:
        db.execute(delete(ReportSend).where(ReportSend.id.in_(old)))


def history(db: Session, diffusion_id: int, limit: int = 30) -> list[dict]:
    """The latest sends of a diffusion, newest first."""
    from .models import ReportSend
    rows = db.scalars(select(ReportSend).where(ReportSend.diffusion_id == int(diffusion_id))
                      .order_by(ReportSend.at.desc(), ReportSend.id.desc()).limit(limit)).all()
    return [{"at": _aware(r.at).isoformat(), "trigger": r.trigger, "sent": r.sent, "attempted": r.attempted,
             "recipients": r.recipients, "failed": r.failed or [], "missing": r.missing or [],
             "error": r.error} for r in rows]


def last_sends(db: Session) -> dict[int, dict]:
    """The latest send of every diffusion, by diffusion id (the cards)."""
    from .models import ReportSend
    out: dict[int, dict] = {}
    for r in db.scalars(select(ReportSend).order_by(ReportSend.at.desc(), ReportSend.id.desc())).all():
        if r.diffusion_id not in out:
            out[r.diffusion_id] = {"at": _aware(r.at).isoformat(), "trigger": r.trigger, "sent": r.sent,
                                   "attempted": r.attempted, "failed": r.failed or []}
    return out


def next_send(cfg: dict, now: datetime | None = None) -> datetime | None:
    """When the scheduler will next send this diffusion (Paris time), None when
    it is paused. Today counts while it has not gone out yet: past its hour, it
    leaves at the next tick."""
    from datetime import timedelta
    if not cfg.get("enabled"):
        return None
    local = local_now(now or utcnow())
    days = set(cfg.get("weekdays") or [0])
    for i in range(8):
        d = local + timedelta(days=i)
        if d.weekday() not in days:
            continue
        if i == 0 and cfg.get("last_sent_day") == d.date().isoformat():
            continue
        return d.replace(hour=int(cfg.get("hour", 8)), minute=int(cfg.get("minute") or 0),
                         second=0, microsecond=0)
    return None


def _addresses(mails: list[dict]) -> int:
    return len({r["email"].lower() for m in mails for r in m["recipients"]})


def _send_schedule(db: Session, smtp: dict, cfg: dict, now: datetime) -> int:
    """One diffusion, when due.

    Each mail of the plan is its own document with its own "what's new" baseline:
    with "only when there is something new", a squad that did not move sends
    nothing while the others go out. The day, the weekday and the hour are Paris
    time. A baseline moves only for a mail that was delivered (or skipped on
    purpose): a mail the server refused keeps its "what's new" for the next try.
    When a mail is refused the day is not closed: the keys of the mails already
    delivered are kept (``retry_done``) and the next tries, once an hour, send
    only the others. The history notes a failure where nothing left once a day.
    """
    from .mail import last_error
    from .mailplan import plan_for
    from .models import ReportSend
    from .reportconfig import mark_diffusion

    if not cfg.get("enabled"):
        return 0
    local = local_now(now)
    due = local.replace(hour=int(cfg["hour"]), minute=int(cfg.get("minute") or 0), second=0, microsecond=0)
    if local.weekday() not in cfg["weekdays"] or local < due:
        return 0
    today = local.date().isoformat()
    if cfg.get("last_sent_day") == today:
        return 0
    retrying = cfg.get("retry_day") == today
    # The mail server refused a mail earlier today: try again once an hour,
    # not at every 5 minutes tick.
    if local.minute >= 5 and local >= due + timedelta(minutes=5):
        if retrying:
            return 0
        failed_today = db.scalars(
            select(ReportSend).where(ReportSend.diffusion_id == cfg["id"], ReportSend.trigger == "schedule",
                                     ReportSend.sent == 0, ReportSend.attempted > 0)
            .order_by(ReportSend.at.desc()).limit(1)).first()
        if failed_today and local_now(_aware(failed_today.at)).date().isoformat() == today:
            return 0
    done = set(cfg.get("retry_done") or []) if retrying else set()
    sender = _Sender(db, smtp, cfg, now)
    only_changes = bool(cfg.get("only_when_changes"))
    why = "schedule" if cfg.get("tribe_id") is None else "tribe"
    sent = attempted = 0
    failed: list[str] = []
    out: list[dict] = []
    baselines: list[tuple[str, dict]] = []
    mails = [m for m in plan_for(db, cfg) if m["key"] not in done]
    for mail in mails:
        d = sender.doc(mail)
        c = d["changes"]
        ok = True
        if c.get("first") or not (only_changes and c["count"] == 0):
            if any(r["role"] == "to" for r in mail["recipients"]):
                attempted += 1
                if sender.send(mail, why=why):
                    sent += 1
                    out.append(mail)
                else:
                    failed.append(mail["label"])
                    ok = False
        if ok:
            baselines.append((mail["key"], d["sig"]))
    missing = list(dict.fromkeys(x["name"] for m in mails for x in m["missing"]))
    if failed:
        import logging
        logging.getLogger("trt.report").warning(
            "scheduled report diffusion %s: %d of %d mail(s) refused, retrying the refused ones within the hour",
            cfg.get("id"), len(failed), attempted)
        if not mark_diffusion(db, cfg["id"], retry_day=today,
                              retry_done=sorted(done | {k for k, _ in baselines})):
            db.rollback()  # deleted meanwhile: nothing to keep
            return 0
        for key, sig in baselines:
            set_baseline(db, key, sig)
        if cfg.get("content") == "cs" and sent:
            from .csrecap import mark_tribe
            mark_tribe(db, cfg["tribe_id"], now)
        log_it = True
        if not sent:
            # Nothing left: noted once a day, not at every try.
            last = db.scalars(select(ReportSend).where(ReportSend.diffusion_id == cfg["id"])
                              .order_by(ReportSend.at.desc(), ReportSend.id.desc()).limit(1)).first()
            log_it = last is None or last.trigger != "schedule" or bool(last.sent) or \
                local_now(_aware(last.at)).date().isoformat() != today
        if log_it:
            log_send(db, cfg["id"], "schedule", sent=sent, attempted=attempted, recipients=_addresses(out),
                     failed=failed, missing=missing, error=last_error(), at=now)
        db.commit()
        return sent
    if not mark_diffusion(db, cfg["id"], last_sent_day=today, retry_day="", retry_done=[]):
        db.rollback()  # deleted meanwhile: nothing to keep
        return 0
    for key, sig in baselines:
        set_baseline(db, key, sig)
    if cfg.get("content") == "cs" and sent:
        from .csrecap import mark_tribe
        mark_tribe(db, cfg["tribe_id"], now)
    log_send(db, cfg["id"], "schedule", sent=sent, attempted=attempted, recipients=_addresses(out),
             failed=failed, missing=missing, error=None, at=now)
    db.commit()
    return sent


def send_plan_now(db: Session, cfg: dict, now: datetime | None = None) -> dict:
    """Send a diffusion's mails now, out of its calendar. Always sends, and moves
    no baseline: it is not the scheduled send. Returns {"sent", "failed":
    [labels], "missing": [names], "smtp", "error"}, and notes it in the history."""
    from .mail import last_error
    from .mailplan import plan_for
    from .smtpconfig import get_smtp
    smtp = get_smtp(db)
    if not smtp.get("enabled"):
        return {"sent": 0, "failed": [], "missing": [], "smtp": False}
    pptxtpl.use(pptxtpl.get(db))
    sender = _Sender(db, smtp, cfg, now or utcnow())
    why = "schedule" if cfg.get("tribe_id") is None else "tribe"
    sent = attempted = 0
    failed: list[str] = []
    missing: list[str] = []
    out: list[dict] = []
    for mail in plan_for(db, cfg):
        missing += [m["name"] for m in mail["missing"] if m["name"] not in missing]
        if not mail["recipients"]:
            continue
        attempted += 1
        if sender.send(mail, why=why):
            sent += 1
            out.append(mail)
        else:
            failed.append(mail["label"])
    error = last_error() if failed else None
    log_send(db, cfg.get("id"), "now", sent=sent, attempted=attempted, recipients=_addresses(out),
             failed=failed, missing=missing, error=error, at=now)
    return {"sent": sent, "failed": failed, "missing": missing, "smtp": True, "error": error}


def _pick(mails: list[dict], key: str | None) -> dict | None:
    """The mail ``key`` names, else the first one."""
    return next((m for m in mails if m["key"] == key), mails[0] if mails else None)


def plan_preview(db: Session, cfg: dict, key: str | None = None) -> dict | None:
    """One mail of a diffusion (``key``, else its first), as it will look: its
    subject, recipients and HTML body. None when it sends nothing."""
    from .mailbody import app_link, footer, render_email
    from .mailplan import plan_for
    mail = _pick(plan_for(db, cfg), key)
    if mail is None:
        return None
    sender = _Sender(db, {}, cfg, utcnow())
    d = sender.doc(mail, with_pptx=False)
    if d.get("cs"):
        return {"key": mail["key"], "subject": d["subject"], "label": mail["label"], "html": d["html"], "docs": [],
                "to": [r["email"] for r in mail["recipients"] if r["role"] == "to"],
                "cc": [r["email"] for r in mail["recipients"] if r["role"] == "cc"]}
    rows = [r for blk in d["data"].get("tribes") or [] for r in blk.get("squads") or []]
    path = f"/squads/{rows[0]['squad_id']}" if d["data"].get("squad_scoped") and rows else "/"
    html = render_email(d["data"], changes=d["changes"], link=app_link(db, path),
                        footer=footer(sender.lang, "schedule" if cfg.get("tribe_id") is None else "tribe"),
                        has_pptx=bool(mail.get("docs")), week=sender.week, sections=mail.get("body"))
    return {"key": mail["key"], "subject": d["subject"], "label": mail["label"], "html": html,
            "docs": mail.get("docs") or [],
            "to": [r["email"] for r in mail["recipients"] if r["role"] == "to"],
            "cc": [r["email"] for r in mail["recipients"] if r["role"] == "cc"]}


def plan_test(db: Session, cfg: dict, to: str, key: str | None = None) -> dict:
    """One mail of a diffusion (``key``, else its first), to one address, now."""
    from .mailplan import plan_for
    from .smtpconfig import get_smtp
    smtp = get_smtp(db)
    if not smtp.get("enabled"):
        return {"ok": False, "smtp": False}
    mail = _pick(plan_for(db, cfg), key)
    if mail is None:
        return {"ok": False, "smtp": True, "empty": True}
    pptxtpl.use(pptxtpl.get(db))
    sender = _Sender(db, smtp, cfg, utcnow())
    ok = sender.send(mail, why="test", to=[to], subject_suffix=" (test)")
    log_send(db, cfg.get("id"), "test", sent=int(ok), attempted=1, recipients=int(ok),
             failed=[] if ok else [mail["label"]])
    return {"ok": ok, "smtp": True, "label": mail["label"], "to": to}


def _waits(r) -> list[dict]:
    """The jalons ``r`` waits on (docs/42), short, with ``late`` when one does not
    hold. Feeds the roadmap screen, its export and the squad's frise."""
    from .jalondeps import dep_late
    out = []
    for d in getattr(r, "deps", None) or []:
        j = d.jalon if d.kind == "jalon" else None
        if j is None:
            continue
        out.append({"id": j.id, "title": j.title, "squad": j.squad.name if j.squad is not None else "",
                    "year": j.year, "quarter": j.quarter, "month": j.month, "status": j.status,
                    "nature": j.nature, "late": r.status != "done" and dep_late(r, j)})
    return out


def build_dependencies_data(db: Session, scope_tribe: int | None, year: int | None = None,
                            squad_ids: list[int] | None = None, viewer=None,
                            lang: str | None = None, mode: str = "all") -> dict:
    """Collect the jalons that carry a dependency, grouped by the entity they wait
    on. mode='all' (what the export menu asks for) keeps every dependency;
    mode='cross_tribe' keeps only those pointing outside the source squad's tribe.

    Le document partait en ``cross_tribe``, et une installation d'une seule tribu
    n'a par construction aucune dependance inter-tribu: l'export s'ouvrait donc sur
    « Aucune dependance » alors que les jalons en portaient. Un document qui dit
    « aucune » est pire qu'un document vide, il repond a la question.
    """
    from .models import RoadmapItem  # noqa: F401  (ensures mapper import)
    now = utcnow()
    cfg = get_general(db)
    year = year or reference_year(db)
    lang = _lang(lang or cfg.get("default_lang"))
    cross_only = mode != "all"

    tribes = {t.id: t for t in db.scalars(select(Tribe)).all()}
    all_squads = {s.id: s for s in db.scalars(select(Squad)).all()}

    q = select(Squad).order_by(Squad.display_order, Squad.id).options(selectinload(Squad.roadmap_items))
    id_filter = set(squad_ids) if squad_ids else None
    groups: dict = {}
    chains: dict = {}
    total = 0
    from .jalondeps import dep_late
    for s in db.scalars(q).all():
        if scope_tribe is not None and s.tribe_id != scope_tribe:
            continue
        if id_filter is not None and s.id not in id_filter:
            continue
        src_tribe = tribes[s.tribe_id].name if s.tribe_id in tribes else "-"
        for r in s.roadmap_items:
            if r.year != year:
                continue
            # A milestone that waits on several squads or tribes is listed under
            # each of them: each target reads what it is expected to deliver.
            for dep in dependency_entries(r):
                kind = dep["kind"]
                ttype = target_label = target_key = None
                target_tribe = None
                if kind == "tribe" and dep["tribe_id"]:
                    if cross_only and dep["tribe_id"] == s.tribe_id:
                        continue
                    tt = tribes.get(dep["tribe_id"])
                    ttype, target_label, target_key = "tribe", (tt.name if tt else None), ("tribe", dep["tribe_id"])
                elif kind == "squad" and dep["squad_id"]:
                    tgt = all_squads.get(dep["squad_id"])
                    if not tgt:
                        continue
                    if cross_only and tgt.tribe_id == s.tribe_id:
                        continue
                    target_tribe = tribes[tgt.tribe_id].name if tgt.tribe_id in tribes else None
                    ttype, target_label, target_key = "squad", tgt.name, ("squad", tgt.id)
                elif kind == "jalon" and dep.get("jalon_id"):
                    tj = next((d.jalon for d in r.deps if d.kind == "jalon" and d.jalon_id == dep["jalon_id"]), None)
                    tsq = all_squads.get(tj.squad_id) if tj is not None else None
                    if tj is None or tsq is None:
                        continue
                    if cross_only and tsq.tribe_id == s.tribe_id:
                        continue
                    target_tribe = tribes[tsq.tribe_id].name if tsq.tribe_id in tribes else None
                    ttype, target_key = "jalon", ("jalon", tj.id)
                    target_label = f"{tj.title} ({tsq.name})"
                    late = r.status != "done" and dep_late(r, tj)
                    # The chains slide (docs/42): one per initiative of the waiting jalon.
                    ini = r.initiative
                    ckey = (s.tribe_id, ini.tag if ini is not None else "")
                    ch = chains.setdefault(ckey, {"tag": ini.tag if ini is not None else "",
                                                  "title": ini.title if ini is not None else "",
                                                  "tribe_name": src_tribe, "links": []})
                    ch["links"].append({
                        "late": late,
                        "from": {"title": tj.title, "squad": tsq.name, "year": tj.year, "quarter": tj.quarter,
                                 "month": tj.month, "status": tj.status, "nature": tj.nature},
                        "to": {"title": r.title, "squad": s.name, "year": r.year, "quarter": r.quarter,
                               "month": r.month, "status": r.status, "nature": r.nature},
                    })
                elif kind == "text" and (dep["text"] or "").strip():
                    if cross_only:
                        continue  # free-text actors are not a tribe boundary
                    target_label = dep["text"].strip()
                    ttype, target_key = "text", ("text", target_label.lower())
                if not target_label:
                    continue
                g = groups.get(target_key)
                if g is None:
                    g = {"target_type": ttype, "target_label": target_label,
                         "target_tribe": target_tribe, "items": []}
                    if ttype == "jalon":
                        g.update({"target_quarter": tj.quarter, "target_year": tj.year,
                                  "target_month": tj.month, "target_status": tj.status,
                                  "target_nature": tj.nature})
                    groups[target_key] = g
                g["items"].append({
                    "jalon": r.title, "description": (r.description or "").strip(),
                    "squad_name": s.name, "tribe_name": src_tribe,
                    "quarter": r.quarter, "year": r.year,
                    "owner": r.owner or "", "status": r.status, "stage": stage_tag(r.release_stage) or "",
                    "nature": r.nature, "late": ttype == "jalon" and late,
                })
                total += 1

    # The incoherent first (a jalon waited on that does not hold), then by kind.
    type_order = {"jalon": 0, "tribe": 1, "squad": 2, "text": 3}
    for g in groups.values():
        g["late"] = any(it["late"] for it in g["items"])
    group_list = sorted(groups.values(),
                        key=lambda g: (not g["late"], type_order.get(g["target_type"], 9),
                                       (g["target_label"] or "").lower()))
    for g in group_list:
        g["items"].sort(key=lambda it: (not it["late"], it["quarter"], it["squad_name"].lower(),
                                        it["jalon"].lower()))
    chain_list = sorted(chains.values(), key=lambda c: (not any(l["late"] for l in c["links"]),
                                                        c["tribe_name"].lower(), c["tag"].lower()))
    for c in chain_list:
        c["links"].sort(key=lambda l: (l["from"]["year"], l["from"]["quarter"], l["from"]["title"].lower()))

    scope_name = tribes[scope_tribe].name if scope_tribe in tribes else rt(lang, "all_tribes")
    return {
        "app_name": cfg.get("app_name") or "TeamFollowUP",
        "scope_name": scope_name, "lang": lang, "year": year,
        "generated_at": now, "mode": mode, "groups": group_list, "total": total,
        "chains": chain_list,
    }


# docs/42: the gear of a technical jalon, drawn inline (no font needed).
_GEAR_HTML = ('<svg width="10" height="10" viewBox="0 0 16 16" aria-hidden="true" style="vertical-align:-1px">'
              '<path fill="#667085" d="M9.4 1l.4 1.9c.5.2 1 .5 1.4.8l1.8-.7 1.4 2.4-1.5 1.3c.1.5.1 1.1 0 1.6l1.5 '
              '1.3-1.4 2.4-1.8-.7c-.4.3-.9.6-1.4.8L9.4 15H6.6l-.4-1.9c-.5-.2-1-.5-1.4-.8l-1.8.7-1.4-2.4 1.5-1.3a4.7 '
              '4.7 0 010-1.6L1.6 6.4 3 4l1.8.7c.4-.3.9-.6 1.4-.8L6.6 1h2.8zM8 5.5a2.5 2.5 0 100 5 2.5 2.5 0 000-5z"/></svg>')


def _rm_jalon_html(it: dict, st_html: str, lang: str) -> str:
    """One jalon of the roadmap or frise HTML: the gear of a technical jalon, its
    title and stage, and the jalons it waits on ("Attend : ..."), in red when one
    does not hold (docs/42)."""
    e = html.escape
    tech = it.get("nature") == "tech"
    head = (_GEAR_HTML + " ") if tech else ""
    out = f'<div class="rm-j{" rm-tech" if tech else ""}">{head}{e(it["title"])}{st_html}'
    waits = it.get("waits") or []
    if waits:
        late = any(w.get("late") for w in waits)
        txt = ", ".join(f'{w["title"]} ({w["squad"]}, {quarter_short(w["year"], w["quarter"], w.get("month"), lang)})'
                        for w in waits)
        tail = f', {_DEP_T[_lang(lang)]["late"].lower()}' if late else ""
        out += f'<span class="rm-wait{" late" if late else ""}">{e(rt(lang, "waits"))} : {e(txt)}{e(tail)}</span>'
    return out + '</div>'


def _chains_html(data: dict, lang: str) -> str:
    """The chains of the dependencies document (docs/42): per initiative, each
    jalon waited on, left, and the jalon waiting on it, right, in time order. A
    link that does not hold is said in words, and in red."""
    e = html.escape
    T = _DEP_T[lang]
    chains = data.get("chains") or []
    if not chains:
        return ""

    def cell(j):
        return (f'<strong>{e(j["title"])}</strong><br><span class="muted small">{e(j["squad"])}, '
                f'{e(nature_label(j.get("nature"), lang))}, '
                f'{e(quarter_short(j["year"], j["quarter"], j.get("month"), lang))}, '
                f'{e(_status_label(j["status"], lang))}</span>')
    out = [f'<h2>{e(T["chains"])}</h2>']
    for c in chains:
        head = e(c["tag"]) + (f' <span class="muted">({e(c["title"])})</span>' if c["title"] and c["title"] != c["tag"] else "")
        out.append(f'<h3>{head}</h3><table><thead><tr><th>{e(T["ch_from"])}</th><th></th>'
                   f'<th>{e(T["ch_to"])}</th></tr></thead><tbody>')
        for l in c["links"]:
            arrow = (f'<span class="late" title="{e(T["late_hint"])}">&#8594; {e(T["late"])}</span>'
                     if l["late"] else '<span class="muted">&#8594;</span>')
            out.append(f'<tr><td>{cell(l["from"])}</td><td>{arrow}</td><td>{cell(l["to"])}</td></tr>')
        out.append('</tbody></table>')
    return "".join(out)


def render_dependencies_html(data: dict, *, standalone: bool = True) -> str:
    """Render the milestone-dependency report as HTML: one section per waited-on
    entity (tribe/squad/external), each with a table of the jalons depending on it."""
    e = html.escape
    lang = _lang(data.get("lang", "fr"))
    T = _DEP_T[lang]
    # Un document filtre doit dire qu'il l'est, sinon il se lit comme complet et
    # son « aucune dependance » repond a une question qu'on n'a pas posee.
    filt = f', {T["cross_only"]}' if data.get("mode") == "cross_tribe" else ""
    parts = [f'<div class="hdr"><h1>{e(T["title"])} | {e(data["scope_name"])}</h1>',
             f'<div class="sub">{e(rt(lang, "year"))} {data["year"]}, '
             f'{e(T["total"].format(n=data["total"]))}{e(filt)}</div></div>']
    if data["total"] == 0:
        parts.append(f'<div class="muted small">{e(T["none"])}</div>')
    for g in data["groups"]:
        tlbl = {"tribe": T["t_tribe"], "squad": T["t_squad"], "text": T["t_text"],
                "jalon": T["t_jalon"]}.get(g["target_type"], "")
        if g["target_type"] == "jalon":
            tlbl = (f'{tlbl}, {e(nature_label(g.get("target_nature"), lang))}, '
                    f'{e(quarter_short(g.get("target_year"), g.get("target_quarter"), g.get("target_month"), lang))}, '
                    f'{e(_status_label(g.get("target_status"), lang))}')
        if g["target_type"] in ("squad", "jalon") and g.get("target_tribe"):
            tlbl = f'{tlbl}, {e(g["target_tribe"])}'
        parts.append(f'<h2>▶ {e(g["target_label"])} '
                     f'<span class="muted">({tlbl}, {e(T["gcount"].format(n=len(g["items"])))})</span></h2>')
        parts.append('<table><thead><tr>'
                     f'<th>{e(T["c_jalon"])}</th><th>{e(T["c_squad"])}</th><th>{e(T["c_trim"])}</th>'
                     f'<th>{e(T["c_owner"])}</th><th>{e(T["c_status"])}</th></tr></thead><tbody>')
        for it in g["items"]:
            parts.append(
                f'<tr><td><strong>{e(it["jalon"])}</strong></td>'
                f'<td>{e(it["squad_name"])} ({e(it["tribe_name"])})</td>'
                f'<td>Q{it["quarter"]} {str(it["year"])[2:]}</td>'
                f'<td>{e(it["owner"] or "-")}</td>'
                f'<td>{e(_status_label(it["status"], lang))}'
                + (f'<br><span class="late" title="{e(T["late_hint"])}">{e(T["late"])}</span>'
                   if it.get("late") else '') + '</td></tr>')
        parts.append('</tbody></table>')
    parts.append(_chains_html(data, lang))
    body = "".join(parts)
    if not standalone:
        return f'<div class="tc-report">{_CSS}{body}</div>'
    return (f'<!doctype html><html lang="{e(lang)}"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<title>{e(T["title"])}</title>{_CSS}</head><body><div class="tc-report">{body}</div></body></html>')
