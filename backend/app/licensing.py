"""Licences: one per tribe, matched on the tribe's name.

The application runs on the customer's infrastructure, with no way to call home.
A licence is therefore a token checked offline: a JSON payload signed with the
publisher's Ed25519 private key (kept off this repository, see
scripts/licence_tool.py), verified against the public keys below.

Token: ``TFU2.<base64url(payload)>.<base64url(signature)>``, the signature
covering the payload bytes. Payload::

    {"id": "L-20261202-PAIEMENT", "customer": "ACME", "tribe": "Paiement",
     "issued": "2026-12-02", "expires": "2027-12-31", "grace_days": 30}

``expires`` may be null (no end date). What a licence governs:

* the administrator declares as many tribes as they like. A tribe is **open**
  when a licence carries its name (case and spacing aside) and has not ended
  past its grace period;
* a tribe that is not open is a name only: it stays in the lists, so a
  milestone can still depend on it, but its content (squads, OTD, initiatives,
  org chart, posts, Customer Success, Steerco platforms and everything hanging on
  its squads) is hidden from every query and nothing can be written into it.
  Its members cannot work in the application;
* with no open tribe at all, nobody but the administrator can work. An
  installation upgraded from a version without licences is in that case until
  its licences are installed.

The content of a closed tribe is kept, never deleted: installing its licence
brings it back.

The protection is the contract: the customer controls the servers. This module
keeps everyone within it, it is not meant to resist a determined administrator.
"""
from __future__ import annotations

import base64
import json
import pathlib
from datetime import date, timedelta
from functools import lru_cache

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from fastapi import HTTPException
from sqlalchemy import event, or_, select
from sqlalchemy.orm import Session, with_loader_criteria

# Models are imported inside the functions: database.py installs the guard below
# while the models are still being defined.

LICENCES_KEY = "licences"
PREFIX = "TFU2"
DEFAULT_GRACE_DAYS = 30
# The administrator is warned this many days before the end date.
WARN_DAYS = 30
# States in which a licence opens its tribe.
OPEN_STATES = ("valid", "expiring", "grace")

# Raw Ed25519 public keys (base64), the newest first. Several keys let a key be
# replaced without invalidating the licences already issued.
PUBLIC_KEYS: list[str] = [
    "EuiYhrcS+4kjrkYu1NRjKWeZwAfaYoSqooM007Dunug=",
]
# The end-to-end image only: a throwaway key the CI generates and bakes in at build
# time (Dockerfile, LICENCE_TEST_PUBLIC_KEY), so the suite can license its tribes.
# No real image carries this file.
_TEST_KEY = pathlib.Path(__file__).with_name("licence_test_key.txt")
if _TEST_KEY.is_file():
    PUBLIC_KEYS.append(_TEST_KEY.read_text(encoding="utf-8").strip())

# Turned off by the test suite (conftest), whose fixtures create tribes freely;
# the licence tests turn it back on.
ENFORCED = True

# Detail of the 403 a member of a closed tribe gets: the screens show a page
# saying why (frontend AccessPending), not a raw error.
BLOCKED_DETAIL = "licence_missing"


class LicenceError(ValueError):
    """A token that is not a valid licence (format, signature or content)."""


def norm(name: str | None) -> str:
    """The form a tribe name is matched under: case and spacing aside."""
    return " ".join((name or "").split()).casefold()


