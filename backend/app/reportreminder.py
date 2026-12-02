"""The reporting reminder of a tribe's diffusion (docs/40).

A tribe's weekly report diffusion (reportconfig, content "report") can remind,
on the morning of a chosen day, the leaders of its squads that have not updated
their reporting since the report was last sent, before the report goes out.
Settings live in the diffusion itself::

    "reminder_enabled": false,     # off until the tribe turns it on
    "reminder_weekday": 3,         # 0 = Monday ... 6 = Sunday (Paris time)
    "reminder_hour": 8, "reminder_minute": 0,
    "reminder_contributors": false,  # the squads' contributors too
    "reminder_text": "",           # an opening line, optional
    "last_reminder_day": ""        # bookkeeping: the day already reminded

* **Not up to date**: no reporting submitted (models.ReportSnapshot) since the
  diffusion's last report actually sent (schedule or "send now"), or in the last
  7 days when it was never sent.
* **Who**: the leader and co-leaders of each such squad (and its contributors when
  asked), one mail per person listing all their squads. The tribe leader is not
  reminded: the evening report tells them who did not update (``late_note``).
* **When**: once a day at most (``last_reminder_day``), and only while the
  diffusion itself is on: the mail names the time the report leaves.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from html import escape

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import ReportSend, Squad, Tribe, utcnow

REMINDER_DEFAULTS = {
    "reminder_enabled": False,
    "reminder_weekday": 3,
    "reminder_hour": 8,
    "reminder_minute": 0,
    "reminder_contributors": False,
    "reminder_text": "",
    "last_reminder_day": "",
}
MAX_TEXT = 2000
# Sends that count as "the report went out" (not a test, not a reminder).
REPORT_TRIGGERS = ("schedule", "now")
WINDOW_DAYS = 7


def clean(cfg: dict) -> None:
    """Clamp the reminder fields of a diffusion in place (reportconfig.normalize)."""
    for k, v in REMINDER_DEFAULTS.items():
        cfg.setdefault(k, v)
    cfg["reminder_enabled"] = bool(cfg["reminder_enabled"])
    cfg["reminder_contributors"] = bool(cfg["reminder_contributors"])
    for k, lo, hi, dflt in (("reminder_weekday", 0, 6, 3), ("reminder_hour", 0, 23, 8),
                            ("reminder_minute", 0, 55, 0)):
        try:
            cfg[k] = max(lo, min(hi, int(cfg[k])))
        except (TypeError, ValueError):
            cfg[k] = dflt
    cfg["reminder_minute"] = cfg["reminder_minute"] // 5 * 5
    cfg["reminder_text"] = str(cfg.get("reminder_text") or "").strip()[:MAX_TEXT]
    cfg["last_reminder_day"] = str(cfg.get("last_reminder_day") or "")


def applies(cfg: dict) -> bool:
    """A reminder belongs to a tribe's weekly report diffusion only."""
    return cfg.get("tribe_id") is not None and (cfg.get("content") or "report") == "report"


def _aware(dt: datetime) -> datetime:
    from datetime import timezone
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def last_report_sent(db: Session, cfg: dict) -> datetime | None:
    """When this diffusion last delivered its report (a mail actually left)."""
    if not cfg.get("id"):
        return None
    at = db.scalar(select(ReportSend.at).where(ReportSend.diffusion_id == int(cfg["id"]),
                                               ReportSend.trigger.in_(REPORT_TRIGGERS),
                                               ReportSend.sent > 0)
                   .order_by(ReportSend.at.desc()).limit(1))
    return _aware(at) if at else None


def cutoff(db: Session, cfg: dict, now: datetime | None = None) -> datetime:
    """Squads that submitted since this moment are up to date."""
    return last_report_sent(db, cfg) or ((now or utcnow()) - timedelta(days=WINDOW_DAYS))


def late_squads(db: Session, cfg: dict, now: datetime | None = None) -> list[dict]:
    """The squads of the diffusion that did not update since ``cutoff``:
    ``{"squad": Squad, "last": datetime | None}``, in the tribe's order."""
    from .status import last_submission
    since = cutoff(db, cfg, now)
    q = select(Squad).where(Squad.tribe_id == cfg["tribe_id"]).order_by(Squad.display_order, Squad.id)
    if cfg.get("squad_ids"):
        q = q.where(Squad.id.in_(cfg["squad_ids"]))
    out = []
    for sq in db.scalars(q).all():
        last = last_submission(sq)
        if last is None or _aware(last) < since:
            out.append({"squad": sq, "last": last})
    return out


