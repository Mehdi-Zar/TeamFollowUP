"""FastAPI application factory and wiring.

Defines the single ``app`` instance: mounts the session middleware, registers
every feature router, wires the startup hooks (security warnings + the in-process
weekly-report scheduler), exposes the small meta endpoints, and finally serves the
built single-page app with client-side-routing fallback. This is the module
``app.server`` / uvicorn loads.
"""
import logging
import os
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from .config import settings
from .database import get_db
from .deps import get_current_user, is_api_key_header
from .models import User
from .routers import (
    admin,
    audit,
    auth,
    committees,
    dashboard,
    diffusions,
    data,
    directory,
    exports,
    feed,
    initiatives,
    kpis,
    leaves,
    members,
    notifications,
    access,
    org,
    orgexport,
    otds,
    presence,
    reports,
    roadmap,
    roadmapview,
    scim,
    snapshots,
    squads,
    steerco,
    cs,
    csbackup,
    csfinance,
    tribes,
)

from .logconfig import configure_logging
from .ops import APP_VERSION

# Text lines locally, GCP Cloud Logging JSON when LOG_FORMAT=json (see logconfig).
configure_logging(settings.log_format, settings.log_level)

@asynccontextmanager
async def _lifespan(_app: FastAPI):
    """Startup work, in this order: warn on insecure defaults, apply the trusted
    CA store, start the in-process scheduler. (Starlette 1.x dropped
    ``@app.on_event``; the functions are defined further down.)"""
    await _warn_on_insecure_defaults()
    await _apply_outbound_trust()
    await _start_weekly_progress_scheduler()
    yield


app = FastAPI(
    lifespan=_lifespan,
    title=settings.app_name,
    description="Outil de pilotage de tribe : consolidation, drill-down, saisie, organigramme, exports.",
    version=APP_VERSION,
    # The API documentation is served below, to administrators only: public, it
    # handed the whole map of the API to anyone who could reach the app.
    docs_url=None, redoc_url=None, openapi_url=None,
)

# Security headers on every response, and no caching of the API (personal data
# behind a shared proxy). The SPA and the exports get a strict CSP; the API docs
# page loads Swagger UI from its CDN, so it gets its own.
_CSP_APP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self'; "
            "object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'self'")
_CSP_DOCS = ("default-src 'self'; script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
             "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; img-src 'self' data: "
             "https://fastapi.tiangolo.com https://cdn.redoc.ly; font-src 'self' data: https://fonts.gstatic.com; "
             "connect-src 'self'; worker-src 'self' blob:; object-src 'none'; frame-ancestors 'none'")


@app.middleware("http")
async def _security_headers(request, call_next):
    response = await call_next(request)
    path = request.url.path
    h = response.headers
    h.setdefault("X-Content-Type-Options", "nosniff")
    h.setdefault("X-Frame-Options", "SAMEORIGIN")
    h.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    h.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=()")
    # Only obeyed by the browser on the HTTPS response the infrastructure serves.
    h.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    h.setdefault("Content-Security-Policy", _CSP_DOCS if path in ("/docs", "/redoc") else _CSP_APP)
    if path.startswith("/api/") or path in ("/openapi.json", "/metrics"):
        h.setdefault("Cache-Control", "no-store")
    return response

# Session middleware is required by Authlib (OIDC state/PKCE). Its cookie only
# carries a login in progress: ten minutes are plenty. Its key is derived from
# SECRET_KEY (HMAC with a fixed label), never SECRET_KEY itself: the two cookie
# formats must not share a signing key.
from .security import derived_key  # noqa: E402
app.add_middleware(SessionMiddleware, secret_key=derived_key("starlette-session"), max_age=600,
                   same_site=settings.cookie_samesite, https_only=settings.cookie_secure)

# CSRF, defence in depth on top of SameSite=Lax: a state-changing API call made
# with the session cookie must come from the app's own pages. The browser says
# where a request comes from (Sec-Fetch-Site, Origin); a cross-site one is
# refused. API keys ("Authorization: Bearer trt_...") are not browser credentials
# and are not concerned; any other Authorization header gets no exemption (it
# proves nothing, and the cookie still rides along). The SAML ACS is posted by
# the IdP, cross-site by design.
_CSRF_EXEMPT = ("/api/auth/saml/acs",)


