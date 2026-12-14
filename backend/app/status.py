"""Server-side computation: per-quarter squad health, progress, freshness.

Statuses (jalons): not_started | on_track | at_risk | blocked | done.
There is no single all-time status for a whole squad - health is scoped to a
quarter (the current quarter by default), which is far less ambiguous.
"""
from datetime import date, datetime, timezone

from .config import settings
from .models import Squad


def _aware(dt: datetime | None) -> datetime | None:
    """Coerce a datetime to timezone-aware UTC (naive values are treated as UTC),
    so date arithmetic never mixes naive and aware datetimes."""
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def current_year_quarter(now: datetime | None = None) -> tuple[int, int]:
    """Return (year, quarter 1..4) for the given instant (default: now, UTC)."""
    now = now or datetime.now(timezone.utc)
    return now.year, (now.month - 1) // 3 + 1


def squad_status(squad: Squad, year: int, quarter: int | None = None) -> str:
    """'blocked' | 'at_risk' | 'on_track' for a squad, scoped to a quarter.

    quarter=None aggregates over the whole year.
    """
    items = [r for r in squad.roadmap_items if r.year == year and (quarter is None or r.quarter == quarter)]
    if any(r.status == "blocked" for r in items):
        return "blocked"
    if any(r.status == "at_risk" for r in items):
        return "at_risk"
    return "on_track"


def year_progress(squad: Squad, year: int) -> dict[int, int]:
    """Per-quarter advancement (0..100), AUTO-DERIVED from the quarter's milestones:
    the share of that quarter's jalons that are done. Not hand-entered."""
    out = {q: 0 for q in (1, 2, 3, 4)}
    for q in (1, 2, 3, 4):
        items = [r for r in squad.roadmap_items if r.year == year and r.quarter == q]
        if items:
            out[q] = round(100 * sum(1 for r in items if r.status == "done") / len(items))
    return out


def annual_mean(pcts: dict[int, int], planned: set[int]) -> int:
    """Mean of the percentages of the PLANNED quarters (those with milestones), 0
    when none is. A quarter with nothing planned is neither late nor 0% done:
    counting it as 0 capped a squad whose work all sat in Q1-Q2, finished, at 50%,
    and turned its objectives red in the autumn."""
    if not planned:
        return 0
    return round(sum(pcts[q] for q in planned) / len(planned))


def annual_progress_pct(squad: Squad, year: int) -> int:
    """Annual progress (0..100): annual_mean of the quarters that have milestones.
    The single source for every screen and document (serializers.annual_progress)."""
    planned = {r.quarter for r in squad.roadmap_items if r.year == year}
    return annual_mean(year_progress(squad, year), planned)



def quarter_na(squad: Squad, year: int) -> set[int]:
    """The quarters the squad says do not concern it (it started in Q3, say),
    shown as N/A and never as 0 %. A quarter that has jalons is planned whatever
    the flag says: the flag only speaks for an empty quarter."""
    planned = {r.quarter for r in squad.roadmap_items if r.year == year}
    return {qp.quarter for qp in squad.quarter_progress
            if qp.year == year and qp.not_applicable and qp.quarter not in planned}



def quarter_breakdown(squad: Squad, year: int, quarter: int | None) -> dict:
    """Count jalons by status for the given quarter (or whole year if None)."""
    items = [r for r in squad.roadmap_items if r.year == year and (quarter is None or r.quarter == quarter)]
    return {
        "total": len(items),
        "on_track": sum(1 for r in items if r.status == "on_track"),
        "at_risk": sum(1 for r in items if r.status == "at_risk"),
        "blocked": sum(1 for r in items if r.status == "blocked"),
        "done": sum(1 for r in items if r.status == "done"),
    }


def blocked_count(squad: Squad, year: int, quarter: int | None = None) -> int:
    """Number of blocked milestones in the year (or a single quarter if given)."""
    return sum(1 for r in squad.roadmap_items if r.year == year and r.status == "blocked" and (quarter is None or r.quarter == quarter))


def at_risk_count(squad: Squad, year: int, quarter: int | None = None) -> int:
    """Number of at-risk milestones in the year (or a single quarter if given)."""
    return sum(1 for r in squad.roadmap_items if r.year == year and r.status == "at_risk" and (quarter is None or r.quarter == quarter))


