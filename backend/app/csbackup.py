"""Customer Success backups, part one: the bin and the portable file (ADR 0022, docs/38).

Three protections, from the most likely loss to the least likely:

* **The bin.** Deleting a project moves it to the bin (``deleted_at``); it stays
  there :data:`TRASH_DAYS` days, restorable in one click, then the hourly
  scheduler purges it. A mis-click is by far the most common way to lose a
  project's history.
* **The file.** :func:`build` writes every project, with its journal, its
  points, its contributors and the tribe's settings, into one self-describing
  JSON document. People are written by e-mail, not only by id, so the file can
  be read back into another instance. :func:`plan` says what an import would do
  and :func:`apply` restores the projects picked, one by one: an import never
  rewinds the rest of the application, and never deletes a project that is not
  in the file.
* **The copy elsewhere.** ``app/csbackupgcs.py`` sends that same file to a
  Google Cloud Storage bucket on a schedule.

Projects are matched on ``uid``, a UUID given at creation and carried by the
file: restoring a project replaces it instead of adding a duplicate.
"""
from __future__ import annotations

import gzip
import hashlib
import io
import json
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy.orm import Session

from . import csconfig
from .models import (AppSetting, CsBillingLine, CsContributor, CsExpense, CsItem, CsJournalEntry, CsLeader,
                     CsProject, Tribe, User)

FORMAT = "teamfollowup.customer-success"
# 2: the finances (the schedule, the expenses, the days, the tribe's figures).
# A version 1 file still reads: its price becomes one instalment.
SCHEMA_VERSION = 2
TRASH_DAYS = 30

# What a file may weigh: a tribe's projects are a few hundred KB at most.
MAX_FILE = 20 * 1024 * 1024
MAX_UNPACKED = 200 * 1024 * 1024

# The fields of the project card, as the API takes them (routers/cs.py _apply).
PROJECT_FIELDS = ("title", "client", "requesters", "stage", "health", "planned_delivery",
                  "actual_delivery", "build_amount", "billing", "discount_value", "discount_kind",
                  "cost_code", "links", "notes")


class BackupFileError(ValueError):
    """A file that cannot be read back, with a message fit for the screen."""


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(d: datetime | None) -> datetime | None:
    if d is None:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


# --------------------------------------------------------------------------
# The bin
# --------------------------------------------------------------------------

def purge_date(deleted_at: datetime | None) -> date | None:
    """The day a project deleted at ``deleted_at`` leaves the bin for good."""
    d = _aware(deleted_at)
    return (d + timedelta(days=TRASH_DAYS)).date() if d else None


def purge_trash(db: Session, now: datetime | None = None) -> int:
    """Erase the projects that have been in the bin longer than TRASH_DAYS. No commit."""
    limit = (now or _now()) - timedelta(days=TRASH_DAYS)
    doomed = db.query(CsProject).filter(CsProject.deleted_at.isnot(None),
                                        CsProject.deleted_at < limit).all()
    for p in doomed:
        db.delete(p)
    return len(doomed)


# --------------------------------------------------------------------------
# Writing the file
# --------------------------------------------------------------------------

def _iso(v) -> str | None:
    if v is None:
        return None
    if isinstance(v, datetime):
        return _aware(v).isoformat()
    return v.isoformat()


def _num(v) -> str | None:
    """A money amount as a string ("1234.50"): no float rounding on the way back."""
    if v is None:
        return None
    return str(Decimal(str(v)).quantize(Decimal("0.01")))


