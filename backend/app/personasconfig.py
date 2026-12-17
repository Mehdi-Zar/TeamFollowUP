"""Personas & permissions: who can access which app sections.

A *persona* is a role key (the four built-ins admin/tribe_leader/squad_leader/member,
plus any number of admin-created custom personas). Each persona carries a set of
*capabilities* - section-access toggles - that the SPA and a few endpoints enforce.

Stored as one JSON blob in app_settings['personas']. Defaults for the built-ins
mirror the historical hard-coded navigation so behaviour is unchanged out of the box.
"""
import json
import re

from sqlalchemy.orm import Session

from .models import AppSetting

PERSONAS_KEY = "personas"

# Section-access capabilities (the catalog shown in the admin matrix).
# "exports" opens the Studio des exports (docs/35); what one may change there still
# follows the role (exportstore.can_design).
# "steerco" opens the Steerco menu to read (ADR 0018); running it is a designation
# (app/steercoaccess.py), not a capability. Off by default for every persona.
# "customer_success" opens the Customer Success projects to read (ADR 0020), same rule.
CAPABILITIES = ["dashboard", "roadmap", "org", "feed", "reporting", "mysquads", "leaves", "exports",
                "steerco", "customer_success"]
_CAP_SET = set(CAPABILITIES)

BUILTINS = ["admin", "tribe_leader", "squad_leader", "contributor", "member"]

# Every Administration tab, in the order of the admin menu. The admin chooses, per
# persona, which of them it gets (Admin > Personas); the server follows (tabaccess).
# "tribe" is "My tribe" (one's own tribe); "tribes" is the list of all tribes.
ADMIN_TAB_OPTIONS = ["tribes", "tribe", "squads", "users", "personas", "import",
                     "modules", "report", "leaves", "settings", "branding",
                     "auth", "directory", "api", "smtp", "trust",
                     "audit", "moderation", "logs", "data", "ops"]
_DEFAULT_TABS = {"tribe_leader": ["tribe", "users", "leaves", "report"]}
# Tabs that are, by nature, the whole administration: the SSO configuration
# (point the login at another identity provider, map a group to the admin role)
# the trusted authorities (accept any certificate) and the directory (its SCIM
# token creates accounts). Handing one out handed
# out admin; they stay the administrator's and cannot be ticked for a persona.
# "report" (the reports by email) can: a persona holding it sets up the
# diffusions of its own tribe, the Direction's and the change alerts stay the admin's.
# SMTP and logs joined them: their screens hold a stored secret (the SMTP
# password, the export key) and choose where it is sent.
ADMIN_ONLY_TABS = ["auth", "directory", "trust", "smtp", "logs"]


def _clean_tabs(raw) -> list[str]:
    """Known, delegable tabs only, in menu order."""
    raw = set(raw) if isinstance(raw, (list, tuple, set)) else set()
    return [t for t in ADMIN_TAB_OPTIONS if t in raw and t not in ADMIN_ONLY_TABS]


def _default_caps(key: str) -> dict:
    """Capabilities matching the legacy navigation for a built-in role."""
    if key == "admin":
        return {c: True for c in CAPABILITIES}
    caps = {c: False for c in CAPABILITIES}
    # Leave/absence section is visible to everyone by default ("visible par tous").
    if key == "tribe_leader":
        caps.update(dashboard=True, roadmap=True, org=True, feed=True, mysquads=True, leaves=True, exports=True)
    elif key == "squad_leader":
        caps.update(dashboard=True, roadmap=True, org=True, feed=True, reporting=True, mysquads=True, leaves=True)
    elif key == "contributor":
        # The squad's reporting, for the squads they are named contributor of.
        caps.update(dashboard=True, roadmap=True, org=True, feed=True, reporting=True, leaves=True)
    elif key == "member":
        caps.update(dashboard=True, roadmap=True, org=True, feed=True, leaves=True)
    return caps


def _normalize_caps(raw: dict | None) -> dict:
    """Coerce arbitrary input into the full capability set, defaulting to off.

    Security: every capability is present in the result and any missing/unknown
    entry becomes False (deny by default), so a malformed payload can only remove
    access, never silently grant it.
    """
    raw = raw if isinstance(raw, dict) else {}
    return {c: bool(raw.get(c, False)) for c in CAPABILITIES}


def _builtin_personas() -> list[dict]:
    """The four built-in personas with their legacy-equivalent default caps."""
    return [{"key": k, "label": k, "builtin": True, "caps": _default_caps(k),
             "admin_tabs": list(_DEFAULT_TABS.get(k, []))} for k in BUILTINS]


def get_personas(db: Session) -> list[dict]:
    """All personas (built-ins first, then custom), with stored overrides applied."""
    personas = _builtin_personas()
    by_key = {p["key"]: p for p in personas}
    row = db.get(AppSetting, PERSONAS_KEY)
    if row:
        try:
            stored = json.loads(row.value)
        except (json.JSONDecodeError, TypeError):
            stored = []
        for sp in stored if isinstance(stored, list) else []:
            if not isinstance(sp, dict) or not sp.get("key"):
                continue
            key = sp["key"]
            raw = sp.get("caps") if isinstance(sp.get("caps"), dict) else {}
            if key in by_key:
                # Built-in: start from defaults so a newly-added capability keeps
                # its sensible default instead of silently turning off.
                merged = _default_caps(key)
                merged.update({c: bool(v) for c, v in raw.items() if c in _CAP_SET})
                by_key[key]["caps"] = merged
                if sp.get("label"):
                    by_key[key]["label"] = sp["label"]
                if key != "admin" and "admin_tabs" in sp:
                    by_key[key]["admin_tabs"] = _clean_tabs(sp["admin_tabs"])
            else:  # custom persona: unknown/missing caps default to off (safe)
                personas.append({"key": key, "label": sp.get("label") or key,
                                 "builtin": False, "caps": _normalize_caps(raw),
                                 "admin_tabs": _clean_tabs(sp.get("admin_tabs"))})
    return personas