def _b64d(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _date(v, field: str) -> date | None:
    if v is None:
        return None
    try:
        return date.fromisoformat(v)
    except (TypeError, ValueError):
        raise LicenceError(f"Licence invalide : date « {field} » illisible")


@lru_cache(maxsize=512)
def _verified(token: str) -> str:
    """The JSON of a correctly signed token (cached: every request reads them)."""
    parts = token.split(".")
    if len(parts) != 3 or parts[0] != PREFIX:
        raise LicenceError("Licence invalide : format non reconnu")
    try:
        body, sig = _b64d(parts[1]), _b64d(parts[2])
    except (ValueError, TypeError):
        raise LicenceError("Licence invalide : format non reconnu")
    for key in PUBLIC_KEYS:
        try:
            Ed25519PublicKey.from_public_bytes(base64.b64decode(key)).verify(sig, body)
            return body.decode("utf-8")
        except (InvalidSignature, ValueError):
            continue
    raise LicenceError("Licence invalide : signature incorrecte")


def decode(token: str) -> dict:
    """The verified payload of ``token``, or LicenceError."""
    try:
        data = json.loads(_verified((token or "").strip()))
    except (ValueError, UnicodeDecodeError) as e:
        if isinstance(e, LicenceError):
            raise
        raise LicenceError("Licence invalide : contenu illisible")
    if not isinstance(data, dict) or not norm(data.get("tribe") if isinstance(data.get("tribe"), str) else ""):
        raise LicenceError("Licence invalide : nom de tribe manquant")
    _date(data.get("expires"), "expires")
    return data


# ----- Stored licences --------------------------------------------------------

def _tokens(db: Session) -> dict[str, str]:
    """{normalised tribe name: token} as stored."""
    from .models import AppSetting
    row = db.get(AppSetting, LICENCES_KEY)
    if row is None:
        return {}
    try:
        val = json.loads(row.value)
    except ValueError:
        return {}
    return {k: v for k, v in val.items() if isinstance(v, str)} if isinstance(val, dict) else {}


def _describe(data: dict, today: date) -> dict:
    expires = _date(data.get("expires"), "expires")
    grace = int(data.get("grace_days", DEFAULT_GRACE_DAYS) or 0)
    out = {"id": data.get("id"), "customer": data.get("customer"), "tribe": data.get("tribe"),
           "issued": data.get("issued"), "expires": expires.isoformat() if expires else None,
           "grace_days": grace, "grace_until": None, "days_left": None, "state": "valid"}
    if expires is not None:
        grace_until = expires + timedelta(days=grace)
        out["grace_until"] = grace_until.isoformat()
        out["days_left"] = (expires - today).days
        if today > grace_until:
            out["state"] = "expired"
        elif today > expires:
            out["state"] = "grace"
        elif (expires - today).days <= WARN_DAYS:
            out["state"] = "expiring"
    return out


def licences(db: Session, today: date | None = None) -> dict[str, dict]:
    """{normalised tribe name: licence description} for every valid stored token."""
    today = today or date.today()
    out = {}
    for key, token in _tokens(db).items():
        try:
            out[key] = _describe(decode(token), today)
        except LicenceError:
            continue
    return out


def open_tribe_ids(db: Session, today: date | None = None) -> set[int]:
    """Ids of the tribes a licence currently opens."""
    from .models import Tribe
    lic = licences(db, today)
    return {t.id for t in db.execute(select(Tribe.id, Tribe.name)).all()
            if (d := lic.get(norm(t.name))) and d["state"] in OPEN_STATES}


def status(db: Session, today: date | None = None) -> dict:
    """Every tribe and its licence, plus the licences no tribe carries the name of.

    A tribe's ``state``: ``none`` (no licence), ``valid``, ``expiring`` (end date
    within WARN_DAYS), ``grace`` (past the end date, still open) or ``expired``
    (closed). ``alert`` when the administrator should act.
    """
    from .models import Tribe
    lic = licences(db, today)
    tribes, seen = [], set()
    for t in db.scalars(select(Tribe).order_by(Tribe.display_order, Tribe.id)).all():
        key = norm(t.name)
        d = lic.get(key)
        seen.add(key)
        state = d["state"] if d else "none"
        tribes.append({"id": t.id, "name": t.name, "state": state,
                       "open": state in OPEN_STATES, "licence": d})
    unmatched = [d for k, d in lic.items() if k not in seen]
    open_count = sum(1 for t in tribes if t["open"])
    alert = open_count == 0 or any(t["state"] in ("expiring", "grace", "expired") for t in tribes)
    return {"tribes": tribes, "unmatched": unmatched, "open_count": open_count, "alert": alert}


def install(db: Session, token: str) -> dict:
    """Verify then store ``token`` for its tribe, replacing the previous licence of
    that tribe (a renewal). The caller commits. Returns the payload."""
    from .models import AppSetting
    token = (token or "").strip()
    data = decode(token)
    tokens = _tokens(db)
    tokens[norm(data["tribe"])] = token
    value = json.dumps(tokens, ensure_ascii=False)
    row = db.get(AppSetting, LICENCES_KEY)
    if row is None:
        db.add(AppSetting(key=LICENCES_KEY, value=value))
    else:
        row.value = value
    db.flush()
    return data


def remove(db: Session, tribe_name: str) -> bool:
    """Forget the licence of ``tribe_name`` (one left without its tribe)."""
    from .models import AppSetting
    tokens = _tokens(db)
    if tokens.pop(norm(tribe_name), None) is None:
        return False
    db.get(AppSetting, LICENCES_KEY).value = json.dumps(tokens, ensure_ascii=False)
    db.flush()
    return True


def has_licence(db: Session, tribe_name: str) -> bool:
    return norm(tribe_name) in _tokens(db)


# ----- Enforcement ------------------------------------------------------------

def closed_message(name: str) -> str:
    return f"La tribe « {name} » n'a pas de licence active : rien ne peut y être ajouté."


def assert_tribe_open(db: Session, tribe_id: int | None) -> None:
    """403 when content is about to go into a tribe no licence opens."""
    from .models import Tribe
    if not ENFORCED or tribe_id is None:
        return
    if tribe_id not in open_tribe_ids(db):
        tribe = db.get(Tribe, tribe_id)
        raise HTTPException(status_code=403, detail=closed_message(tribe.name if tribe else str(tribe_id)))


def user_blocked(db: Session, user) -> bool:
    """True when ``user`` may not work: their tribe is closed, or, for an account
    outside any tribe, no tribe is open. The administrator never is."""
    if not ENFORCED or user.role == "admin":
        return False
    opened = open_tribe_ids(db)
    return user.tribe_id not in opened if user.tribe_id is not None else not opened


def scope_session(db: Session) -> None:
    """Hide the content of closed tribes from every query of this session (one
    request). Called once the caller is authenticated."""
    from .models import Squad, Tribe
    if not ENFORCED:
        return
    opened = open_tribe_ids(db)
    closed = [tid for tid in db.scalars(select(Tribe.id)).all() if tid not in opened]
    if not closed:
        db.info.pop("closed_tribes", None)
        return
    squads = list(db.scalars(select(Squad.id).where(Squad.tribe_id.in_(closed))
                             .execution_options(all_tribes=True)).all())
    db.info["closed_tribes"] = (closed, squads)


def _content_models():
    """(model, column, nullable) for each kind of row the closure hides: the rows
    of a tribe, and the rows hanging on one of its squads. A milestone's
    dependency target (RoadmapDependency) is not content: a closed tribe stays a
    valid target, by name."""
    from .database import Base
    from .models import RoadmapDependency, Squad
    out = []
    for mapper in Base.registry.mappers:
        cls = mapper.class_
        if cls is RoadmapDependency or not hasattr(cls, "__table__"):
            continue
        cols = cls.__table__.columns
        if cls is Squad:
            out.append((cls, "tribe_id", False))
        elif cls.__name__ in _TRIBE_CONTENT and "tribe_id" in cols:
            out.append((cls, "tribe_id", cols["tribe_id"].nullable))
        elif "squad_id" in cols:
            out.append((cls, "squad_id", cols["squad_id"].nullable))
    return out


# Rows that belong to a tribe through ``tribe_id``. Not listed, and so never
# hidden: the people (User, Leave), the access and set-up rows of the tribe
# (API keys, leaders, export themes), which the administrator manages.
_TRIBE_CONTENT = {"OrgNode", "Initiative", "Otd", "FeedPost", "Platform", "CsProject"}
_MODELS: list | None = None


def _criteria(cls, column: str, nullable: bool, ids: list[int]):
    col = getattr(cls, column)
    cond = col.not_in(ids)
    return or_(col.is_(None), cond) if nullable else cond


def _on_execute(state) -> None:
    hidden = state.session.info.get("closed_tribes")
    if not hidden or not state.is_select or state.is_column_load \
            or state.execution_options.get("all_tribes"):
        return
    global _MODELS
    if _MODELS is None:
        _MODELS = _content_models()
    closed, squads = hidden
    opts = []
    for cls, column, nullable in _MODELS:
        ids = closed if column == "tribe_id" else squads
        if ids:
            opts.append(with_loader_criteria(cls, _criteria(cls, column, nullable, ids),
                                             include_aliases=True))
    if opts:
        state.statement = state.statement.options(*opts)


def _before_flush(session: Session, flush_context, instances) -> None:
    """Nothing is written into a closed tribe, whatever route writes it."""
    hidden = session.info.get("closed_tribes")
    if not hidden:
        return
    from .models import Squad, Tribe
    global _MODELS
    if _MODELS is None:
        _MODELS = _content_models()
    closed, squads = set(hidden[0]), set(hidden[1])
    kinds = {cls: column for cls, column, _ in _MODELS}
    for obj in list(session.new) + list(session.dirty):
        column = kinds.get(type(obj))
        if column is None:
            continue
        val = getattr(obj, column, None)
        if (column == "tribe_id" and val in closed) or (column == "squad_id" and val in squads):
            with session.no_autoflush:
                tribe_id = val if column == "tribe_id" else session.scalar(
                    select(Squad.tribe_id).where(Squad.id == val).execution_options(all_tribes=True))
                name = session.scalar(select(Tribe.name).where(Tribe.id == tribe_id))
            raise HTTPException(status_code=403, detail=closed_message(name or ""))


def install_guard() -> None:
    """Attach the closure to every Session (idempotent). It only acts on a session
    ``scope_session`` marked."""
    if not event.contains(Session, "do_orm_execute", _on_execute):
        event.listen(Session, "do_orm_execute", _on_execute)
    if not event.contains(Session, "before_flush", _before_flush):
        event.listen(Session, "before_flush", _before_flush)