def project_doc(p: CsProject, emails: dict[int, str]) -> dict:
    """One project as the file holds it."""
    def who(uid):
        return emails.get(uid) if uid else None
    journal = sorted(p.journal, key=lambda e: (e.entry_date, _aware(e.created_at) or _now(), e.id or 0))
    return {
        "uid": p.uid,
        "id": p.id,
        "title": p.title, "client": p.client, "requesters": p.requesters,
        "stage": p.stage, "health": p.health,
        "planned_delivery": _iso(p.planned_delivery), "actual_delivery": _iso(p.actual_delivery),
        "build_amount": _num(p.build_amount), "billing": p.billing,
        "discount_value": _num(p.discount_value), "discount_kind": p.discount_kind,
        "cost_code": p.cost_code, "links": list(p.links or []), "notes": p.notes,
        "created_at": _iso(p.created_at), "updated_at": _iso(p.updated_at),
        "created_by": who(p.created_by_user_id),
        "deleted_at": _iso(p.deleted_at), "deleted_by": who(p.deleted_by_user_id),
        "contributors": sorted(e for e in (who(c.user_id) for c in p.contributors) if e),
        "journal": [{"date": _iso(e.entry_date), "kind": e.kind, "people": e.people, "text": e.text,
                     "links": list(e.links or []), "in_recap": bool(e.in_recap),
                     "created_at": _iso(e.created_at), "created_by": who(e.created_by_user_id)}
                    for e in journal],
        "items": [{"kind": i.kind, "label": i.label, "owner": i.owner, "due": _iso(i.due),
                   "opened_on": _iso(i.opened_on), "done": bool(i.done), "done_on": _iso(i.done_on),
                   "created_at": _iso(i.created_at)}
                  for i in sorted(p.items, key=lambda i: i.id or 0)],
        "days_estimated": _num(p.days_estimated), "days_spent": _num(p.days_spent),
        "billing_lines": [{"kind": l.kind, "label": l.label, "amount": _num(l.amount),
                           "planned_on": _iso(l.planned_on), "status": l.status,
                           "invoiced_on": _iso(l.invoiced_on), "paid_on": _iso(l.paid_on),
                           "invoice_ref": l.invoice_ref}
                          for l in sorted(p.billing_lines, key=lambda l: l.id or 0)],
        "expenses": [{"label": e.label, "amount": _num(e.amount), "spent_on": _iso(e.spent_on)}
                     for e in sorted(p.expenses, key=lambda e: e.id or 0)],
    }


def _emails(db: Session) -> dict[int, str]:
    return {u.id: u.email for u in db.query(User).all() if u.email}


def content_hash(doc: dict) -> str:
    """SHA-256 of what the file says, leaving out when it was written: two exports
    of unchanged data share it, which is how the scheduler skips a needless upload."""
    body = {k: v for k, v in doc.items() if k not in ("exported_at", "sha256", "app_version")}
    raw = json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def build(db: Session, tribe_ids: list[int] | None = None) -> dict:
    """Every Customer Success project of these tribes (all of them by default),
    the bin included, with each tribe's settings and CS leaders."""
    from .ops import APP_VERSION
    emails = _emails(db)
    q = db.query(Tribe)
    if tribe_ids is not None:
        q = q.filter(Tribe.id.in_(tribe_ids or [-1]))
    tribes, counts = [], {"tribes": 0, "projects": 0, "in_bin": 0, "journal": 0, "items": 0}
    for t in q.order_by(Tribe.id).all():
        projects = (db.query(CsProject).filter(CsProject.tribe_id == t.id)
                    .order_by(CsProject.id).all())
        leaders = db.query(CsLeader).filter(CsLeader.tribe_id == t.id).order_by(CsLeader.id).all()
        if not projects and not leaders and tribe_ids is None:
            continue
        cfg = csconfig.get(db, t.id)
        docs = [project_doc(p, emails) for p in projects]
        from . import csfinance
        tribes.append({
            "id": t.id, "name": t.name,
            "settings": {"stages": cfg["stages"], "stale_days": cfg["stale_days"],
                         "recap_intro": cfg["recap_intro"]},
            "finance": csfinance.get_settings(db, t.id),
            "leaders": [{"email": emails.get(r.user_id), "excluded": bool(r.excluded),
                         "kind": r.kind or "leader"}
                        for r in leaders if emails.get(r.user_id)],
            "projects": docs,
        })
        counts["tribes"] += 1
        counts["projects"] += len(docs)
        counts["in_bin"] += sum(1 for d in docs if d["deleted_at"])
        counts["journal"] += sum(len(d["journal"]) for d in docs)
        counts["items"] += sum(len(d["items"]) for d in docs)
    doc = {"format": FORMAT, "schema_version": SCHEMA_VERSION, "app_version": APP_VERSION,
           "exported_at": _now().isoformat(), "counts": counts, "tribes": tribes}
    doc["sha256"] = content_hash(doc)
    return doc


def pack(doc: dict) -> bytes:
    """The file's bytes: pretty JSON (readable by a person), gzipped. ``mtime=0``
    so the same content always gives the same bytes."""
    raw = json.dumps(doc, ensure_ascii=False, indent=1).encode("utf-8")
    return gzip.compress(raw, mtime=0)


def filename(doc: dict, scope: str = "") -> str:
    stamp = (doc.get("exported_at") or "")[:19].replace(":", "").replace("-", "")
    tail = f"-{scope}" if scope else ""
    return f"customer-success{tail}-{stamp}.json.gz"


