"""The Customer Success recap as a diffusion (Administration > Reports by email).

A tribe's diffusion whose ``content`` is ``"cs"`` sends the recap the CS lead
used to write by hand (routers/cs.recap_html): its opening text, the summary
table, then per project its key facts, the journal entries ticked "in the recap"
and the open points. Same calendar, recipients, preview, test, "send now" and
history as the weekly report; no attachment.

"New": the entries created since the diffusion's last scheduled send. That send
is kept as the mail's baseline (``{"marked_at": ISO}``, models.ReportBaseline),
so two CS diffusions of a tribe each have their own; the tribe's mark
(csconfig ``recap_marked_at``, the "New" tags of the screens) follows the last
one. "Only when there is something new" counts those entries.
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy.orm import Session

from .models import CsJournalEntry, CsProject, Tribe

SUBJECT = {"fr": "Customer Success, {tribe} : point du {d}", "en": "Customer Success, {tribe}: update of {d}"}
FINANCE = {
    "fr": "Finances {year} : facturé {invoiced}, encaissé {paid}, reste à facturer {left}",
    "en": "Finances {year}: invoiced {invoiced}, paid {paid}, left to invoice {left}",
}
TARGET = {"fr": " (objectif {v})", "en": " (target {v})"}
FOOT = {
    "fr": "Vous recevez ce mail par une diffusion de l'application (Administration, Rapports par mail).",
    "en": "You receive this mail from a diffusion of the application (Administration, Reports by email).",
}


def default_stages(db: Session, tribe_id: int) -> list[str]:
    """Every stage but the last (Closed by default): a closed project has left the recap."""
    from . import csconfig
    keys = csconfig.stage_keys(csconfig.get(db, tribe_id))
    return keys[:-1] if len(keys) > 1 else keys


def stages_of(db: Session, cfg: dict, tribe_id: int) -> list[str]:
    from . import csconfig
    known = csconfig.stage_keys(csconfig.get(db, tribe_id))
    chosen = [k for k in (cfg.get("cs_stages") or []) if k in known]
    return chosen or default_stages(db, tribe_id)


def _since(baseline: dict | None) -> datetime | None:
    raw = (baseline or {}).get("marked_at")
    if not raw:
        return None
    try:
        d = datetime.fromisoformat(raw)
    except (TypeError, ValueError):
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _new_entries(db: Session, tribe_id: int, stages: list[str], since: datetime | None) -> int:
    if since is None:
        return 0
    q = (db.query(CsJournalEntry).join(CsProject, CsJournalEntry.project_id == CsProject.id)
         .filter(CsProject.tribe_id == tribe_id, CsProject.deleted_at.is_(None),
                 CsProject.stage.in_(stages), CsJournalEntry.in_recap.is_(True)))
    n = 0
    for e in q.all():
        c = e.created_at
        if c is not None and c.tzinfo is None:
            c = c.replace(tzinfo=timezone.utc)
        if c and c > since:
            n += 1
    return n


def build(db: Session, cfg: dict, mail: dict, lang: str, now: datetime, baseline: dict | None) -> dict:
    """The recap mail of a CS diffusion: subject, HTML body, "what's new" and the
    baseline the scheduled send keeps."""
    from html import escape
    from .routers.cs import recap_html
    tid = mail["tribe_id"]
    stages = stages_of(db, cfg, tid)
    since = _since(baseline)
    intro = cfg.get("cs_intro") or ""
    html = recap_html(db, None, tid, lang, stages, intro=intro, since=since)
    if cfg.get("cs_finance"):
        html += finance_line(db, tid, lang, now)
    html += (f'<p style="margin:24px 0 0;font-family:Arial,Helvetica,sans-serif;font-size:9pt;color:#556274">'
             f'{escape(FOOT[lang])}</p>')
    tribe = db.get(Tribe, tid)
    from .report import local_now
    local = local_now(now)
    day = local.strftime("%d/%m/%Y") if lang == "fr" else local.strftime("%d %b %Y")
    count = _new_entries(db, tid, stages, since)
    return {"html": html, "subject": SUBJECT[lang].format(tribe=tribe.name if tribe else "", d=day),
            "changes": {"first": since is None, "count": count},
            "sig": {"marked_at": now.astimezone(timezone.utc).isoformat()}}


def finance_line(db: Session, tribe_id: int, lang: str, now: datetime) -> str:
    """The year's figures in one sentence (option "cs_finance" of the diffusion)."""
    from html import escape
    from . import csconfig, csfinance
    from .report import local_now
    from .routers.cs import _amount_txt
    from decimal import Decimal
    today = local_now(now).date()
    t = csfinance.overview(db, tribe_id, today.year, today,
                           csconfig.closed_keys(csconfig.get(db, tribe_id)))["tiles"]

    def money(v):
        return _amount_txt(Decimal(str(v or 0)), lang)
    text = FINANCE[lang].format(year=today.year, invoiced=money(t["invoiced"]), paid=money(t["paid"]),
                                left=money((t["planned"] or 0) + (t["undated"] or 0)))
    if t["revenue_target"]:
        text += TARGET[lang].format(v=money(t["revenue_target"]))
    return (f'<p style="margin:16px 0 0;font-family:Calibri,Arial,sans-serif;font-size:11pt;color:#1D2939">'
            f'<b>{escape(text)}</b></p>')


def mark_tribe(db: Session, tribe_id: int, now: datetime) -> None:
    """The tribe's "New" tags start again from this send."""
    from . import csconfig
    csconfig.save(db, tribe_id, {"recap_marked_at": now.astimezone(timezone.utc).isoformat()})