@app.middleware("http")
async def _renew_session(request, call_next):
    """Write a session cookie with a fresh activity time when the request was
    activity (deps._check_idle). Its issue and expiry times are kept: activity
    resets the inactivity clock, never the session's maximum length. A response
    that already sets the session (login, logout, impersonation) wins."""
    response = await call_next(request)
    claims = getattr(request.state, "renew_session", None)
    if claims is None or response.status_code >= 400:
        return response
    cookie_name = settings.session_cookie
    if any(h.startswith(f"{cookie_name}=") for h in response.headers.getlist("set-cookie")):
        return response
    import time
    from .security import create_session_token
    remaining = claims["exp"] - int(time.time())
    if remaining <= 0:
        return response
    token = create_session_token(claims["sub"], claims["imp"], session_version=claims["sv"],
                                 impersonator_version=claims["isv"], read_only=claims["ro"],
                                 expires_at=claims["exp"], issued_at=claims["iat"])
    response.set_cookie(key=cookie_name, value=token, max_age=remaining, httponly=True,
                        samesite=settings.cookie_samesite, secure=settings.cookie_secure)
    return response


@app.middleware("http")
async def _csrf_guard(request, call_next):
    if (request.method in ("POST", "PUT", "PATCH", "DELETE") and request.url.path.startswith("/api/")
            and request.url.path not in _CSRF_EXEMPT
            and not is_api_key_header(request.headers.get("authorization"))):
        site = (request.headers.get("sec-fetch-site") or "").lower()
        origin = request.headers.get("origin")
        bad = bool(site) and site not in ("same-origin", "none")
        if not bad and origin and origin != "null":
            from urllib.parse import urlsplit
            allowed = {h.split(",")[0].strip().lower() for h in (
                request.headers.get("x-forwarded-host"), request.headers.get("host")) if h}
            if settings.public_base_url:
                allowed.add(urlsplit(settings.public_base_url).netloc.lower())
            bad = urlsplit(origin).netloc.lower() not in allowed
        elif origin == "null":
            bad = True
        if bad:
            return JSONResponse(status_code=403, content={"detail": "Requête refusée (origine croisée)"})
    return await call_next(request)

# Metrics wrap everything, including the session middleware, so the latency they
# record is the latency the client experienced. Added last = outermost, since
# Starlette applies middleware in reverse order of registration.
if settings.metrics_enabled:
    from .metrics import MetricsMiddleware, init_metrics
    init_metrics()
    app.add_middleware(MetricsMiddleware)

# Readable answers for crashes, constraint failures and validation errors.
from . import errors  # noqa: E402
errors.install(app)

for r in (auth, tribes, squads, dashboard, org, orgexport, roadmap, roadmapview, kpis,
          members, snapshots, feed, notifications, admin, diffusions, audit, reports,
          initiatives, otds, access, leaves, presence, committees, steerco, cs, csfinance, csbackup, data, directory, scim, exports):
    app.include_router(r.router)
# SCIM answers its errors in its own format (application/scim+json).
scim.install(app)


def custom_openapi():
    """OpenAPI schema with an API-key (Bearer) security scheme.

    Declaring ``ApiKeyAuth`` (HTTP bearer) gives the Swagger UI an **Authorize**
    button: paste an API key (Admin > API) and Swagger sends it as
    ``Authorization: Bearer <key>`` on every "Try it out" call - matching
    ``deps.api_key_from_request``. Security is ``[{}, {ApiKeyAuth: []}]`` (the
    empty alternative) so it stays optional: human/session-cookie calls, which
    the same-origin browser sends automatically, keep working without a key.
    """
    if app.openapi_schema:
        return app.openapi_schema
    from fastapi.openapi.utils import get_openapi
    schema = get_openapi(title=app.title, version=app.version,
                         description=app.description, routes=app.routes)
    schema.setdefault("components", {}).setdefault("securitySchemes", {})["ApiKeyAuth"] = {
        "type": "http",
        "scheme": "bearer",
        "description": "Clé d'API créée dans Admin > API, envoyée en `Authorization: Bearer <clé>`.",
    }
    schema["security"] = [{}, {"ApiKeyAuth": []}]
    app.openapi_schema = schema
    return schema


app.openapi = custom_openapi


def require_admin_docs(user: User = Depends(get_current_user)) -> User:
    """The API documentation: administrators only (it is where production is
    troubleshot from a browser, and a full map of the API for anyone else)."""
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Accès réservé aux administrateurs")
    return user