# --------------------------------------------------------------------------
# Reading it back
# --------------------------------------------------------------------------

def unpack(raw: bytes) -> dict:
    """Parse a file (gzipped or plain JSON) and check it is one of ours."""
    if len(raw) > MAX_FILE:
        raise BackupFileError("Fichier trop volumineux (20 Mo au plus)")
    if raw[:2] == b"\x1f\x8b":
        out = io.BytesIO()
        try:
            with gzip.GzipFile(fileobj=io.BytesIO(raw)) as gz:
                while True:
                    chunk = gz.read(1024 * 1024)
                    if not chunk:
                        break
                    out.write(chunk)
                    if out.tell() > MAX_UNPACKED:
                        raise BackupFileError("Fichier trop volumineux une fois décompressé")
        except (OSError, EOFError):
            raise BackupFileError("Archive gzip illisible ou tronquée")
        raw = out.getvalue()
    try:
        doc = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise BackupFileError(f"JSON illisible : {exc}")
    if not isinstance(doc, dict) or doc.get("format") != FORMAT:
        raise BackupFileError("Ce fichier n'est pas une sauvegarde Customer Success")
    try:
        version = int(doc.get("schema_version"))
    except (TypeError, ValueError):
        raise BackupFileError("Version de format absente")
    if version > SCHEMA_VERSION:
        raise BackupFileError("Ce fichier vient d'une version plus récente de l'application")
    if not isinstance(doc.get("tribes"), list):
        raise BackupFileError("Ce fichier ne contient aucune tribe")
    return doc


def integrity(doc: dict) -> str:
    """ok: the content matches its checksum; altered: it was edited (or damaged)
    since it was written; missing: no checksum to compare with."""
    if not doc.get("sha256"):
        return "missing"
    return "ok" if content_hash(doc) == doc["sha256"] else "altered"


def _section(doc: dict, tribe: Tribe) -> dict:
    """The part of the file that belongs to this tribe: same id and name, else
    the same name, else the only tribe of the file."""
    sections = [s for s in doc["tribes"] if isinstance(s, dict)]
    for s in sections:
        if s.get("id") == tribe.id and s.get("name") == tribe.name:
            return s
    name = (tribe.name or "").strip().lower()
    for s in sections:
        if str(s.get("name") or "").strip().lower() == name:
            return s
    if len(sections) == 1:
        return sections[0]
    names = ", ".join(str(s.get("name")) for s in sections) or "aucune"
    raise BackupFileError(f"Ce fichier ne contient pas la tribe {tribe.name} (tribes du fichier : {names})")


_NOT_COMPARED = ("id", "updated_at", "deleted_at", "deleted_by")


def _comparable(d: dict, keys=None) -> dict:
    return {k: v for k, v in d.items() if k not in _NOT_COMPARED and (keys is None or k in keys)}


def _projects_of(section: dict) -> list[dict]:
    out, seen = [], set()
    for d in section.get("projects") or []:
        if isinstance(d, dict) and d.get("uid") and d["uid"] not in seen:
            seen.add(d["uid"])
            out.append(d)
    return out


