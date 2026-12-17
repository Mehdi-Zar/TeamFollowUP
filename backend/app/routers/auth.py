"""Authentication router: local password login, OIDC & SAML SSO, impersonation.

Owns every way a user obtains (or drops) a session cookie:

  * ``/login``: local email+password, with a per-IP brute-force throttle;
  * ``/oidc/*`` and ``/saml/*``: SSO login/callback flows;
  * ``/me`` and ``/me/permissions``: the identity + capability payload the SPA
    reads to decide what to render;
  * ``/impersonate`` / ``/stop-impersonation``: admin "view as" simulation.

The shared ``_provision`` function implements just-in-time (JIT) provisioning for
SSO: it creates or updates the local account behind an IdP identity while
enforcing the account lifecycle (pending/active/disabled), the email-domain gate
and the IdP-group→role remap. See docs/05-security.md.
"""
import logging
import time
from collections import defaultdict, deque

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..authconfig import (email_domain_allowed, get_auth_config, login_screen,
                          role_from_groups)
from ..config import settings
from ..database import get_db
from ..deps import get_current_user, get_current_user_any_status, record_audit
from ..memberlink import link_members_to, looks_unnamed, person_name
from ..models import User, utcnow
from ..schemas import AuthConfig, LoginIn, MeOut, UserOut
from ..security import bump_session, burn_verify_time, create_session_token, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])
log = logging.getLogger("trt.auth")


def _set_session(response: Response, user: User, impersonator: User | None = None,
                 read_only: bool = False) -> None:
    """Issue the signed session cookie for ``user``.

    The token carries the account's session version (revoked by logout and by a
    password/role/status change). ``impersonator`` is embedded when an admin is
    viewing the app as someone else, so the real actor is still recoverable and
    the simulation ends with the admin's own session. The cookie is HttpOnly (no
    JS access, mitigates XSS token theft) and its SameSite/Secure flags come from
    settings.
    """
    token = create_session_token(
        user.id, impersonator.id if impersonator else None,
        session_version=user.session_version or 0,
        impersonator_version=(impersonator.session_version or 0) if impersonator else 0,
        read_only=read_only and impersonator is not None)
    from ..security import IMPERSONATION_MAX_AGE_SECONDS
    max_age = settings.session_max_age_seconds
    if impersonator is not None:
        max_age = min(max_age, IMPERSONATION_MAX_AGE_SECONDS)
    response.set_cookie(
        key=settings.session_cookie,
        value=token,
        max_age=max_age,
        httponly=True,
        samesite=settings.cookie_samesite,
        secure=settings.cookie_secure,
    )


# In-memory login throttle (single-replica; see ADR-0009 for scale): failures
# per client IP and, separately, per account, so changing IP (or forging a
# forwarded header) does not buy more guesses on one account.
_login_failures: dict[str, deque] = defaultdict(deque)
_account_failures: dict[str, deque] = defaultdict(deque)
# Bound on the number of tracked keys: an attacker cycling random IPs or emails
# must not grow the dictionaries without limit.
_MAX_TRACKED = 10_000


def _count_login(outcome: str) -> None:
    """Record a login outcome for Prometheus, without ever breaking the login.

    Metrics are optional (METRICS_ENABLED=false) and must never be the reason an
    authentication request fails, hence the guard and the bare except.
    """
    try:
        if settings.metrics_enabled:
            from ..metrics import logins_total
            logins_total.labels(outcome=outcome).inc()
    except Exception:
        pass


def _client_ip(request: Request) -> str:
    """Best-effort client IP for throttling.

    Reads the raw X-Forwarded-For header and takes the entry just before the
    TRUSTED_PROXY_HOPS entries our own proxies appended (default 1: a GCP ALB
    writes "<what the client sent>, <client-ip>, <lb-ip>", so the client is the
    second-to-last entry). Everything further left is whatever the client wrote
    and is never trusted: a new fake address with every guess would reset the
    per-IP budget.

    request.client is NOT combined with this: uvicorn runs with
    forwarded_allow_ips="*" (app/server.py), so it has already replaced
    request.client.host with the FIRST X-Forwarded-For entry, the
    client-controlled one. Only when the header is absent or shorter than the
    trusted hops (no proxy in front, a laptop, a test) do we fall back to
    request.client.host. Only used as a rate-limit key, not for authz; the
    per-account counter holds whatever this returns.
    """
    hops_trusted = max(0, int(settings.trusted_proxy_hops or 0))
    xff = request.headers.get("x-forwarded-for")
    if xff:
        hops = [h.strip() for h in xff.split(",") if h.strip()]
        if len(hops) > hops_trusted:
            return hops[-1 - hops_trusted]
    return request.client.host if request.client else "unknown"


