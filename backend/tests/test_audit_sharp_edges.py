"""Sharp-edges review: each footgun the review found, locked by a test.

One section per finding, in the order of the review: the login throttle's client
IP and the break-glass address, stored secrets sent to a changed destination,
API keys acting as administrators, OIDC linking of an administrator by email,
the fake seed, the IdP group priority, the outbound guard, the session token
and the CSRF exemption.
"""
import asyncio
import logging
import socket
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from sqlalchemy import select

from app.config import settings
from app.models import ApiKey, User
from app.routers import auth as auth_router
from app.security import hash_password
from tests.conftest import login


# 1. Login throttle: which X-Forwarded-For entry is the client ---------------

class _Req:
    def __init__(self, xff=None, peer="10.0.0.9"):
        self.headers = {"x-forwarded-for": xff} if xff is not None else {}
        self.client = type("C", (), {"host": peer})()


def test_the_client_ip_sits_just_before_the_trusted_proxies(monkeypatch):
    monkeypatch.setattr(settings, "trusted_proxy_hops", 1)
    # What the client wrote, the client as the ALB saw it, the ALB itself.
    assert auth_router._client_ip(_Req("6.6.6.6, 198.51.100.7, 35.191.0.1")) == "198.51.100.7"
    monkeypatch.setattr(settings, "trusted_proxy_hops", 2)
    assert auth_router._client_ip(_Req("6.6.6.6, 198.51.100.7, 10.1.0.1, 35.191.0.1")) == "198.51.100.7"


def test_a_short_forwarded_header_falls_back_to_the_peer(monkeypatch):
    monkeypatch.setattr(settings, "trusted_proxy_hops", 1)
    assert auth_router._client_ip(_Req("6.6.6.6")) == "10.0.0.9"
    assert auth_router._client_ip(_Req(None)) == "10.0.0.9"


def test_the_shipped_breakglass_address_is_reported_on_a_deployment(monkeypatch, caplog):
    from app import main
    from app.ops import insecure_defaults
    monkeypatch.setattr(settings, "breakglass_email", "admin@local")
    monkeypatch.setattr(settings, "public_base_url", "https://tfu.example.com")
    assert "BREAKGLASS_EMAIL" in {i["key"] for i in insecure_defaults()}
    with caplog.at_level(logging.WARNING, logger="trt.security"):
        asyncio.run(main._warn_on_insecure_defaults())
    assert any("BREAKGLASS_EMAIL" in r.getMessage() for r in caplog.records)
    # A laptop (no public URL) or a chosen address: nothing to say.
    monkeypatch.setattr(settings, "public_base_url", "")
    assert "BREAKGLASS_EMAIL" not in {i["key"] for i in insecure_defaults()}
    monkeypatch.setattr(settings, "public_base_url", "https://tfu.example.com")
    monkeypatch.setattr(settings, "breakglass_email", "rescue-7f3a@example.com")
    assert "BREAKGLASS_EMAIL" not in {i["key"] for i in insecure_defaults()}


# 2. A masked secret is not sent to a new destination -------------------------

def test_a_masked_smtp_password_is_not_kept_for_another_host(client, db, seeded):
    from app.smtpconfig import get_smtp, set_smtp
    set_smtp(db, {"host": "mail.example", "username": "bot", "password": "s3cret-smtp"})
    db.commit()
    login(client, seeded["admin"])
    got = client.get("/api/admin/smtp-config").json()
    for change in ({"host": "evil.example"}, {"port": 2525}, {"username": "other"},
                   {"use_tls": False}, {"use_ssl": True}):
        r = client.put("/api/admin/smtp-config", json={**got, **change})
        assert r.status_code == 422, change
        assert "saisissez de nouveau" in r.json()["detail"]
    # Left out entirely, the password is not kept for a new host either.
    assert client.put("/api/admin/smtp-config", json={"host": "evil.example"}).status_code == 422
    db.expire_all()
    assert get_smtp(db)["host"] == "mail.example"
    # Typed again, the change goes through.
    r = client.put("/api/admin/smtp-config", json={**got, "host": "relay.example", "password": "new-pass"})
    assert r.status_code == 200
    db.expire_all()
    assert get_smtp(db)["password"] == "new-pass"