def plan(db: Session, cfg: dict, now: datetime | None = None) -> list[dict]:
    """One entry per person to remind: ``{"user", "email", "name", "squads": [...]}``,
    and the squads nobody can be reminded for (no leader with an address) under
    ``"user": None``."""
    people: dict[int, dict] = {}
    orphans = []
    for row in late_squads(db, cfg, now):
        sq = row["squad"]
        who = ([sq.leader] if sq.leader else []) + list(sq.co_leaders)
        if cfg.get("reminder_contributors"):
            who += list(sq.contributors)
        reached = False
        for u in who:
            if u is None or u.status != "active" or not (u.email or "").strip():
                continue
            p = people.setdefault(u.id, {"user": u, "email": u.email.strip(), "name": u.display_name or u.email,
                                         "squads": []})
            if all(r["squad"].id != sq.id for r in p["squads"]):
                p["squads"].append(row)
            reached = True
        if not reached:
            orphans.append(row)
    out = sorted(people.values(), key=lambda p: p["name"].lower())
    if orphans:
        out.append({"user": None, "email": "", "name": "", "squads": orphans})
    return out


def _age(last: datetime | None, now: datetime, lang: str) -> str:
    if last is None:
        return "jamais mise à jour" if lang == "fr" else "never updated"
    days = max(0, (now - _aware(last)).days)
    if lang == "fr":
        return "mise à jour aujourd'hui" if days == 0 else f"dernière mise à jour il y a {days} jour(s)"
    return "updated today" if days == 0 else f"last updated {days} day(s) ago"


def _deadline(cfg: dict, now: datetime, lang: str) -> str | None:
    """When the report leaves, in words: "ce soir à 18h00", "jeudi à 18h00"."""
    from .report import local_now, next_send
    nxt = next_send(cfg, now)
    if nxt is None:
        return None
    hm = f"{nxt.hour:02d}h{nxt.minute:02d}" if lang == "fr" else f"{nxt.hour:02d}:{nxt.minute:02d}"
    today = local_now(now).date()
    if nxt.date() == today:
        return f"aujourd'hui à {hm}" if lang == "fr" else f"today at {hm}"
    days_fr = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
    days_en = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    day = (days_fr if lang == "fr" else days_en)[nxt.weekday()]
    return f"{day} à {hm}" if lang == "fr" else f"{day} at {hm}"


def reminder_mail(db: Session, cfg: dict, person: dict, now: datetime, lang: str) -> tuple[str, str]:
    """Subject and HTML body of the reminder to one person."""
    from .mailbody import app_link, button, footer, layout
    tribe = db.get(Tribe, cfg["tribe_id"])
    when = _deadline(cfg, now, lang)
    fr = lang == "fr"
    if fr:
        subject = (f"Reporting à mettre à jour avant l'envoi de {when}" if when
                   else "Reporting à mettre à jour")
        hello = f"Bonjour {person['name']},"
        intro = (f"Le reporting de la tribe {tribe.name} part {when}. "
                 if when else f"Le reporting de la tribe {tribe.name} part bientôt. ")
        intro += "Ces squads n'ont pas été mises à jour depuis le dernier envoi :"
        outro = "Merci de les mettre à jour avant l'envoi : le mail signale les squads restées sans mise à jour."
        cta = "Mettre à jour le reporting"
    else:
        subject = f"Reporting to update before it is sent {when}" if when else "Reporting to update"
        hello = f"Hello {person['name']},"
        intro = (f"The {tribe.name} report is sent {when}. " if when
                 else f"The {tribe.name} report is sent soon. ")
        intro += "These squads have not been updated since the last report:"
        outro = "Please update them before it is sent: the report lists the squads left without an update."
        cta = "Update the reporting"
    rows = "".join(
        f'<tr><td style="padding:6px 8px;border-bottom:1px solid #E3E8EF;font-weight:600">{escape(r["squad"].name)}</td>'
        f'<td style="padding:6px 8px;border-bottom:1px solid #E3E8EF;color:#6B7C90">{escape(_age(r["last"], now, lang))}</td></tr>'
        for r in person["squads"])
    body = ""
    if cfg.get("reminder_text"):
        body += "".join(f'<p style="margin:0 0 10px">{escape(line)}</p>'
                        for line in cfg["reminder_text"].splitlines() if line.strip())
    body += (f'<p style="margin:0 0 10px">{escape(hello)}</p>'
             f'<p style="margin:0 0 10px">{escape(intro)}</p>'
             f'<table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%">{rows}</table>'
             f'<p style="margin:12px 0 0">{escape(outro)}</p>')
    link = app_link(db, "/saisie")
    if link:
        body += button(link, cta)
    title = "Reporting : relance" if fr else "Reporting: reminder"
    return subject, layout(title, tribe.name, body, footer=footer(lang, "report_reminder"))


