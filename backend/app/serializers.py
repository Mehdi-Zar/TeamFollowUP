"""ORM → DTO assembly for the API layer.

Turns SQLAlchemy models (Squad and friends) into the Pydantic schemas returned by
the routers. Derived values (progress, RAG, freshness, budget status) come from
the `status` module rather than stored columns, so a serialized payload always
reflects the computed health. Budget figures are visibility-gated: they are only
attached for a privileged viewer (see squad_detail's `privileged` flag)."""
from . import status as st
from .models import OrgNode, Squad, current_key_messages
from .schemas import (
    CommitteeOut,
    KeyMessageOut,
    KpiOut,
    LeaderInfo,
    MemberOut,
    OrgNodeTree,
    RoadmapItemOut,
    SquadBudgetOut,
    SquadCard,
    SquadDetail,
)


def leader_info(squad: Squad) -> LeaderInfo:
    """Leader identity DTO for a squad (empty LeaderInfo when there is no leader)."""
    if squad.leader is None:
        return LeaderInfo()
    return LeaderInfo(id=squad.leader.id, display_name=squad.leader.display_name, email=squad.leader.email)


def co_leader_infos(squad: Squad) -> list[LeaderInfo]:
    """Identity DTOs for a squad's co-leaders, by name."""
    return [LeaderInfo(id=u.id, display_name=u.display_name, email=u.email)
            for u in sorted(squad.co_leaders, key=lambda x: x.display_name or "")]


def ref_quarter(year: int) -> int | None:
    """The quarter to highlight ("focus") for a year: the current quarter when the
    year is the current one, otherwise None (past/future years have no focus)."""
    cur_year, cur_q = st.current_year_quarter()
    return cur_q if year == cur_year else None


def annual_progress(squad: Squad, year: int) -> int:
    """Annual progress (0..100), see status.annual_progress_pct."""
    return st.annual_progress_pct(squad, year)


def dependency_entries(r) -> list[dict]:
    """Every dependency of a milestone, as {kind, squad_id, tribe_id, text, label}.

    The list when the milestone has one; else its single legacy dependency (a
    milestone written before the list, or by an older client)."""
    deps = getattr(r, "deps", None) or []
    if deps:
        out = []
        for d in deps:
            if d.kind == "jalon":
                out.append(_jalon_entry(r, d))
                continue
            label = (d.squad.name if d.squad else None) if d.kind == "squad" else \
                    (d.tribe.name if d.tribe else None) if d.kind == "tribe" else (d.text or None)
            out.append({"kind": d.kind, "squad_id": d.squad_id, "tribe_id": d.tribe_id,
                        "jalon_id": None, "text": d.text, "label": label})
        return out
    kind = getattr(r, "dependency_kind", None)
    if kind == "squad" and r.dependency_squad_id:
        return [{"kind": "squad", "squad_id": r.dependency_squad_id, "tribe_id": None, "text": None,
                 "label": r.dependency_squad.name if r.dependency_squad else None}]
    if kind == "tribe" and r.dependency_tribe_id:
        return [{"kind": "tribe", "squad_id": None, "tribe_id": r.dependency_tribe_id, "text": None,
                 "label": r.dependency_tribe.name if r.dependency_tribe else None}]
    if (r.dependencies or "").strip():
        return [{"kind": "text", "squad_id": None, "tribe_id": None, "text": r.dependencies.strip(),
                 "label": r.dependencies.strip()}]
    return []


def _jalon_entry(r, d) -> dict:
    """A dependency on another jalon (docs/42): what it is, where it stands, and
    whether it holds for ``r`` (``late``)."""
    from .jalondeps import dep_late
    j = d.jalon
    if j is None:  # deleted under our feet: the FK set it to NULL
        return {"kind": "jalon", "squad_id": None, "tribe_id": None, "jalon_id": None,
                "text": None, "label": d.text or None, "late": False}
    sq = j.squad.name if j.squad is not None else None
    return {"kind": "jalon", "squad_id": None, "tribe_id": None, "jalon_id": j.id, "text": None,
            "label": f"{j.title} ({sq})" if sq else j.title,
            "jalon_title": j.title, "jalon_squad_id": j.squad_id, "jalon_squad": sq,
            "jalon_year": j.year, "jalon_quarter": j.quarter, "jalon_month": j.month,
            "jalon_status": j.status, "jalon_nature": j.nature,
            "late": r.status != "done" and dep_late(r, j)}