async def _warn_on_insecure_defaults():
    """Fail loud (log) if dev-default secrets are still in use - see docs/05-security.md."""
    import logging
    log = logging.getLogger("trt.security")
    if str(settings.secret_key).startswith("change-me"):
        log.warning("SECURITY: default SECRET_KEY in use - set a strong SECRET_KEY in production.")
    if settings.postgres_password == "tribe":
        log.warning("SECURITY: default POSTGRES_PASSWORD in use - override it in production.")
    # A configured public base URL means this is not somebody's laptop. An open
    # /metrics there is reachable by whoever can reach the app.
    if settings.metrics_enabled and not settings.metrics_token and settings.public_base_url:
        log.warning("SECURITY: /metrics is enabled without METRICS_TOKEN while PUBLIC_BASE_URL is set - "
                    "keep /metrics off the public route, or set METRICS_TOKEN (docs/17).")
    # The per-account login lockout is kept on purpose; with the shipped
    # break-glass address, anyone knows which account to lock out.
    from .ops import breakglass_email_is_default
    if settings.public_base_url and breakglass_email_is_default():
        log.warning("SECURITY: BREAKGLASS_EMAIL is still admin@local while PUBLIC_BASE_URL is set - "
                    "choose a non-guessable address so the emergency account cannot be locked out.")


async def _apply_outbound_trust():
    """Make the admin-managed CA store effective for the app's outbound TLS.

    Trusting an internal authority is about the calls the app *makes* (IdP, SMTP,
    log export), and has nothing to do with who terminates the TLS in front of
    it. A failure here must not stop the app from booting, it only means outbound
    calls keep the public trust store.
    """
    import logging
    log = logging.getLogger("trt.tls")
    from . import trustconfig
    from .database import SessionLocal
    db = SessionLocal()
    try:
        count = trustconfig.ensure_trust(db)
        if count:
            log.info("Outbound TLS trust: %d admin-managed authority/ies applied.", count)
    except Exception as exc:
        log.warning("Could not apply the outbound trust store (%s); public roots only.", exc)
    finally:
        db.close()


TICK_SECONDS = 300  # the report mails can be set to the 5 minutes