def plan(db: Session, doc: dict, tid: int) -> dict:
    """What importing this file into tribe ``tid`` would do, project by project.

    ``action``: create (not here), restore (here, but in the bin), replace (here,
    different), same (here, identical), conflict (belongs to another tribe:
    never touched). ``default`` is the suggested tick: what is missing here,
    never what would overwrite more recent work.
    """
    tribe = db.get(Tribe, tid)
    section = _section(doc, tribe)
    emails = _emails(db)
    cfg = csconfig.get(db, tid)
    known = set(csconfig.stage_keys(cfg))
    file_stages = {s.get("key"): s for s in (section.get("settings") or {}).get("stages") or []
                   if isinstance(s, dict)}
    rows, missing = [], set()
    for d in _projects_of(section):
        cur = db.query(CsProject).filter(CsProject.uid == d["uid"]).one_or_none()
        changes: list[str] = []
        if cur is None:
            action = "create"
        elif cur.tribe_id != tid:
            action = "conflict"
        else:
            # Only what the file holds: an older file has no finances to compare.
            theirs = _comparable(d)
            mine = _comparable(project_doc(cur, emails), set(theirs))
            changes = sorted(k for k in set(mine) | set(theirs) if mine.get(k) != theirs.get(k))
            if cur.deleted_at is not None:
                action = "restore"
            else:
                action = "replace" if changes else "same"
        if d.get("stage") not in known:
            missing.add(d.get("stage"))
        rows.append({
            "uid": d["uid"], "title": d.get("title"), "client": d.get("client"),
            "stage": d.get("stage"), "updated_at": d.get("updated_at"),
            "journal": len(d.get("journal") or []), "items": len(d.get("items") or []),
            "in_bin_in_file": bool(d.get("deleted_at")),
            "action": action, "changes": changes,
            "current": None if cur is None or action == "conflict" else {
                "id": cur.id, "updated_at": _iso(cur.updated_at),
                "journal": len(cur.journal), "items": len(cur.items)},
            "default": action in ("create", "restore") and not d.get("deleted_at"),
        })
    return {
        "tribe": {"id": tribe.id, "name": tribe.name},
        "source": {"tribe": section.get("name"), "exported_at": doc.get("exported_at"),
                   "app_version": doc.get("app_version"), "schema_version": doc.get("schema_version"),
                   "integrity": integrity(doc)},
        "projects": rows,
        "stages_missing": sorted(
            (file_stages.get(k) or {}).get("label") or str(k) for k in missing if k),
    }


def _parse_dt(v) -> datetime | None:
    if not v:
        return None
    try:
        return _aware(datetime.fromisoformat(str(v)))
    except ValueError:
        return None


def _parse_d(v) -> date | None:
    if not v:
        return None
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


def apply(db: Session, user: User, doc: dict, tid: int, uids: list[str]) -> dict:
    """Restore the projects ``uids`` of the file into tribe ``tid``. No commit.

    Each project is checked whole before anything is written: a project with a
    bad value is skipped with its reason, the others go through. A restored
    project gets back its card, its journal (dates and authors included), its
    points and its contributors, and leaves the bin if it was there. People are
    found by e-mail; somebody unknown here is reported, not invented.
    """
    from fastapi import HTTPException
    from .routers import cs as api

    tribe = db.get(Tribe, tid)
    section = _section(doc, tribe)
    wanted = [d for d in _projects_of(section) if d["uid"] in set(uids)]
    by_email = {u.email.lower(): u for u in db.query(User).all() if u.email}
    now = _now()
    report = {"created": [], "replaced": [], "restored": [], "skipped": [], "warnings": [],
              "stages_added": []}

    # Stages the file's projects use and this tribe no longer has: taken from the
    # file's settings, so the restored projects land where they were.
    cfg = csconfig.get(db, tid)
    known = set(csconfig.stage_keys(cfg))
    file_stages = [s for s in (section.get("settings") or {}).get("stages") or [] if isinstance(s, dict)]
    need = {d.get("stage") for d in wanted} - known
    add = [s for s in file_stages if s.get("key") in need]
    if add:
        cfg = csconfig.save(db, tid, {"stages": cfg["stages"] + add})
        report["stages_added"] = [s.get("label") or s.get("key") for s in add]
        known = set(csconfig.stage_keys(cfg))

    def user_of(email, what: str, title: str) -> User | None:
        if not email:
            return None
        u = by_email.get(str(email).lower())
        if u is None:
            report["warnings"].append(f"{title} : {what} {email} inconnu ici, laissé vide")
        return u

    for d in wanted:
        title = str(d.get("title") or d["uid"])
        cur = db.query(CsProject).filter(CsProject.uid == d["uid"]).one_or_none()
        if cur is not None and cur.tribe_id != tid:
            report["skipped"].append({"title": title, "reason": "appartient à une autre tribe"})
            continue
        payload = {f: d.get(f) for f in PROJECT_FIELDS if f in d}
        if payload.get("stage") not in known:
            payload["stage"] = cfg["stages"][0]["key"]
        payload["links"] = payload.get("links") or []
        # Everything is checked on detached objects first: a bad value leaves the
        # project as it is instead of half restored.
        try:
            probe = CsProject(tribe_id=tid, title="", stage=cfg["stages"][0]["key"], links=[],
                              billing="todo", discount_kind="pct")
            api._apply(db, probe, payload, cfg)
            if not probe.title:
                raise HTTPException(status_code=400, detail="Le projet doit avoir un titre")
            entries = []
            for j in d.get("journal") or []:
                e = CsJournalEntry(links=[])
                api._apply_entry(e, {k: j.get(k) for k in ("kind", "date", "people", "text", "links", "in_recap")
                                     if k in j}, creating=True)
                e.created_at = _parse_dt(j.get("created_at")) or now
                e.created_by_user_id = getattr(user_of(j.get("created_by"), "l'auteur", title), "id", None)
                entries.append(e)
            items = []
            for i in d.get("items") or []:
                it = CsItem(done=False)
                api._apply_item(it, {k: i.get(k) for k in ("kind", "label", "owner", "due", "opened_on", "done")
                                     if k in i}, creating=True)
                if it.done:
                    it.done_on = _parse_d(i.get("done_on")) or it.done_on
                it.created_at = _parse_dt(i.get("created_at")) or now
                items.append(it)
            lines = [_line(x) for x in d.get("billing_lines") or [] if isinstance(x, dict)]
            expenses = [_expense(x) for x in d.get("expenses") or [] if isinstance(x, dict)]
            days = {k: api._amount(d.get(k)) for k in ("days_estimated", "days_spent")}
        except HTTPException as exc:
            report["skipped"].append({"title": title, "reason": str(exc.detail)})
            continue

        if cur is None:
            p = CsProject(tribe_id=tid, uid=d["uid"], title="", stage=cfg["stages"][0]["key"], links=[])
            db.add(p)
            kind = "created"
        else:
            p = cur
            kind = "restored" if cur.deleted_at is not None else "replaced"
        api._apply(db, p, payload, cfg)
        p.created_at = _parse_dt(d.get("created_at")) or p.created_at or now
        p.created_by_user_id = getattr(user_of(d.get("created_by"), "le créateur", title), "id", None)
        p.deleted_at = None
        p.deleted_by_user_id = None
        p.updated_at = now
        p.journal = entries
        p.items = items
        p.days_estimated, p.days_spent = days["days_estimated"], days["days_spent"]
        p.expenses = expenses
        if "billing_lines" in d:
            p.billing_lines = lines
        else:
            # A version 1 file: its price and billing status make one instalment.
            from .csfinance import sync_build
            p.billing_lines = []
            sync_build(p, None, p.billing)
        _restore_contributors(db, user, p, d.get("contributors") or [], by_email, report, title)
        report[kind].append(title)
    _restore_finance_settings(db, tid, section)
    db.flush()
    # One line per unknown person and project, not one per journal entry.
    report["warnings"] = list(dict.fromkeys(report["warnings"]))
    return report