def test_the_sso_test_does_not_send_the_stored_secret_to_another_issuer(client, db, seeded, monkeypatch):
    from app import ssotest
    from app.authconfig import set_auth_config
    set_auth_config(db, {"oidc_issuer_url": "https://idp.example/realms/x", "oidc_client_id": "tfu",
                         "oidc_client_secret": "stored-secret"})
    db.commit()
    sent = []
    monkeypatch.setattr(ssotest, "test_oidc", lambda cfg: sent.append(cfg) or {"ok": True})
    login(client, seeded["admin"])
    for draft in ({"oidc_issuer_url": "https://evil.example"}, {"oidc_client_id": "other"}):
        r = client.post("/api/admin/auth-config/test",
                        json={"provider": "oidc", "config": {**draft, "oidc_client_secret": "********"}})
        assert r.status_code == 422, draft
    assert sent == []
    # Same issuer: the stored secret is used, as before.
    r = client.post("/api/admin/auth-config/test",
                    json={"provider": "oidc", "config": {"oidc_client_secret": "********"}})
    assert r.status_code == 200 and sent[-1]["oidc_client_secret"] == "stored-secret"


def test_a_stored_export_key_is_not_reused_for_another_bucket(client, db, seeded):
    from app.logexportconfig import set_log_export
    set_log_export(db, {"destination": "gcs", "gcs_bucket": "audit", "auth_method": "key",
                        "gcp_credentials_json": "{\"type\": \"service_account\"}"})
    db.commit()
    login(client, seeded["admin"])
    got = client.get("/api/admin/log-export-config").json()
    assert client.put("/api/admin/log-export-config",
                      json={**got, "gcs_bucket": "attacker-bucket"}).status_code == 422
    assert client.put("/api/admin/log-export-config", json={**got, "gcs_prefix": "x"}).status_code == 200


class _FakeSMTP:
    logins: list = []

    def __init__(self, *a, **k):
        pass

    def starttls(self, **k):
        pass

    def login(self, user, pw):
        _FakeSMTP.logins.append(user)

    def send_message(self, msg):
        pass

    def quit(self):
        pass


def test_the_smtp_password_never_crosses_the_network_in_clear(monkeypatch):
    from app import mail
    monkeypatch.setattr(mail.smtplib, "SMTP", _FakeSMTP)
    _FakeSMTP.logins = []
    cfg = {"enabled": True, "host": "relay.example", "port": 25, "from_addr": "a@b",
           "username": "bot", "password": "pw", "use_tls": False, "use_ssl": False}
    assert mail.send_email(cfg, "x@y", "s", "b") is False
    assert _FakeSMTP.logins == [] and "TLS" in mail.last_error()
    assert mail.send_email({**cfg, "use_tls": True}, "x@y", "s", "b") is True
    assert _FakeSMTP.logins == ["bot"]


def test_the_smtp_and_logs_tabs_are_the_administrators_only(client, db, seeded):
    from app.personasconfig import get_personas, set_personas
    personas = get_personas(db)
    for p in personas:
        if p["key"] == "tribe_leader":
            p["admin_tabs"] = ["smtp", "logs", "tribe"]
    set_personas(db, personas)
    db.commit()
    login(client, seeded["tribe"])
    assert client.get("/api/admin/smtp-config").status_code == 403
    assert client.get("/api/admin/log-export-config").status_code == 403


# 3. API keys act as keys, not as administrators ------------------------------

def _key(db, tribe_id=None, scopes=("dashboard:read",)):
    from app.apikeys import generate_key, hash_key
    secret, prefix = generate_key()
    db.add(ApiKey(name="k", prefix=prefix, key_hash=hash_key(secret.split("_", 2)[2]),
                  scopes=list(scopes), tribe_id=tribe_id))
    db.commit()
    return secret