def _slug(label: str) -> str:
    """Turn a free-text label into a stable, filesystem/URL-safe persona key.

    Lowercases and collapses any run of non-alphanumerics to a single underscore;
    falls back to "persona" if nothing usable remains. Callers then de-duplicate.
    """
    s = re.sub(r"[^a-z0-9]+", "_", (label or "").strip().lower()).strip("_")
    return s or "persona"


def set_personas(db: Session, payload: list[dict]) -> list[dict]:
    """Persist personas. Built-ins are kept (caps/label only); custom ones replace.

    payload is the full list of personas as edited in the admin matrix.
    """
    incoming = {p.get("key"): p for p in payload if isinstance(p, dict) and p.get("key")}
    out: list[dict] = []
    seen: set[str] = set()

    # Built-ins always present; take their caps/label from the payload if provided.
    for k in BUILTINS:
        src = incoming.get(k, {})
        if k == "admin":
            tabs = []  # the admin holds every tab, always (admin_tabs_for)
        elif "admin_tabs" in src:
            tabs = _clean_tabs(src.get("admin_tabs"))
        else:
            tabs = list(_DEFAULT_TABS.get(k, []))
        out.append({"key": k, "label": src.get("label") or k, "builtin": True,
                    "caps": _normalize_caps(src.get("caps")) if src else _default_caps(k),
                    "admin_tabs": tabs})
        seen.add(k)

    # Custom personas: validate/unique-ify keys.
    for p in payload if isinstance(payload, list) else []:
        key = p.get("key") if isinstance(p, dict) else None
        if not key or key in BUILTINS or key in seen:
            continue
        key = _slug(key)
        base = key
        i = 2
        while key in seen:
            key = f"{base}_{i}"; i += 1
        seen.add(key)
        out.append({"key": key, "label": (p.get("label") or key), "builtin": False,
                    "caps": _normalize_caps(p.get("caps")), "admin_tabs": _clean_tabs(p.get("admin_tabs"))})

    row = db.get(AppSetting, PERSONAS_KEY)
    value = json.dumps(out)
    if row is None:
        db.add(AppSetting(key=PERSONAS_KEY, value=value))
    else:
        row.value = value
    return out


def persona_caps(db: Session, role_key: str) -> dict:
    """The capability map for a role key; all-False if the persona is gone.

    Denying access to an unknown/deleted persona (rather than raising) is the safe
    default: a user whose custom persona was removed simply loses every section.
    """
    for p in get_personas(db):
        if p["key"] == role_key:
            return p["caps"]
    return {c: False for c in CAPABILITIES}  # unknown/deleted persona → no access


def can(db: Session, user, capability: str) -> bool:
    """True iff the user's persona grants `capability`. The server-side gate.

    This is the authoritative check enforced on protected endpoints; the SPA uses
    the same capabilities only to hide UI. Missing capability → False (deny).
    """
    return bool(user_caps(db, user).get(capability, False))


def user_caps(db: Session, user) -> dict:
    """The persona's capabilities, plus "reporting" for anyone who leads a squad
    or is named its contributor.

    Leading a squad is a job, not a persona: a tribe leader or an admin named at
    the head of a squad must be able to fill in and submit its reporting, whatever
    the persona table says about their role. Same for a contributor.
    """
    caps = dict(persona_caps(db, user.role))
    if not caps.get("reporting") and getattr(user, "id", None) is not None:
        from .deps import contributed_squad_ids, led_squad_ids
        if (db.scalars(led_squad_ids(db, user).limit(1)).first() is not None
                or db.scalars(contributed_squad_ids(db, user).limit(1)).first() is not None):
            caps["reporting"] = True
    # Whoever leads a squad manages it from "Mes squads", whatever their persona.
    if not caps.get("mysquads") and getattr(user, "id", None) is not None:
        from .deps import led_squad_ids
        if db.scalars(led_squad_ids(db, user).limit(1)).first() is not None:
            caps["mysquads"] = True
    return caps


def admin_tabs_for(db: Session, user) -> list[str]:
    """The Administration tabs this user may open: every one for an admin (except
    "tribe", their menu lists all tribes), the ticked ones for any other persona."""
    from .rbac import ADMIN_TABS
    if user.role == "admin":
        return list(ADMIN_TABS["admin"])
    for p in get_personas(db):
        if p["key"] == user.role:
            return [t for t in (p.get("admin_tabs") or []) if t not in ADMIN_ONLY_TABS]
    return []


def valid_role_keys(db: Session) -> set[str]:
    """Set of currently-defined persona keys (built-in + custom).

    Used to validate a role assigned to a user, so a user cannot be pinned to a
    persona that no longer exists.
    """
    return {p["key"] for p in get_personas(db)}