def _prune(table: dict[str, deque], now: float) -> None:
    """Drop expired failures and, past the size bound, the oldest keys."""
    window = settings.login_window_seconds
    if len(table) < _MAX_TRACKED:
        return
    for key in list(table.keys()):
        q = table[key]
        while q and now - q[0] > window:
            q.popleft()
        if not q:
            del table[key]
    while len(table) >= _MAX_TRACKED:
        table.pop(next(iter(table)))


def _too_many(q: deque, now: float) -> bool:
    while q and now - q[0] > settings.login_window_seconds:
        q.popleft()
    return len(q) >= settings.login_max_attempts


def _check_login_rate(ip: str, account: str = "") -> None:
    """Sliding-window brute-force guard: 429 once an IP, or an account, exceeds
    the failure budget within the window. ``login_max_attempts <= 0`` disables
    the throttle entirely.
    """
    if settings.login_max_attempts <= 0:
        return
    now = time.time()
    if (ip in _login_failures and _too_many(_login_failures[ip], now)) or (
            account and account in _account_failures and _too_many(_account_failures[account], now)):
        _count_login("throttled")
        raise HTTPException(status_code=429, detail="Trop de tentatives de connexion. Réessayez plus tard.")


def _record_failure(ip: str, account: str) -> None:
    now = time.time()
    _prune(_login_failures, now)
    _prune(_account_failures, now)
    _login_failures[ip].append(now)
    if account:
        _account_failures[account].append(now)


@router.get("/config", response_model=AuthConfig)
def auth_config(request: Request, k: str | None = None, db: Session = Depends(get_db)):
    """Public sign-in config: what the page offers, in which order, how it reads.

    ``k`` is the secret link's token. It is compared here (constant-time) rather
    than returned, so the page can be told "the local form opens" without the
    token ever leaving the server. Hiding that form is discoverability, not access
    control: ``POST /login`` keeps working for the break-glass account, guarded by
    the per-IP throttle."""
    cfg = get_auth_config(db, request)
    screen = login_screen(cfg, k)
    return AuthConfig(oidc_enabled=bool(cfg["oidc_enabled"]), saml_enabled=bool(cfg["saml_enabled"]),
                      intro=screen["intro"], methods=screen["methods"],
                      password_mode=screen["password_mode"])