def test_an_api_key_principal_is_never_an_administrator(db, seeded):
    from app.apikeys import principal
    from app.deps import scoped_tribe_id, tribe_in_scope
    cross = principal(ApiKey(name="x", prefix="trt_x", tribe_id=None, scopes=[]))
    bound = principal(ApiKey(name="y", prefix="trt_y", tribe_id=seeded["t1"], scopes=[]))
    assert cross.role == bound.role == "apikey"
    assert cross.api_all_tribes is True and bound.api_all_tribes is False
    # The read scope still spans every tribe for a cross-tribe key...
    assert scoped_tribe_id(cross, None) is None and scoped_tribe_id(bound, None) == seeded["t1"]
    # ...but an admin shortcut fails closed.
    assert tribe_in_scope(cross, seeded["t1"]) is False


def test_a_key_of_a_tribe_without_licence_is_refused(client, db, seeded, monkeypatch):
    import app.licensing as licensing
    monkeypatch.setattr(licensing, "ENFORCED", True)
    monkeypatch.setattr(licensing, "open_tribe_ids", lambda db, today=None: {seeded["t2"]})
    secret = _key(db, tribe_id=seeded["t1"])
    r = client.get("/api/reports/dashboard.html", headers={"Authorization": f"Bearer {secret}"})
    assert r.status_code == 403 and r.json()["detail"] == licensing.BLOCKED_DETAIL
    # A cross-tribe key works, without the closed tribe's squads.
    cross = _key(db)
    html = client.get("/api/reports/dashboard.html", headers={"Authorization": f"Bearer {cross}"}).text
    assert "Squad C" in html and "Squad A" not in html


def test_a_cross_tribe_key_still_reads_every_tribe(client, db, seeded):
    secret = _key(db)
    html = client.get("/api/reports/dashboard.html", headers={"Authorization": f"Bearer {secret}"}).text
    assert "Squad A" in html and "Squad C" in html


# 4. OIDC: an administrator is linked by email only on a verified address -----

_OIDC_CFG = {"allowed_email_domains": [], "require_approval": False, "group_role_mappings": []}


def _boss(db):
    u = User(email="boss@test", display_name="Boss", role="admin", status="active",
             password_hash=hash_password("pw"))
    db.add(u)
    db.commit()
    return u


def test_an_admin_is_not_linked_by_an_unverified_email(db, seeded):
    from fastapi import HTTPException
    _boss(db)
    with pytest.raises(HTTPException) as exc:
        auth_router._provision(db, subject="idp-1", email="boss@test", name="x", groups=None,
                               cfg=_OIDC_CFG, source="oidc", email_verified=None)
    assert exc.value.status_code == 403
    db.rollback()
    assert db.scalar(select(User).where(User.email == "boss@test")).auth_subject is None
    u = auth_router._provision(db, subject="idp-1", email="boss@test", name="x", groups=None,
                               cfg=_OIDC_CFG, source="oidc", email_verified=True)
    assert u.auth_subject == "idp-1"


def test_a_non_admin_is_still_linked_without_email_verified(db, seeded):
    u = auth_router._provision(db, subject="idp-2", email=seeded["member"], name="x", groups=None,
                               cfg=_OIDC_CFG, source="oidc", email_verified=None)
    assert u.email == seeded["member"] and u.auth_subject == "idp-2"


# 5. The fake seed -------------------------------------------------------------

def test_the_fake_seed_refuses_to_run_unless_asked(monkeypatch):
    from app import seed_fake
    monkeypatch.delenv("ALLOW_FAKE_SEED", raising=False)
    monkeypatch.setattr(seed_fake, "SessionLocal", lambda: pytest.fail("must not open the database"))
    with pytest.raises(SystemExit):
        seed_fake.main()


def test_the_fake_seed_password_is_chosen_or_random(monkeypatch):
    from app import seed_fake
    monkeypatch.setenv("FAKE_SEED_PASSWORD", "chosen-one")
    assert seed_fake._password() == "chosen-one"
    monkeypatch.delenv("FAKE_SEED_PASSWORD")
    a, b = seed_fake._password(), seed_fake._password()
    assert a != b and a != "test" and len(a) >= 12


# 6. IdP group priority ----------------------------------------------------------