def dependency_label(r) -> str | None:
    """Human label for a milestone's dependencies (squad/tribe names, free text),
    joined when there are several."""
    labels = [d["label"] for d in dependency_entries(r) if d["label"]]
    return ", ".join(labels) or None


def roadmap_item_out(r, dependents: dict[int, int] | None = None) -> RoadmapItemOut:
    """Jalon DTO, enriched with the resolved dependency label and its initiative's
    tag and title. Nothing about an OTD: it is confidential (docs/41).

    ``dependents`` is {jalon id: how many jalons wait on it}, computed once by a
    caller serializing many jalons (squad_detail); without it, one query here."""
    out = RoadmapItemOut.model_validate(r)
    out.dependency_label = dependency_label(r)
    from .schemas import DependencyOut
    out.dependency_list = [DependencyOut(**d) for d in dependency_entries(r)]
    from sqlalchemy.orm import object_session
    from .jalondeps import dependents_counts
    if dependents is not None and getattr(r, "id", None) is not None:
        out.dependents_count = dependents.get(r.id, 0)
    else:
        sess = object_session(r)
        if sess is not None and getattr(r, "id", None) is not None:
            out.dependents_count = dependents_counts(sess, [r.id]).get(r.id, 0)
    init = getattr(r, "initiative", None)
    out.initiative_tag = init.tag if init is not None else None
    out.initiative_title = init.title if init is not None else None
    return out


# Spending is "at risk" once the reference figure reaches this share of the envelope.
BUDGET_AT_RISK_RATIO = 0.9


def budget_out(squad: Squad, year: int) -> SquadBudgetOut:
    """Budget readout for the year. Status is driven by the projected landing
    (forecast, falling back to spent) versus the total envelope - so 'at risk'
    surfaces before any euro is overspent."""
    row = next((b for b in squad.budgets if b.year == year), None)

    def num(v):
        return float(v) if v is not None else None

    total = num(row.total) if row else None
    spent = num(row.spent) if row else None
    forecast = num(row.forecast) if row else None
    reference = forecast if forecast is not None else spent   # what the squad will land at

    status = "on_track"
    overrun = 0.0
    overrun_pct = 0
    if total is not None and total > 0 and reference is not None:
        ratio = reference / total
        if reference > total:
            status = "over"
            overrun = round(reference - total, 2)
            overrun_pct = round(overrun / total * 100)
        elif ratio >= BUDGET_AT_RISK_RATIO:
            status = "at_risk"

    pct = lambda v: round(v / total * 100) if (total and total > 0 and v is not None) else None
    return SquadBudgetOut(
        total=total, spent=spent, forecast=forecast,
        comment=row.comment if row else None,
        status=status, spent_pct=pct(spent), forecast_pct=pct(forecast),
        overrun=overrun, overrun_pct=overrun_pct,
        updated_at=row.updated_at if row else None,
    )


def squad_detail(squad: Squad, year: int, threshold: int, privileged: bool = False) -> SquadDetail:
    """Full squad payload for the squad page: identity, per-quarter progress and
    N/A flags, jalons, KPIs, members, key messages and committees, all scoped to
    `year`.

    `threshold` drives the freshness (staleness) computation. `privileged` gates
    the budget: figures are attached only for an authorized viewer AND when budget
    tracking is enabled for the squad - otherwise `budget` is None."""
    progress = st.year_progress(squad, year)
    na = st.quarter_na(squad, year)
    items = sorted((r for r in squad.roadmap_items if r.year == year),
                   key=lambda x: (x.quarter, x.display_order, x.id))
    # One query for every jalon of the year, not one per jalon.
    from sqlalchemy.orm import object_session
    from .jalondeps import dependents_counts
    sess = object_session(squad)
    dependents = dependents_counts(sess, [r.id for r in items]) if sess is not None else None
    return SquadDetail(
        id=squad.id,
        tribe_id=squad.tribe_id,
        name=squad.name,
        description=squad.description,
        leader_user_id=squad.leader_user_id,
        display_order=squad.display_order,
        kpis_enabled=squad.kpis_enabled,
        steerco_platforms=squad.steerco_platforms,
        budget_enabled=squad.budget_enabled,
        products=squad.products or [],
        hardware=squad.hardware or [],
        leader=leader_info(squad),
        mood=squad.mood,
        mood_at=squad.mood_at,
        mood_comment=squad.mood_comment,
        co_leader_user_ids=[u.id for u in squad.co_leaders],
        contributor_user_ids=[u.id for u in squad.contributors],
        co_leaders=co_leader_infos(squad),
        contributors=[LeaderInfo(id=u.id, display_name=u.display_name, email=u.email)
                      for u in sorted(squad.contributors, key=lambda x: x.display_name or "")],
        year=year,
        annual_progress=annual_progress(squad, year),
        freshness=st.freshness(squad, threshold),
        counts=st.counts(squad, year),
        quarter_progress={str(q): {"progress_pct": progress[q], "not_applicable": q in na}
                          for q in (1, 2, 3, 4)},
        roadmap_items=[roadmap_item_out(r, dependents) for r in items],
        kpis=[KpiOut.model_validate(k) for k in sorted(squad.kpis, key=lambda x: x.id)],
        members=[MemberOut.model_validate(m) for m in sorted(squad.members, key=lambda x: (x.display_order, x.id))],
        # Those of the reporting in progress, else those of the last submitted one
        # (flagged ``submitted``): each reporting starts with no message.
        key_messages=[KeyMessageOut.model_validate(m) for m in current_key_messages(squad.key_messages, year)],
        # Committees are standing (not year-scoped): show them all, active first.
        committees=[CommitteeOut.model_validate(c) for c in
                    sorted(squad.committees, key=lambda x: (not x.is_active, x.display_order, x.id))],
        # Budget figures are restricted to the squad leader, its tribe leader and admins.
        budget=budget_out(squad, year) if (privileged and squad.budget_enabled) else None,
    )