def seconds_to_next_tick(now=None) -> float:
    """Seconds until the next HH:M0:30 or HH:M5:30 (UTC and Paris minutes are the
    same): the scheduler ticks just after every 5 minutes, whenever the app started."""
    import time as _time
    now = _time.time() if now is None else now
    nxt = (int(now) // TICK_SECONDS) * TICK_SECONDS + 30
    if nxt <= now:
        nxt += TICK_SECONDS
    return nxt - now


def is_hourly_tick(now=None) -> bool:
    """The first tick of an hour: the jobs that run once an hour (purge, snapshot,
    reminders) wait for it; only the report mails look at every tick."""
    import time as _time
    now = _time.time() if now is None else now
    return int(now) % 3600 < TICK_SECONDS


async def _start_weekly_progress_scheduler():
    """Lightweight in-process scheduler.

    Ticks every 5 minutes and, when due, sends the report mails on the configured
    weekday, hour and minute; once an hour it also purges old records and runs the
    other hourly jobs. All steps are idempotent and self-healing. Disabled in tests via
    DISABLE_SCHEDULER=1.
    """
    if os.environ.get("DISABLE_SCHEDULER") == "1":
        return
    import asyncio

    from sqlalchemy import text

    from .database import SessionLocal, engine
    from .maintenance import purge_old_records
    from .report import send_due_weekly_reports

    _LOCK_KEY = 911001  # advisory-lock id: only one replica runs the tick

    def _tick_metric(outcome: str) -> None:
        """Count a scheduler tick. Never let telemetry break the scheduler."""
        try:
            if not settings.metrics_enabled:
                return
            import time as _time

            from .metrics import scheduler_last_success_timestamp, scheduler_runs_total
            scheduler_runs_total.labels(outcome=outcome).inc()
            if outcome == "ok":
                scheduler_last_success_timestamp.set(_time.time())
        except Exception:
            pass

    async def _next_tick():
        await asyncio.sleep(seconds_to_next_tick())

    def _run_tick(hourly: bool) -> None:
        """One tick, synchronous: rendering documents, talking to the mail server
        and writing a backup all block. Run on a worker thread (see ``loop``), so
        the event loop keeps answering HTTP meanwhile. ``hourly``: read once when
        the tick starts, so a slow first half cannot push the hourly jobs past
        their window."""
        # The advisory lock is a *session-level* (per-connection) lock, so it
        # MUST be acquired and released on the SAME, dedicated connection held
        # for the whole tick. The work below opens its own Session(s) whose
        # commits return THEIR connections to the pool; if we locked on one of
        # those, the later unlock could land on a different pooled connection,
        # silently fail, and leak the lock forever (every later tick then finds
        # it held → automatic sends stop across all replicas). AUTOCOMMIT keeps
        # the lock independent of any transaction.
        lock_conn = None
        got_lock = True
        try:
            try:
                lock_conn = engine.connect().execution_options(isolation_level="AUTOCOMMIT")
                got_lock = bool(lock_conn.execute(text("SELECT pg_try_advisory_lock(:k)"),
                                                  {"k": _LOCK_KEY}).scalar())
            except Exception:
                got_lock = True  # non-Postgres (tests) - proceed without a lock
            if got_lock:
                db = SessionLocal()
                try:
                    # The reporting reminders first: on a day both are due,
                    # the reminder must leave before the report (docs/40).
                    from .reportreminder import send_due_reminders as send_report_reminders
                    reminded = send_report_reminders(db)
                    if reminded:
                        logging.getLogger("trt.report").info("Reporting reminders emailed: %s", reminded)
                    sent = send_due_weekly_reports(db)
                    if sent:
                        logging.getLogger("trt.report").info("Weekly reports emailed: %s", sent)
                    # Once an hour (the report mails above look at every tick).
                    if hourly:
                        # Change notices still waiting (a restart lost their timer).
                        from .changenotify import flush_pending
                        flush_pending()
                        purge_old_records(db)
                        # Automatic data snapshot when one is due (off by
                        # default, see app/datasnapshots.py).
                        from .datasnapshots import run_due_snapshot
                        took = run_due_snapshot(db)
                        if took:
                            logging.getLogger('trt.datasnapshots').info(
                                'automatic snapshot: %s', took)
                        # Customer Success: empty the bin of what is past
                        # due, send the backup to GCS when due, alert when
                        # it is late (app/csbackupgcs.py).
                        from .csbackupgcs import run_scheduled as cs_backup_tick
                        cs_done = cs_backup_tick(db)
                        if cs_done:
                            logging.getLogger("trt.csbackup").info("cs backup tick: %s", cs_done)
                        # Monthly Steerco reminder to the Steerco leaders, once
                        # per month and tribe (app/steercomail.py).
                        from .steercomail import send_due_reminders
                        reminded = send_due_reminders(db)
                        if reminded:
                            logging.getLogger("trt.steerco").info("Steerco reminders: %s", reminded)
                    _tick_metric("ok")
                finally:
                    db.close()
            else:
                # Another replica is doing the work. Counted separately so a
                # silent scheduler can be told apart from a losing replica.
                _tick_metric("skipped_not_leader")
        finally:
            if lock_conn is not None:
                try:
                    if got_lock:
                        lock_conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": _LOCK_KEY})
                except Exception:
                    pass
                finally:
                    lock_conn.close()

    async def loop():
        # Small initial delay so startup (migrations/seed) settles first.
        await asyncio.sleep(20)
        while True:
            try:
                hourly = is_hourly_tick()
                await asyncio.to_thread(_run_tick, hourly)
            except Exception as exc:  # never crash the loop
                logging.getLogger("trt.progress").warning("weekly scheduler error: %s", exc)
                _tick_metric("error")
            # Wait for the next 5 minutes (always ahead, so no tight busy-loop
            # on the non-leader replicas either). The tick used to come a full
            # hour after the previous one, counted from the start of the app: a
            # mail set for 8 h left at 8 h 40 after a restart at 10 h 40.
            await _next_tick()

    asyncio.create_task(loop())


@app.get("/api/health", tags=["meta"])
def health():
    """Liveness probe: cheap, unauthenticated, no DB access."""
    return {"status": "ok", "app": settings.app_name}


@app.get("/openapi.json", include_in_schema=False)
def openapi_json(admin: User = Depends(require_admin_docs)):
    """The API schema, for administrators (the Swagger page reads it)."""
    return JSONResponse(app.openapi())


@app.get("/docs", include_in_schema=False)
def swagger_ui(admin: User = Depends(require_admin_docs)):
    """Swagger UI, for administrators: the way to troubleshoot production from a
    browser. Its "Authorize" button still takes an API key."""
    from fastapi.openapi.docs import get_swagger_ui_html
    return get_swagger_ui_html(openapi_url="/openapi.json", title=f"{settings.app_name} API")


@app.get("/redoc", include_in_schema=False)
def redoc_ui(admin: User = Depends(require_admin_docs)):
    """ReDoc, for administrators."""
    from fastapi.openapi.docs import get_redoc_html
    return get_redoc_html(openapi_url="/openapi.json", title=f"{settings.app_name} API")


def _internal_client(request: Request) -> bool:
    """Whether the TCP peer is on an internal address (loopback, private or
    link-local network): a cluster scraper, a sidecar, the host itself."""
    import ipaddress
    host = request.client.host if request.client else ""
    # An in-process ASGI call (Starlette's test client) has no socket and names
    # itself "testclient"; a peer on the network always has an IP address.
    if host == "testclient":
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return ip.is_loopback or ip.is_private or ip.is_link_local


@app.get("/metrics", include_in_schema=False)
def metrics(request: Request, authorization: str | None = Header(default=None)):
    """Prometheus exposition endpoint. See app/metrics.py and docs/17.

    Kept out of the OpenAPI schema: it is an operational endpoint, not part of
    the product's API contract, and listing it in the public schema would
    advertise it to every reader of /docs.
    """
    from .metrics import metrics_authorized, render
    if not settings.metrics_enabled:
        return PlainTextResponse("metrics disabled", status_code=404)
    # Without a token, only a direct scrape (inside the cluster) is served: a
    # request that came through a proxy or gateway (forwarded headers) is from
    # outside, and the metrics describe the whole API and its traffic.
    # The client must also be on an internal address (loopback, private network,
    # as a cluster scraper is): a client reaching the published port straight
    # from outside sent no forwarded header and was served the whole exposition.
    if not (settings.metrics_token or "").strip() and (
            request.headers.get("x-forwarded-for") or request.headers.get("forwarded")
            or not _internal_client(request)):
        return PlainTextResponse("not found", status_code=404)
    if not metrics_authorized(authorization):
        # 401 + the challenge header, so a misconfigured scraper reports
        # "unauthorized" rather than a bare parse failure on an HTML error page.
        return PlainTextResponse("unauthorized", status_code=401,
                                 headers={"WWW-Authenticate": "Bearer"})
    payload, content_type = render()
    return Response(content=payload, media_type=content_type)


@app.get("/api/config", tags=["meta"])
def public_app_config(db=Depends(get_db)):
    """Public (pre-login) app configuration the SPA needs to render its shell."""
    from .generalconfig import public_config
    return public_config(db)


# ---------------- Static SPA ----------------
STATIC_DIR = os.path.join(os.path.dirname(__file__), "static")
ASSETS_DIR = os.path.join(STATIC_DIR, "assets")

if os.path.isdir(ASSETS_DIR):
    app.mount("/assets", StaticFiles(directory=ASSETS_DIR), name="assets")


# index.html references hash-stamped asset filenames, so it MUST be revalidated on
# every load - otherwise a cached index keeps pointing at chunks a new build deleted
# (stale SPA / 404 on old assets). Hashed assets under /assets are immutable & cacheable.
_INDEX_HEADERS = {"Cache-Control": "no-cache, must-revalidate"}


@app.get("/{full_path:path}", include_in_schema=False)
def spa(full_path: str, request: Request):
    """Serve the built SPA; client-side routing falls back to index.html."""
    if full_path.startswith("api/"):
        en = errors.lang_of(request) == "en"
        return JSONResponse(status_code=404, content={"detail": "Unknown route" if en else "Route inconnue"})
    # Only a file INSIDE the built SPA folder. "//etc/passwd", "../../x" or an
    # encoded "..%2f" used to leave STATIC_DIR (os.path.join with an absolute or
    # climbing segment) and read any file of the server, unauthenticated.
    root = os.path.realpath(STATIC_DIR)
    candidate = os.path.realpath(os.path.join(root, full_path.lstrip("/\\")))
    inside = candidate.startswith(root + os.sep)
    if full_path and inside and os.path.isfile(candidate):
        headers = _INDEX_HEADERS if os.path.basename(candidate) == "index.html" else None
        return FileResponse(candidate, headers=headers)
    index = os.path.join(STATIC_DIR, "index.html")
    if os.path.isfile(index):
        return FileResponse(index, headers=_INDEX_HEADERS)
    return JSONResponse(
        status_code=503,
        content={"detail": "Frontend non build. Lancez le build du frontend ou utilisez l'image Docker."},
    )