def test_the_contributor_ranks_between_member_and_squad_leader():
    from app.authconfig import role_from_groups
    cfg = {"group_role_mappings": [{"group": "m", "role": "member"}, {"group": "c", "role": "contributor"},
                                   {"group": "s", "role": "squad_leader"}]}
    assert role_from_groups(cfg, ["m", "c"]) == "contributor"
    assert role_from_groups(cfg, ["c", "m"]) == "contributor"
    assert role_from_groups(cfg, ["c", "s"]) == "squad_leader"


# 7. Outbound guard -------------------------------------------------------------

def test_an_ipv4_mapped_metadata_address_is_refused():
    from app.netguard import BlockedURL, check_outbound_host, check_outbound_url
    with pytest.raises(BlockedURL):
        check_outbound_url("http://[::ffff:169.254.169.254]/latest/meta-data/")
    with pytest.raises(BlockedURL):
        check_outbound_host("::ffff:169.254.169.254", 25)
    check_outbound_url("http://127.0.0.1:8080/realms/x")  # a local IdP stays allowed
    check_outbound_host("10.1.2.3", 25)                    # a private relay too


def test_a_name_that_does_not_resolve_is_refused(monkeypatch):
    from app import netguard

    def fail(host, port):
        raise socket.gaierror("no such name")

    monkeypatch.setattr(netguard, "_resolve", fail)
    with pytest.raises(netguard.BlockedURL):
        netguard.check_outbound_url("https://nowhere.example/")
    with pytest.raises(netguard.BlockedURL):
        netguard.check_outbound_host("nowhere.example", 25)


def test_smtp_and_syslog_never_reach_the_metadata_address(monkeypatch):
    from app import logexport, mail
    monkeypatch.setattr(mail.smtplib, "SMTP", lambda *a, **k: pytest.fail("must not connect"))
    cfg = {"enabled": True, "host": "169.254.169.254", "port": 25, "from_addr": "a@b"}
    assert mail.send_email(cfg, "x@y", "s", "b") is False
    assert "169.254.169.254" in mail.last_error()
    ok, message = logexport.export_entries(
        {"destination": "syslog", "syslog_host": "169.254.169.254", "syslog_port": 514},
        [logexport.sample_entry()])
    assert ok is False and "réservée" in message


# 8. Session token -----------------------------------------------------------------

def _forge(**claims):
    now = datetime.now(timezone.utc)
    base = {"sub": "1", "iat": int(now.timestamp()), "aud": "tfu-session",
            "exp": int((now + timedelta(hours=1)).timestamp())}
    base.update(claims)
    return jwt.encode({k: v for k, v in base.items() if v is not None}, settings.secret_key, algorithm="HS256")


def test_a_session_token_needs_its_audience_and_its_claims():
    from app.security import create_session_token, decode_session_claims
    assert decode_session_claims(create_session_token(7))["sub"] == 7
    assert decode_session_claims(_forge())["sub"] == 1
    assert decode_session_claims(_forge(aud=None)) is None          # no audience
    assert decode_session_claims(_forge(aud="other-app")) is None   # another audience
    assert decode_session_claims(_forge(iat=None)) is None
    assert decode_session_claims(_forge(exp=None)) is None


def test_the_login_flow_cookie_has_its_own_key():
    from starlette.middleware.sessions import SessionMiddleware
    from app.main import app
    from app.security import derived_key
    mw = next(m for m in app.user_middleware if m.cls is SessionMiddleware)
    key = mw.kwargs["secret_key"]
    assert key == derived_key("starlette-session") and key != settings.secret_key


# 9. CSRF exemption: only an API key header ----------------------------------------

def test_only_an_api_key_header_skips_the_csrf_check(client, seeded):
    login(client, seeded["member"])
    for header in ("Basic Zm9vOmJhcg==", "Bearer not-a-key", "Token x"):
        r = client.put("/api/auth/me/preferences", json={},
                       headers={"Origin": "https://evil.example", "Authorization": header})
        assert r.status_code == 403 and "origine" in r.json()["detail"], header
    r = client.put("/api/auth/me/preferences", json={},
                   headers={"Origin": "https://evil.example", "Authorization": "Bearer trt_dead_beef"})
    assert "origine" not in r.text