def squad_card(squad: Squad, year: int, threshold: int) -> SquadCard:
    """Compact squad card for dashboard/list views: progress, quarter breakdowns,
    counts, freshness and a risk_rank (3 blocked > 2 at-risk > 1 healthy) used to
    sort the most-at-risk squads first. Never exposes budget."""
    progress = st.year_progress(squad, year)
    blocked = st.blocked_count(squad, year, None)
    at_risk = st.at_risk_count(squad, year, None)
    from .jalondeps import has_late_dependency
    late_dep = sum(1 for r in squad.roadmap_items if r.year == year and has_late_dependency(r))
    # Worst-of risk rank: any blocker outranks any at-risk item, else healthy.
    risk = 3 if blocked > 0 else 2 if at_risk > 0 else 1
    return SquadCard(
        squad_id=squad.id,
        name=squad.name,
        tribe_id=squad.tribe_id,
        tribe_name=squad.tribe.name if squad.tribe else None,
        leader=leader_info(squad),
        mood=squad.mood,
        mood_at=squad.mood_at,
        annual_progress=annual_progress(squad, year),
        risk_rank=risk,
        focus_quarter=ref_quarter(year),
        quarter_progress={str(q): progress[q] for q in (1, 2, 3, 4)},
        quarter_na=sorted(st.quarter_na(squad, year)),
        quarter_breakdowns={str(q): st.quarter_breakdown(squad, year, q) for q in (1, 2, 3, 4)},
        blocked_count=blocked,
        at_risk_count=at_risk,
        late_dep_count=late_dep,
        counts=st.counts(squad, year),
        members_count=len(squad.members),
        freshness=st.freshness(squad, threshold),
    )


def build_org_tree(nodes: list[OrgNode], squad_status: dict[int, str]) -> list[OrgNodeTree]:
    """Assemble a flat list of org nodes into nested OrgNodeTree roots.

    Children are grouped by parent_id and ordered by (display_order, id); a node
    bound to a squad carries that squad's derived status (from `squad_status`) so
    the org chart can colour it. Returns the top-level nodes (parent_id is None)."""
    by_parent: dict[int | None, list[OrgNode]] = {}
    for n in nodes:
        by_parent.setdefault(n.parent_id, []).append(n)
    for children in by_parent.values():
        children.sort(key=lambda n: (n.display_order, n.id))

    def build(node: OrgNode) -> OrgNodeTree:
        """Recursively build the subtree rooted at `node`."""
        return OrgNodeTree(
            id=node.id,
            parent_id=node.parent_id,
            # A box linked to a squad reads the squad's current name (a rename
            # used to leave the old one in the chart).
            title=(node.squad.name if node.squad_id and getattr(node, "squad", None) else node.title),
            person_name=node.person_name,
            squad_id=node.squad_id,
            squad_status=squad_status.get(node.squad_id) if node.squad_id else None,
            display_order=node.display_order,
            children=[build(c) for c in by_parent.get(node.id, [])],
        )

    return [build(n) for n in by_parent.get(None, [])]