def send_reminder(db: Session, smtp: dict, cfg: dict, now: datetime, trigger: str = "reminder") -> dict:
    """Send the reminder of a diffusion now. Logs it in the diffusion's history.
    Returns ``{"sent", "attempted", "failed", "missing"}``; the caller commits."""
    from .mail import last_error, send_email
    from .mailbody import instance_lang
    from .report import log_send
    lang = instance_lang(db)
    sent, attempted, failed, missing = 0, 0, [], []
    for p in plan(db, cfg, now):
        if p["user"] is None:
            missing += [r["squad"].name for r in p["squads"]]
            continue
        attempted += 1
        subject, html = reminder_mail(db, cfg, p, now, lang)
        if send_email(smtp, p["email"], subject, html, html=True, lang=lang):
            sent += 1
        else:
            failed.append(p["name"])
    if attempted or missing:
        log_send(db, cfg["id"], trigger, sent=sent, attempted=attempted, recipients=sent,
                 failed=failed, missing=missing, error=last_error() if failed else None, at=now)
    return {"sent": sent, "attempted": attempted, "failed": failed, "missing": missing}


def send_due_reminders(db: Session, now: datetime | None = None) -> int:
    """Send every reminder that is due. Once a day per diffusion; a reminder past
    its time is sent at the next tick (a server down at 8h00 reminds at 8h05),
    but not once the report itself has gone out that day. Returns the number of
    mails sent."""
    from .modulesconfig import get_modules, is_active
    from .report import local_now
    from .reportconfig import list_diffusions, save_diffusion
    from .smtpconfig import get_smtp
    now = now or utcnow()
    if not is_active(get_modules(db), "review", "weekly_report"):
        return 0
    smtp = get_smtp(db)
    if not smtp.get("enabled"):
        return 0
    local = local_now(now)
    today = local.date().isoformat()
    total = 0
    for cfg in list_diffusions(db):
        if not (applies(cfg) and cfg.get("enabled") and cfg.get("reminder_enabled")):
            continue
        if db.get(Tribe, cfg["tribe_id"]) is None:
            continue
        due = local.replace(hour=cfg["reminder_hour"], minute=cfg["reminder_minute"], second=0, microsecond=0)
        if local.weekday() != cfg["reminder_weekday"] or local < due or cfg.get("last_reminder_day") == today:
            continue
        if cfg.get("last_sent_day") == today:
            continue  # the report already left today: too late to remind
        res = send_reminder(db, smtp, cfg, now)
        if res["attempted"] and not res["sent"]:
            continue  # the mail server refused everything: try again at the next tick
        cfg["last_reminder_day"] = today
        save_diffusion(db, cfg)
        db.commit()
        total += res["sent"]
    return total


def reminded_today(cfg: dict, now: datetime) -> bool:
    from .report import local_now
    return cfg.get("last_reminder_day") == local_now(now).date().isoformat()


def late_note(db: Session, cfg: dict, mail: dict, now: datetime, lang: str) -> str:
    """The line the report puts first when a reminder went out this cycle: the
    squads of this mail still not updated. Empty otherwise."""
    if not (applies(cfg) and cfg.get("reminder_enabled") and cfg.get("id")):
        return ""
    reminded = db.scalar(select(ReportSend.at).where(ReportSend.diffusion_id == int(cfg["id"]),
                                                     ReportSend.trigger == "reminder", ReportSend.sent > 0)
                         .order_by(ReportSend.at.desc()).limit(1))
    last = last_report_sent(db, cfg)
    if reminded is None or (last is not None and _aware(reminded) <= last):
        return ""  # no reminder this cycle: the last one went before the last report
    rows = late_squads(db, cfg, now)
    if mail.get("squad_id"):
        rows = [r for r in rows if r["squad"].id == mail["squad_id"]]
    if not rows:
        return ""
    names = ", ".join(r["squad"].name for r in rows)
    text = (f"Non mises à jour malgré la relance : {names}." if lang == "fr"
            else f"Not updated despite the reminder: {names}.")
    from .mailbody import notice_box
    return notice_box(escape(text))