def counts(squad: Squad, year: int) -> dict:
    """Aggregate counters for a squad/year: its milestones by status. (The squad
    objectives, retired, are not counted: reading them cost one query per squad.)"""
    items = [r for r in squad.roadmap_items if r.year == year]
    return {
        "roadmap_total": len(items),
        "roadmap_done": sum(1 for r in items if r.status == "done"),
        "roadmap_blocked": sum(1 for r in items if r.status == "blocked"),
        "roadmap_at_risk": sum(1 for r in items if r.status == "at_risk"),
        "roadmap_on_track": sum(1 for r in items if r.status == "on_track"),
    }


def last_submission(squad: Squad) -> datetime | None:
    """Timestamp of the squad's most recent reporting snapshot, or None if it has
    never submitted."""
    if not squad.snapshots:
        return None
    return max(_aware(s.submitted_at) for s in squad.snapshots)


def freshness(squad: Squad, threshold: int | None = None, now: datetime | None = None) -> dict:
    """Reporting-freshness readout for a squad.

    Compares the last submission against `threshold` days (falling back to the
    configured default). A squad that never submitted is treated as stale. Returns
    last_submitted_at, age_days, is_stale, threshold_days and never_submitted -
    used to flag squads whose reporting is out of date."""
    now = now or datetime.now(timezone.utc)
    last = last_submission(squad)
    threshold = threshold if threshold is not None else settings.staleness_threshold_days
    if last is None:
        return {"last_submitted_at": None, "age_days": None, "is_stale": True,
                "threshold_days": threshold, "never_submitted": True}
    age_days = (now - last).days
    return {"last_submitted_at": last.isoformat(), "age_days": age_days,
            "is_stale": age_days > threshold, "threshold_days": threshold, "never_submitted": False}


def risk_rank(status: str) -> int:
    """Numeric severity for sorting (blocked=3 > at_risk=2 > on_track=1 > 0)."""
    return {"blocked": 3, "at_risk": 2, "on_track": 1}.get(status, 0)


# ----- Initiative / OTD roll-ups (derived from milestone statuses) ---------------

def rollup_status(jalons) -> str:
    """Worst-of roll-up for a set of milestones: blocked > at_risk > done(all) > on_track."""
    statuses = [j.status for j in jalons]
    if not statuses:
        return "on_track"
    if any(s == "blocked" for s in statuses):
        return "blocked"
    if any(s == "at_risk" for s in statuses):
        return "at_risk"
    if all(s == "done" for s in statuses):
        return "done"
    if all(s == "not_started" for s in statuses):
        return "not_started"
    return "on_track"


def rollup_progress(jalons) -> int:
    """Percentage of milestones marked done (0..100)."""
    jalons = list(jalons)
    if not jalons:
        return 0
    return round(100 * sum(1 for j in jalons if j.status == "done") / len(jalons))


# How many days before its committed date an unfinished OTD turns "at risk",
# even with no milestone blocked: the last fortnight is too late to recover.
OTD_DUE_SOON_DAYS = 15

# The statuses an OTD can have. The first five are computed from its jalon; the
# others are facts: a delivery declared by hand, a cancellation. "unscoped" only
# survives on OTDs frozen before docs/41 (an OTD with no jalon).
OTD_STATUSES = ("on_track", "at_risk", "late", "delivered", "delivered_late",
                "not_delivered", "cancelled", "unscoped")


def quarter_end(year: int, quarter: int) -> date:
    """The last day of a quarter."""
    return date(year, 3 * quarter, 31 if quarter in (1, 4) else 30)


def quarter_of(d: date) -> tuple[int, int]:
    """The (year, quarter) a day falls in, comparable as a tuple."""
    return d.year, (d.month - 1) // 3 + 1


def day_of(dt) -> date | None:
    """The calendar day of a datetime (UTC) or a date."""
    if dt is None:
        return None
    if isinstance(dt, datetime):
        return _aware(dt).date()
    return dt


DELIVERED = ("delivered", "delivered_late")


def delivery_status(declared: str, delivered_on, committed_date) -> str:
    """The status of a delivery declared by the reporting person.

    With a delivery date, the date decides: delivered when it falls on or
    before the committed date, delivered late after it. The comparison is by
    day, not by quarter as for milestones: this date is typed by someone who
    knows when the delivery happened, not the day a box was ticked. Without a
    date (or without a committed date), the declared status stays as written,
    which keeps the OTDs declared before the date existed as they were.
    """
    if declared not in DELIVERED:
        return declared
    done, committed = day_of(delivered_on), day_of(committed_date)
    if done is None or committed is None:
        return declared
    return "delivered" if done <= committed else "delivered_late"