def _restore_contributors(db: Session, user: User, p: CsProject, emails: list, by_email: dict,
                          report: dict, title: str) -> None:
    """The file's contributors who are active here (and, for anyone but the
    administrator, members of the tribe), keeping the rows already there."""
    wanted: list[int] = []
    for email in emails:
        u = by_email.get(str(email).lower())
        if u is None or (u.status or "active") != "active":
            report["warnings"].append(f"{title} : contributeur {email} inconnu ou inactif ici, non repris")
            continue
        if user.role != "admin" and u.tribe_id != p.tribe_id:
            report["warnings"].append(f"{title} : contributeur {email} hors de la tribe, non repris")
            continue
        if u.id not in wanted:
            wanted.append(u.id)
    have = {c.user_id: c for c in p.contributors}
    for uid, row in have.items():
        if uid not in wanted:
            p.contributors.remove(row)
    for uid in wanted:
        if uid not in have:
            p.contributors.append(CsContributor(user_id=uid, created_at=_now()))


def _line(x: dict) -> CsBillingLine:
    """One instalment of the file, checked as the API checks it."""
    from .routers import csfinance as api
    line = CsBillingLine()
    api._apply_line(line, {k: x.get(k) for k in ("kind", "label", "amount", "planned_on", "status",
                                                 "invoiced_on", "paid_on", "invoice_ref") if k in x},
                    creating=True)
    return line


def _expense(x: dict) -> CsExpense:
    from .routers import csfinance as api
    e = CsExpense()
    api._apply_expense(e, {k: x.get(k) for k in ("label", "amount", "spent_on") if k in x}, creating=True)
    return e


def _restore_finance_settings(db: Session, tid: int, section: dict) -> None:
    """The file's day rate and yearly figures, when this tribe has none yet:
    a restore never overwrites figures typed here since."""
    from . import csfinance
    if isinstance(section.get("finance"), dict) and db.get(AppSetting, csfinance._key(tid)) is None:
        csfinance.save_settings(db, tid, csfinance.normalize(section["finance"]))
