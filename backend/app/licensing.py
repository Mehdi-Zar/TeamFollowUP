"""The licence: how many tribes this installation may run, and until when.

The application runs on the customer's infrastructure, with no way to call home.
A licence is therefore a token checked offline: a JSON payload signed with the
publisher's Ed25519 private key (kept off this repository, see
scripts/licence_tool.py), verified against the public keys below.

Token: ``TFU1.<base64url(payload)>.<base64url(signature)>``, the signature
covering the payload bytes. Payload::

    {"id": "L-2026-001", "customer": "ACME", "tribes": 4,
     "issued": "2026-12-01", "expires": "2027-12-31", "grace_days": 30}

``expires`` may be null (no end date). What the licence governs:

* the number of tribes. Creating one beyond it is refused (screen and org
  import); nothing existing is touched if the licence counts fewer than exist;
* the end date. Past it, a grace period (``grace_days``) where everything
  works and the administrator is warned; after it, the application is read-only
  for everyone but the administrator, who can still install a new licence.
  Data is never locked: every read and export stays open.

Without a licence the installation runs one tribe, so a fresh install works and
an upgrade of an installation that predates licences breaks nothing (it can only
not create a new tribe until a licence is installed).

The protection is the contract: the customer controls the servers. This module
keeps everyone within it, it is not meant to resist a determined administrator.
"""
from __future__ import annotations

import base64
import json
from datetime import date, timedelta

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import AppSetting, Tribe

LICENCE_KEY = "licence"
PREFIX = "TFU1"
# Tribes an installation runs without a licence.
FREE_TRIBES = 1
DEFAULT_GRACE_DAYS = 30
# The administrator is warned this many days before the end date.
WARN_DAYS = 30

# Raw Ed25519 public keys (base64), the newest first. Several keys let a key be
# replaced without invalidating the licences already issued.
PUBLIC_KEYS: list[str] = [
    "EuiYhrcS+4kjrkYu1NRjKWeZwAfaYoSqooM007Dunug=",
]

# Turned off by the test suite (conftest), whose fixtures create tribes freely;
# the licence tests turn it back on.
ENFORCED = True


class LicenceError(ValueError):
    """A token that is not a valid licence (format, signature or content)."""


def _b64d(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _date(v, field: str) -> date | None:
    if v is None:
        return None
    try:
        return date.fromisoformat(v)
    except (TypeError, ValueError):
        raise LicenceError(f"Licence invalide : date « {field} » illisible")


def decode(token: str) -> dict:
    """The verified payload of ``token``, or LicenceError."""
    parts = (token or "").strip().split(".")
    if len(parts) != 3 or parts[0] != PREFIX:
        raise LicenceError("Licence invalide : format non reconnu")
    try:
        body, sig = _b64d(parts[1]), _b64d(parts[2])
    except (ValueError, TypeError):
        raise LicenceError("Licence invalide : format non reconnu")
    for key in PUBLIC_KEYS:
        try:
            Ed25519PublicKey.from_public_bytes(base64.b64decode(key)).verify(sig, body)
            break
        except (InvalidSignature, ValueError):
            continue
    else:
        raise LicenceError("Licence invalide : signature incorrecte")
    try:
        data = json.loads(body)
    except ValueError:
        raise LicenceError("Licence invalide : contenu illisible")
    tribes = data.get("tribes")
    if not isinstance(tribes, int) or tribes < 1:
        raise LicenceError("Licence invalide : nombre de tribes manquant")
    _date(data.get("expires"), "expires")
    return data


def _stored(db: Session) -> str | None:
    row = db.get(AppSetting, LICENCE_KEY)
    return row.value if row else None


def tribes_used(db: Session) -> int:
    return int(db.scalar(select(func.count()).select_from(Tribe)) or 0)


def status(db: Session, today: date | None = None) -> dict:
    """What the licence allows and where the installation stands.

    ``state``: ``none`` (no licence), ``valid``, ``expiring`` (end date within
    WARN_DAYS), ``grace`` (past the end date, still working) or ``expired``
    (read-only). ``over_quota`` when more tribes exist than the licence counts.
    """
    today = today or date.today()
    used = tribes_used(db)
    out = {"state": "none", "id": None, "customer": None, "tribes_allowed": FREE_TRIBES,
           "tribes_used": used, "issued": None, "expires": None, "grace_until": None,
           "days_left": None, "over_quota": False, "read_only": False}
    token = _stored(db)
    data = None
    if token:
        try:
            data = decode(token)
        except LicenceError:
            data = None
    if data is not None:
        expires = _date(data.get("expires"), "expires")
        grace = int(data.get("grace_days", DEFAULT_GRACE_DAYS) or 0)
        out.update(id=data.get("id"), customer=data.get("customer"), tribes_allowed=data["tribes"],
                   issued=data.get("issued"), expires=expires.isoformat() if expires else None)
        state = "valid"
        if expires is not None:
            grace_until = expires + timedelta(days=grace)
            out["grace_until"] = grace_until.isoformat()
            out["days_left"] = (expires - today).days
            if today > grace_until:
                state = "expired"
            elif today > expires:
                state = "grace"
            elif (expires - today).days <= WARN_DAYS:
                state = "expiring"
        out["state"] = state
        out["read_only"] = state == "expired"
    out["over_quota"] = used > out["tribes_allowed"]
    return out


def install(db: Session, token: str) -> dict:
    """Verify then store ``token`` (the caller commits). Returns the payload."""
    token = (token or "").strip()
    data = decode(token)
    row = db.get(AppSetting, LICENCE_KEY)
    if row is None:
        db.add(AppSetting(key=LICENCE_KEY, value=token))
    else:
        row.value = token
    db.flush()
    return data


def assert_can_add_tribe(db: Session) -> None:
    """403 when one more tribe would go beyond the licence."""
    if not ENFORCED:
        return
    st = status(db)
    if st["tribes_used"] + 1 > st["tribes_allowed"]:
        raise HTTPException(status_code=403, detail=quota_message(st["tribes_allowed"]))


def quota_message(allowed: int) -> str:
    return f"Licence : {allowed} tribe(s) au maximum. Contactez l'éditeur pour étendre la licence."


EXPIRED_MESSAGE = "Licence expirée : l'application est en lecture seule. Contactez votre administrateur."


def is_read_only(db: Session) -> bool:
    """True after the grace period: writes are refused to everyone but the admin."""
    if not ENFORCED:
        return False
    return status(db)["read_only"]