def month_end(year: int, month: int) -> date:
    """The last day of a month."""
    nxt = date(year + (month == 12), month % 12 + 1, 1)
    return date.fromordinal(nxt.toordinal() - 1)


def planned_end(jalon) -> date:
    """The day a jalon is due: the end of its month when known, of its quarter otherwise."""
    month = getattr(jalon, "month", None)
    if month:
        return month_end(jalon.year, month)
    return quarter_end(jalon.year, jalon.quarter)


def otd_state(otd, now: datetime | None = None) -> dict:
    """The status of an OTD and why, as ``{"status", "reasons"}`` (docs/36).

    Facts written on the OTD come first:

      cancelled      : the OTD was cancelled (with a reason). Out of every count.
      declared       : a delivery declared by the squad's leadership or the tribe
                       leader: delivered on a date (delivered or delivered_late,
                       decided by that date, see ``delivery_status``) or not
                       delivered. It wins as long as it exists.
      frozen         : an OTD of the former model keeps the status it had on the
                       day of the migration (``frozen_snapshot``).

    Otherwise the status comes from its jalon and the committed date, first rule
    that matches:

      jalon done     : delivered, or delivered_late when the jalon was finished in
                       a month after the committed date's month. The end of a jalon
                       is the day someone ticked it, often days after the fact: the
                       month absorbs that, the day would not.
      date passed    : late, from the day after the committed date.
      at_risk        : the jalon is blocked or at risk, the date is less than
                       OTD_DUE_SOON_DAYS days away, or the jalon is planned to end
                       after the committed date (its month, else its quarter).
      on_track       : otherwise.
    """
    committed_date = otd.committed_date
    if otd.cancelled_at is not None:
        return {"status": "cancelled", "reasons": ["cancelled"]}
    if otd.declared_status:
        return {"status": delivery_status(otd.declared_status, otd.declared_on, committed_date),
                "reasons": ["declared"]}
    if otd.frozen:
        snap = otd.frozen_snapshot or {}
        return {"status": snap.get("status") or "unscoped", "reasons": ["frozen"]}
    jalon = otd.jalon
    today = (_aware(now) or datetime.now(timezone.utc)).date()
    committed = day_of(committed_date)
    if jalon is None:
        return {"status": "unscoped", "reasons": []}
    if jalon.status == "done":
        done = day_of(getattr(jalon, "done_at", None))
        if committed is not None and done is not None and (done.year, done.month) > (committed.year, committed.month):
            return {"status": "delivered_late", "reasons": ["done_after_date"]}
        return {"status": "delivered", "reasons": ["done"]}
    if committed is not None and today > committed:
        return {"status": "late", "reasons": ["date_passed"]}
    reasons = []
    if jalon.status == "blocked":
        reasons.append("milestone_blocked")
    if jalon.status == "at_risk":
        reasons.append("milestone_at_risk")
    if committed is not None and (committed - today).days <= OTD_DUE_SOON_DAYS:
        reasons.append("due_soon")
    if committed is not None and planned_end(jalon) > month_end(committed.year, committed.month):
        reasons.append("planned_after_date")
    if reasons:
        return {"status": "at_risk", "reasons": reasons}
    return {"status": "on_track", "reasons": []}


def otd_status(otd, now: datetime | None = None) -> str:
    """The status of an OTD (see ``otd_state`` for the rules)."""
    return otd_state(otd, now)["status"]


# The statuses an OTD is judged on for the OTD rate: its date has come, or it is
# delivered. Cancelled ones are out; on_track/at_risk ones are not due yet.
OTD_DUE = ("delivered", "delivered_late", "not_delivered", "late")


def otd_rate(states: list[str]) -> dict:
    """The OTD rate of a set of OTD statuses: delivered on time over those due."""
    due = [s for s in states if s in OTD_DUE]
    on_time = sum(1 for s in due if s == "delivered")
    return {"due": len(due), "on_time": on_time,
            "pct": round(100 * on_time / len(due)) if due else None}
