"""Dependencies between jalons (docs/42, ADR 0027).

A jalon may wait on other jalons (``RoadmapDependency.kind == 'jalon'``). This
module holds the rules every screen and export shares:

- ``planned_end``: the month a jalon is expected by (its month, else the last
  month of its quarter), as a single comparable number;
- ``dep_late``: a dependency "does not hold" when the jalon waited on is not done
  and is planned after the waiting jalon, or is at risk or blocked. It is a
  signal only: no status is ever changed from it;
- ``creates_cycle``: refuses A waits on B waits on ... waits on A;
- ``dependents_of`` / ``dependents_counts``: the jalons waiting on a jalon (the
  "Débloque" side);
- ``detach_before_delete``: a jalon about to be deleted leaves a text dependency
  ("Jalon supprimé : titre (squad)") on the jalons that waited on it.
"""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

NATURES = ("tech", "func")


def planned_end(r) -> int:
    """year * 12 + month the jalon is expected by (month, else end of quarter)."""
    month = r.month if getattr(r, "month", None) else (r.quarter or 4) * 3
    return (r.year or 0) * 12 + month


def dep_late(waiting, target) -> bool:
    """True when ``target`` (waited on) puts ``waiting`` at risk: not done and
    planned later, or at risk or blocked."""
    if target is None or target.status == "done":
        return False
    if target.status in ("at_risk", "blocked"):
        return True
    return planned_end(target) > planned_end(waiting)


def jalon_dep_targets(r) -> list:
    """The jalons ``r`` waits on (deleted ones skipped)."""
    return [d.jalon for d in (getattr(r, "deps", None) or []) if d.kind == "jalon" and d.jalon is not None]


def has_late_dependency(r) -> bool:
    """True when one of the jalons ``r`` waits on does not hold (see dep_late)."""
    if r.status == "done":
        return False
    return any(dep_late(r, t) for t in jalon_dep_targets(r))


def creates_cycle(db: Session, item_id: int | None, target_ids: list[int]) -> bool:
    """Would ``item_id`` waiting on ``target_ids`` close a loop? Walks what the
    targets wait on, transitively. A new jalon (no id yet) cannot be in a loop."""
    from .models import RoadmapDependency
    if item_id is None:
        return False
    seen: set[int] = set()
    frontier = set(target_ids)
    while frontier:
        if item_id in frontier:
            return True
        seen |= frontier
        rows = db.execute(select(RoadmapDependency.jalon_id).where(
            RoadmapDependency.kind == "jalon", RoadmapDependency.item_id.in_(frontier),
            RoadmapDependency.jalon_id.is_not(None))).scalars().all()
        frontier = {j for j in rows if j not in seen}
    return False


def dependents_of(db: Session, jalon_id: int) -> list:
    """The jalons that wait on ``jalon_id``, by date then title."""
    from .models import RoadmapDependency, RoadmapItem
    ids = select(RoadmapDependency.item_id).where(
        RoadmapDependency.kind == "jalon", RoadmapDependency.jalon_id == jalon_id)
    rows = db.scalars(select(RoadmapItem).where(RoadmapItem.id.in_(ids))).all()
    return sorted(rows, key=lambda r: (planned_end(r), (r.title or "").lower()))


def dependents_counts(db: Session, jalon_ids) -> dict[int, int]:
    """{jalon id: how many jalons wait on it}, for the ids given."""
    from .models import RoadmapDependency
    ids = list(jalon_ids)
    if not ids:
        return {}
    rows = db.execute(select(RoadmapDependency.jalon_id, func.count(RoadmapDependency.id)).where(
        RoadmapDependency.kind == "jalon", RoadmapDependency.jalon_id.in_(ids)
    ).group_by(RoadmapDependency.jalon_id)).all()
    return {j: n for j, n in rows}


def deleted_label(r) -> str:
    """The text a dependency keeps once the jalon it pointed to is deleted."""
    squad = r.squad.name if getattr(r, "squad", None) is not None else "?"
    return f"Jalon supprimé : {r.title} ({squad})"[:500]


def detach_before_delete(db: Session, jalon) -> int:
    """Turn every dependency on ``jalon`` into text, before it is deleted. Returns
    how many dependencies were turned. Mirrors the legacy single dependency
    columns when the dependency was the first of its jalon."""
    from .models import RoadmapDependency
    label = deleted_label(jalon)
    deps = db.scalars(select(RoadmapDependency).where(
        RoadmapDependency.kind == "jalon", RoadmapDependency.jalon_id == jalon.id)).all()
    for d in deps:
        d.kind, d.text, d.jalon_id = "text", label, None
        owner = d.item
        if owner is not None and d.position == 0:
            owner.dependency_kind = "text"
            owner.dependencies = label
            owner.dependency_squad_id = None
            owner.dependency_tribe_id = None
    return len(deps)


def detach_squads(db: Session, squad_ids) -> int:
    """Before squads go (deleted squad or tribe): every dependency, from another
    squad's jalon, on one of their jalons becomes text."""
    from .models import RoadmapItem
    ids = list(squad_ids)
    if not ids:
        return 0
    n = 0
    for j in db.scalars(select(RoadmapItem).where(RoadmapItem.squad_id.in_(ids))).all():
        n += detach_before_delete(db, j)
    return n