@router.post("/login", response_model=UserOut)
def login(payload: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    """Local password login: verify credentials, enforce lifecycle, set session.

    Security notes:
      * Wrong email, no local password, or a bad password all yield the same
        generic 401 (no user-enumeration) and count as a throttled failure.
      * A "disabled" (revoked) account is refused with 403 even with correct
        credentials.
      * A successful login clears the IP's throttle counter and is audited (the
        break-glass account gets a distinct action for traceability).
    """
    ip = _client_ip(request)
    account = payload.email.lower().strip()
    _check_login_rate(ip, account)
    user = db.scalar(select(User).where(User.email == account))
    if user is None or not user.password_hash:
        # Same cost as a real check: an unknown email must not answer faster.
        burn_verify_time(payload.password)
        ok = False
    else:
        ok = verify_password(payload.password, user.password_hash)
    if not ok:
        # Uniform failure path: do not reveal which of the three conditions failed.
        _record_failure(ip, account)
        _count_login("failure")
        raise HTTPException(status_code=401, detail="Identifiants invalides")
    if user.status == "disabled":
        raise HTTPException(status_code=403, detail="Votre accès à cette application a été révoqué.")
    _login_failures.pop(ip, None)  # reset throttle on success
    _account_failures.pop(account, None)
    _count_login("success")
    user.last_login_at = utcnow()
    link_members_to(db, user)  # members added by email before the account existed
    record_audit(db, user.id, "login.breakglass" if user.is_break_glass else "login.local",
                 entity="user", entity_id=user.id, detail={"email": user.email})
    db.commit()
    _set_session(response, user)
    return user


@router.post("/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    """Clear the session cookie AND revoke the token server-side: the account's
    session version moves, so a copy of the cookie (stolen, cached) no longer
    works. During a simulation, the admin's version moves (their simulation
    token ends); the simulated person keeps their own sessions."""
    from ..security import decode_session_claims
    claims = decode_session_claims(request.cookies.get(settings.session_cookie) or "")
    if claims is not None:
        target = db.get(User, claims["imp"] if claims["imp"] is not None else claims["sub"])
        if target is not None:
            bump_session(target)
            db.commit()
    response.delete_cookie(settings.session_cookie)
    return {"ok": True}


@router.get("/me", response_model=MeOut)
def me(db: Session = Depends(get_db), user: User = Depends(get_current_user_any_status)):
    # Returns even for pending/disabled accounts so the SPA can show the
    # "access pending / revoked" screen instead of a hard 401. Same for a member
    # of a tribe no licence opens (licensing.py), told so by `licence_blocked`.
    from ..licensing import user_blocked
    out = MeOut.model_validate(user)
    out.licence_blocked = user_blocked(db, user)
    return out


@router.get("/me/permissions")
def my_permissions(request: Request, db: Session = Depends(get_db), user: User = Depends(get_current_user_any_status)):
    """The SPA's authorization map: role permissions + persona capabilities +
    access-review status + impersonation context.

    Uses ``_any_status`` so even a pending/disabled user gets a coherent (locked-
    down) payload rather than a 401. Capabilities gate section visibility client-
    side (and are re-checked server-side on the corresponding endpoints).
    """
    from ..rbac import permissions_payload
    from ..personasconfig import user_caps, get_personas
    payload = permissions_payload(user, db)
    # Persona capabilities drive section access in the SPA (and a few endpoints).
    payload["capabilities"] = user_caps(db, user)
    # The names of the custom personas, so a role key never shows raw on screen.
    payload["persona_labels"] = {p["key"]: p["label"] for p in get_personas(db) if not p.get("builtin")}
    # Access-request queue: who may review, and how many are pending.
    from ..access import can_review_access, pending_count
    payload["can_review_access"] = can_review_access(user)
    payload["pending_access_count"] = pending_count(db, user)
    # Admins may assign any persona (built-in or custom); others keep their subset.
    if user.role == "admin":
        payload["assignable_roles"] = [p["key"] for p in get_personas(db)]
    # Security alerts shown to administrators on every page until fixed (the Ops
    # screen listed them, where nobody looked).
    imp_id = getattr(request.state, "impersonator_id", None)
    if user.role == "admin" or imp_id is not None:
        from ..ops import secret_key_is_weak
        payload["security_alerts"] = ["secret_key"] if secret_key_is_weak() else []
    # Impersonation context, so the SPA can show the "viewing as" banner.
    payload["impersonating"] = imp_id is not None
    payload["viewing_as"] = user.display_name if imp_id is not None else None
    # "read": view as (nothing written), "act": act as (writes under their name).
    payload["impersonation_mode"] = (("read" if getattr(request.state, "read_only", False) else "act")
                                     if imp_id is not None else None)
    if imp_id is not None:
        admin = db.get(User, imp_id)
        payload["impersonator_name"] = admin.display_name if admin else None
    return payload


def _admin_or_simulating(request: Request, user: User = Depends(get_current_user)) -> User:
    """An administrator, or a simulation in progress: the real admin behind it was
    checked (still an active admin, same session) when the session was read, so
    they may switch the person or the mode without leaving first."""
    if user.role == "admin" or getattr(request.state, "impersonator_id", None) is not None:
        return user
    raise HTTPException(status_code=403, detail="Accès réservé aux administrateurs")


@router.post("/impersonate", response_model=UserOut)
def impersonate(payload: dict, response: Response, request: Request,
                db: Session = Depends(get_db), admin: User = Depends(_admin_or_simulating)):
    """Admin starts viewing the whole app as another user.

    Two modes (body ``mode``): ``read`` ("view as") shows the app exactly as the
    person sees it and the server refuses every write; ``act`` ("act as") also
    writes in their name, each change audited with the real admin. Without a
    mode, ``act`` (what the route always did). Called again while simulating, it
    switches person or mode."""
    # If already impersonating, the real admin is the impersonator in the token.
    imp_id = getattr(request.state, "impersonator_id", None)
    real_admin_id = imp_id if imp_id is not None else admin.id
    target_id = (payload or {}).get("user_id")
    target = db.get(User, target_id) if target_id is not None else None
    if target is None:
        raise HTTPException(status_code=404, detail="Utilisateur introuvable")
    real_admin = db.get(User, real_admin_id)
    if target.id == real_admin_id:
        # "viewing as myself" → just stop impersonating.
        _set_session(response, real_admin)
        return real_admin
    mode = (payload or {}).get("mode") or "act"
    if mode not in ("read", "act"):
        raise HTTPException(status_code=422, detail="Mode inconnu")
    record_audit(db, real_admin_id, "impersonate.start", entity="user", entity_id=target.id,
                 detail={"email": target.email, "mode": mode})
    db.commit()
    _set_session(response, target, impersonator=real_admin, read_only=mode == "read")
    return target


@router.post("/stop-impersonation", response_model=UserOut)
def stop_impersonation(response: Response, request: Request,
                       db: Session = Depends(get_db), user: User = Depends(get_current_user_any_status)):
    """End a simulation: reissue a plain session for the original admin.

    The admin identity is recovered from the impersonator_id carried in the
    current (impersonated) session token, so no elevated input is trusted.
    """
    imp_id = getattr(request.state, "impersonator_id", None)
    if imp_id is None:
        raise HTTPException(status_code=400, detail="Aucune simulation en cours")
    admin = db.get(User, imp_id)
    if admin is None:
        raise HTTPException(status_code=404, detail="Compte administrateur introuvable")
    record_audit(db, admin.id, "impersonate.stop", entity="user", entity_id=user.id,
                 detail={"email": user.email})
    db.commit()
    _set_session(response, admin)
    return admin


def _provision(db: Session, *, subject: str | None, email: str, name: str, groups, cfg, source: str,
               email_verified: bool | None = None) -> User:
    """Just-in-time provisioning for an SSO-authenticated identity (OIDC or SAML).

    Resolves the local account for the asserted identity and returns it ready to
    receive a session, creating it on first login. The IdP has proven *who* the
    user is; this function decides *whether and how* they enter:

    Account matching: by stable IdP subject first, then by email (so an existing
    local/email account gets linked to its SSO subject).

    New account:
      * blocked unless the email domain is allowlisted (first gate);
      * role proposed from IdP groups, defaulting to ``member``;
      * created ``pending`` (no access until a manager validates) when approval is
        required, else ``active``; a pending creation pings the reviewers.

    Existing account:
      * a ``disabled`` (revoked) account is refused even though the IdP accepted
        it, revocation wins over a valid SSO assertion;
      * the IdP subject is backfilled if it was missing;
      * the group→role remap is applied ONLY to already-``active`` accounts, so IdP
        claims can never silently elevate or re-activate a pending/disabled one.

    Side effects: writes audit rows and may enqueue notifications. Does not
    commit: the calling endpoint owns the transaction.
    """
    # An email the IdP itself says is not verified proves nothing: an attacker
    # could have typed the admin's address in their IdP profile.
    if email_verified is False:
        log.warning("SSO %s refusé : email non vérifié par le fournisseur (%s)", source, email)
        raise HTTPException(status_code=403, detail="Votre adresse de messagerie n'est pas vérifiée par le fournisseur d'identité.")
    user = None
    linked_by_email = False
    if subject:
        # Prefer the stable IdP subject; email can change, the subject shouldn't.
        user = db.scalar(select(User).where(User.auth_subject == subject))
    if user is None and email:
        user = db.scalar(select(User).where(User.email == email))
        linked_by_email = user is not None
    if user is not None and user.is_break_glass:
        # The emergency account is local by design: never reachable through SSO.
        log.warning("SSO %s refusé : tentative sur le compte de secours (%s)", source, email)
        raise HTTPException(status_code=403, detail="Ce compte ne se connecte pas par SSO.")
    if user is not None and linked_by_email and subject and user.auth_subject and user.auth_subject != subject:
        # Already bound to another IdP identity: an email match does not move it.
        log.warning("SSO %s refusé : %s est déjà lié à une autre identité", source, email)
        raise HTTPException(status_code=403, detail="Ce compte est déjà lié à une autre identité SSO.")
    if (user is not None and linked_by_email and source == "oidc" and user.role == "admin"
            and email_verified is not True):
        # Taking over an administrator by typing their address in an IdP profile:
        # an admin account is linked by email only when the IdP vouches for the
        # address (email_verified true). Entra often omits the claim, which is
        # fine for everyone else; an admin then signs in once locally, or the
        # link is made by its IdP subject.
        log.warning("SSO %s refusé : liaison par email d'un compte administrateur sans email vérifié (%s)",
                    source, email)
        raise HTTPException(status_code=403, detail="Ce compte ne se connecte pas par SSO.")
    if user is not None and linked_by_email and not user.auth_subject and not email_domain_allowed(cfg, email):
        raise HTTPException(status_code=403, detail="Votre domaine de messagerie n'est pas autorisé à accéder à cette application.")
    if user is None:
        # First gate: only allowed email domains may even be provisioned.
        if not email_domain_allowed(cfg, email):
            raise HTTPException(status_code=403, detail="Votre domaine de messagerie n'est pas autorisé à accéder à cette application.")
        proposed = role_from_groups(cfg, groups) or "member"
        # Second gate: when approval is required, the account starts pending (no
        # access) until a manager validates it.
        status = "pending" if cfg.get("require_approval", True) else "active"
        user = User(email=email or subject, display_name=person_name(email or subject, name),
                    role=proposed,
                    status=status, auth_subject=subject)
        db.add(user)
        db.flush()
        record_audit(db, user.id, f"user.provisioned.{source}", entity="user", entity_id=user.id,
                     detail={"email": email, "role": proposed, "status": status})
        if status == "pending":
            from ..access import notify_access_request
            notify_access_request(db, user)
    else:
        # A revoked account cannot log back in (even though the IdP authenticated it).
        if user.status == "disabled":
            raise HTTPException(status_code=403, detail="Votre accès à cette application a été révoqué.")
        if subject and not user.auth_subject:
            user.auth_subject = subject
        # An account first stored with its address as its name takes the real
        # one as soon as the identity provider sends it.
        if looks_unnamed(user.display_name):
            fixed = person_name(user.email, name)
            if fixed and fixed != user.display_name:
                user.display_name = fixed
        # Only (re)map the role for already-validated accounts; never silently
        # elevate or re-activate a pending/disabled one from IdP group claims.
        if user.status == "active":
            mapped = role_from_groups(cfg, groups)
            if mapped and mapped != user.role:
                record_audit(db, user.id, "user.role.sso", entity="user", entity_id=user.id,
                             detail={"email": user.email, "from": user.role, "to": mapped, "source": source})
                user.role = mapped
    user.last_login_at = utcnow()
    link_members_to(db, user)  # members added by email before the account existed
    record_audit(db, user.id, f"login.{source}", entity="user", entity_id=user.id, detail={"email": email})
    return user


# ---------------- OIDC ----------------
def _safe_next(value) -> str:
    """A path inside the app to return to after signing in, or "/". Never an
    absolute URL, a protocol-relative one, the API or the login page itself."""
    v = str(value or "")
    if (not v.startswith("/") or v.startswith("//") or v.startswith("/\\")
            or v.startswith("/api") or v.startswith("/login")):
        return "/"
    return v


@router.get("/oidc/login")
async def oidc_login(request: Request, db: Session = Depends(get_db)):
    """Start the OIDC Authorization Code + PKCE flow: redirect to the IdP.

    404s when OIDC is disabled or incompletely configured, keeping the endpoint
    indistinguishable from a non-existent one. Authlib stashes the state/PKCE
    verifier in the server-side session for the callback to consume.

    The scope set actually sent is logged: when an IdP answers ``invalid_scope``,
    the first question is always what was requested, and the answer is otherwise
    only visible in the browser's address bar during a redirect nobody catches.
    """
    cfg = get_auth_config(db, request)
    if not cfg["oidc_enabled"] or not cfg["oidc_issuer_url"] or not cfg["oidc_client_id"]:
        raise HTTPException(status_code=404, detail="OIDC désactivé ou mal configuré")
    from ..netguard import BlockedURL, check_outbound_url
    try:
        check_outbound_url(cfg["oidc_issuer_url"])
    except BlockedURL as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    from ..oidc import get_oauth, scope_string
    oauth = get_oauth(cfg)
    log.info("OIDC login: scopes=%r redirect_uri=%s",
             scope_string(cfg.get("oidc_scopes")), cfg["oidc_redirect_uri"])
    request.session["_oidc_cfg"] = True
    request.session["_next"] = _safe_next(request.query_params.get("next"))
    return await oauth.oidc.authorize_redirect(request, cfg["oidc_redirect_uri"])


@router.get("/oidc/callback")
async def oidc_callback(request: Request, db: Session = Depends(get_db)):
    """OIDC redirect target: exchange the code, provision the user, set the session.

    An IdP that refuses the authorization redirects here with ``error`` instead
    of ``code``. That case is answered with the provider's own message and a 400:
    handing it to Authlib raises deep inside the token exchange, and the admin
    reads "Internal Server Error" for what is a configuration answer from the
    IdP, most often an unauthorized scope.

    Authlib validates state/PKCE and the ID-token signature during
    ``authorize_access_token``. We then extract identity (sub/email/name/groups,
    the groups claim being configurable), require at least one usable identifier,
    JIT-provision via ``_provision``, and redirect into the SPA with a session.
    """
    cfg = get_auth_config(db, request)
    if not cfg["oidc_enabled"]:
        raise HTTPException(status_code=404, detail="OIDC désactivé")
    error = request.query_params.get("error")
    if error:
        description = (request.query_params.get("error_description") or "").strip()
        log.warning("OIDC callback refusé par le fournisseur d'identité: %s (%s)", error, description)
        detail = f"Le fournisseur d'identité a refusé la connexion ({error})."
        if description:
            detail += " " + description
        raise HTTPException(status_code=400, detail=detail)
    from ..oidc import get_oauth
    oauth = get_oauth(cfg)
    token = await oauth.oidc.authorize_access_token(request)
    info = token.get("userinfo") or {}
    sub = info.get("sub")
    email = (info.get("email") or "").lower().strip()
    name = person_name(email, info.get("name"),
                       " ".join(x for x in (info.get("given_name"), info.get("family_name")) if x),
                       info.get("preferred_username"))
    groups = info.get(cfg.get("oidc_groups_claim") or "groups")
    if not email and not sub:
        raise HTTPException(status_code=400, detail="Réponse OIDC sans identité exploitable")
    verified = info.get("email_verified")
    if isinstance(verified, str):
        verified = verified.strip().lower() == "true"
    user = _provision(db, subject=sub, email=email, name=name, groups=groups, cfg=cfg, source="oidc",
                      email_verified=verified if verified is not None else None)
    db.commit()
    response = RedirectResponse(url=_safe_next(request.session.pop("_next", "/")))
    _set_session(response, user)
    return response


# ---------------- SAML ----------------
@router.get("/saml/metadata")
async def saml_metadata(request: Request, db: Session = Depends(get_db)):
    """Serve this SP's SAML metadata XML (for registering the app at the IdP).

    Validates the generated metadata and 500s on any error rather than publishing
    a malformed descriptor.
    """
    cfg = get_auth_config(db, request)
    if not cfg["saml_enabled"]:
        raise HTTPException(status_code=404, detail="SAML désactivé")
    from ..saml import build_settings
    from onelogin.saml2.settings import OneLogin_Saml2_Settings
    s = OneLogin_Saml2_Settings(build_settings(cfg), sp_validation_only=True)
    metadata = s.get_sp_metadata()
    errors = s.validate_metadata(metadata)
    if errors:
        raise HTTPException(status_code=500, detail="Métadonnées SP invalides: " + ", ".join(errors))
    return Response(content=metadata, media_type="application/xml")


# The browser that started a SAML login is the one that may finish it. The
# AuthnRequest id was only kept server-side, so any browser could post an answer
# to it: an attacker started a login with their own IdP account and had the
# victim's browser post the answer, signing the victim in as the attacker (login
# CSRF). The id now also rides in a cookie of the browser that asked, and the ACS
# wants both. The IdP's POST is cross-site, so this cookie is SameSite=None,
# which browsers only keep over HTTPS (COOKIE_SECURE): on plain HTTP (a local
# run) it cannot travel and the check is skipped, as before. IdP-initiated
# logins were never accepted (the ACS requires InResponseTo).
SAML_REQUEST_COOKIE = "trt_saml_req"
SAML_COOKIE_PATH = "/api/auth/saml"


def _saml_over_https(request: Request) -> bool:
    """Whether this browser reaches the app over HTTPS: COOKIE_SECURE (set, or
    implied by an https PUBLIC_BASE_URL), or the request itself (the proxy's
    X-Forwarded-Proto is honoured). Only then can the binding cookie travel."""
    return bool(settings.cookie_secure) or request.url.scheme == "https"


def _saml_binding_ok(request: Request, request_id: str) -> bool:
    """True when the browser posting to the ACS is the one that started the
    login (see SAML_REQUEST_COOKIE). Skipped only on plain HTTP (a local run)."""
    if not _saml_over_https(request):
        return True
    import hmac
    sent = request.cookies.get(SAML_REQUEST_COOKIE) or ""
    return bool(sent) and hmac.compare_digest(sent, request_id)


@router.get("/saml/login")
async def saml_login(request: Request, db: Session = Depends(get_db)):
    """Start the SP-initiated SAML flow: redirect to the IdP's SSO endpoint."""
    cfg = get_auth_config(db, request)
    if not cfg["saml_enabled"]:
        raise HTTPException(status_code=404, detail="SAML désactivé")
    from ..saml import make_auth, remember_request
    auth = await make_auth(request, cfg)
    # The page to come back to travels as RelayState: the IdP posts it back to
    # the ACS, where the session cookie (SameSite) may not come along.
    url = auth.login(return_to=_safe_next(request.query_params.get("next")))
    # The request id is kept server-side: the ACS only accepts an answer to it.
    request_id = auth.get_last_request_id()
    remember_request(db, request_id)
    db.commit()
    response = RedirectResponse(url=url)
    if request_id:
        response.set_cookie(SAML_REQUEST_COOKIE, request_id, max_age=600, path=SAML_COOKIE_PATH,
                            httponly=True, secure=_saml_over_https(request),
                            samesite="none" if _saml_over_https(request) else "lax")
    return response


@router.post("/saml/acs")
async def saml_acs(request: Request, db: Session = Depends(get_db)):
    """Assertion Consumer Service: verify the IdP response, provision, set session.

    ``process_response`` validates the signed assertion (settings use strict mode);
    any validation error or a non-authenticated result is a hard 401. Identity is
    read from attributes with the NameID as email fallback, then JIT-provisioned.
    Uses a 303 redirect so the browser switches the POST callback to a GET of "/".
    """
    cfg = get_auth_config(db, request)
    if not cfg["saml_enabled"]:
        raise HTTPException(status_code=404, detail="SAML désactivé")
    from ..saml import consume_request, in_response_to, make_auth, remember_assertion
    form = await request.form()
    # Only an answer to a request this app sent, once: an unsolicited response
    # (login CSRF) or a replayed one is refused before any processing.
    request_id = in_response_to(form.get("SAMLResponse"))
    if not request_id or not _saml_binding_ok(request, request_id) \
            or not consume_request(db, request_id):
        db.commit()
        raise HTTPException(status_code=401, detail="Authentification SAML refusée")
    auth = await make_auth(request, cfg)
    auth.process_response(request_id=request_id)
    if auth.get_errors() or not auth.is_authenticated():
        db.commit()
        raise HTTPException(status_code=401, detail="Authentification SAML refusée")
    if not remember_assertion(db, auth.get_last_assertion_id(), auth.get_last_assertion_not_on_or_after()):
        db.commit()
        raise HTTPException(status_code=401, detail="Authentification SAML refusée")
    attrs = auth.get_attributes()
    nameid = auth.get_nameid()
    email = (_first(attrs.get("email")) or nameid or "").lower().strip()
    claims = "http://schemas.xmlsoap.org/ws/2005/05/identity/claims/"
    given = _first(attrs.get("givenName")) or _first(attrs.get(claims + "givenname"))
    family = _first(attrs.get("sn")) or _first(attrs.get("surname")) or _first(attrs.get(claims + "surname"))
    name = person_name(email, _first(attrs.get("displayName")),
                       _first(attrs.get("http://schemas.microsoft.com/identity/claims/displayname")),
                       " ".join(x for x in (given, family) if x),
                       _first(attrs.get("name")), _first(attrs.get(claims + "name")))
    groups = attrs.get(cfg.get("saml_groups_attr") or "groups")
    user = _provision(db, subject=nameid, email=email, name=name, groups=groups, cfg=cfg, source="saml")
    db.commit()
    response = RedirectResponse(url=_safe_next(form.get("RelayState")), status_code=303)
    response.delete_cookie(SAML_REQUEST_COOKIE, path=SAML_COOKIE_PATH)
    _set_session(response, user)
    return response


def _first(value):
    """SAML attributes arrive as lists; return the first value (or the scalar as-is)."""
    if isinstance(value, (list, tuple)):
        return value[0] if value else None
    return value
