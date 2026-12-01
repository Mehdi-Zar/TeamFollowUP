"""The licence: tribes counted against it, and read-only after its grace period."""
import base64
import json
from datetime import date, timedelta

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

import app.licensing as lic
from tests.conftest import login

KEY = Ed25519PrivateKey.generate()


def _b64e(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def token(key=KEY, **payload) -> str:
    body = {"id": "L-TEST", "customer": "Client", "tribes": 3, "issued": "2026-01-01",
            "expires": None, "grace_days": 30}
    body.update(payload)
    raw = json.dumps(body).encode()
    return f"TFU1.{_b64e(raw)}.{_b64e(key.sign(raw))}"


@pytest.fixture(autouse=True)
def enforced(monkeypatch):
    pub = KEY.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    monkeypatch.setattr(lic, "PUBLIC_KEYS", [base64.b64encode(pub).decode()])
    monkeypatch.setattr(lic, "ENFORCED", True)


def _install(client, seeded, tok):
    login(client, seeded["admin"])
    return client.put("/api/admin/licence", json={"token": tok})


def test_without_licence_one_tribe_and_no_new_one(client, seeded):
    login(client, seeded["admin"])
    st = client.get("/api/admin/licence").json()
    assert st["state"] == "none" and st["tribes_allowed"] == 1 and st["tribes_used"] == 2
    assert st["over_quota"] is True
    r = client.post("/api/tribes", json={"name": "Tribe Three"})
    assert r.status_code == 403 and "1 tribe" in r.json()["detail"]
    # Nothing existing breaks: the tribes already there keep working.
    assert client.put(f"/api/tribes/{seeded['t1']}", json={"name": "Tribe One bis"}).status_code == 200


def test_licence_allows_tribes_up_to_its_count(client, seeded):
    r = _install(client, seeded, token(tribes=3))
    assert r.status_code == 200, r.text
    assert r.json()["state"] == "valid" and r.json()["tribes_allowed"] == 3
    assert client.post("/api/tribes", json={"name": "Tribe Three"}).status_code == 201
    r = client.post("/api/tribes", json={"name": "Tribe Four"})
    assert r.status_code == 403 and "3 tribe" in r.json()["detail"]


def test_forged_or_tampered_licence_is_refused(client, seeded):
    other = Ed25519PrivateKey.generate()
    r = _install(client, seeded, token(key=other))
    assert r.status_code == 400 and "signature" in r.json()["detail"]
    good = token(tribes=3).split(".")
    forged = json.dumps({"id": "X", "customer": "C", "tribes": 99}).encode()
    r = client.put("/api/admin/licence", json={"token": f"TFU1.{_b64e(forged)}.{good[2]}"})
    assert r.status_code == 400
    assert client.put("/api/admin/licence", json={"token": "n'importe quoi"}).status_code == 400
    assert client.get("/api/admin/licence").json()["state"] == "none"


def test_only_the_admin_sees_and_installs_the_licence(client, seeded):
    login(client, seeded["tribe"])
    assert client.get("/api/admin/licence").status_code == 403
    assert client.put("/api/admin/licence", json={"token": token()}).status_code == 403


def test_end_date_warns_then_grace_then_read_only(client, seeded):
    soon = (date.today() + timedelta(days=10)).isoformat()
    assert _install(client, seeded, token(expires=soon)).json()["state"] == "expiring"
    past = (date.today() - timedelta(days=5)).isoformat()
    st = _install(client, seeded, token(expires=past)).json()
    assert st["state"] == "grace" and st["read_only"] is False

    long_ago = (date.today() - timedelta(days=60)).isoformat()
    st = _install(client, seeded, token(expires=long_ago)).json()
    assert st["state"] == "expired" and st["read_only"] is True
    assert client.get("/api/config").json()["licence_read_only"] is True

    # The admin still writes (a new licence, and the rest)...
    assert client.put(f"/api/tribes/{seeded['t1']}", json={"name": "Tribe One bis"}).status_code == 200
    # ...everyone else reads, and only reads.
    client.post("/api/auth/logout")
    login(client, seeded["tribe"])
    assert client.get("/api/squads").status_code == 200
    r = client.put(f"/api/tribes/{seeded['t1']}", json={"name": "Autre"})
    assert r.status_code == 403 and "Licence expirée" in r.json()["detail"]

    # A renewed licence lifts it at once.
    client.post("/api/auth/logout")
    _install(client, seeded, token(expires=None))
    client.post("/api/auth/logout")
    login(client, seeded["tribe"])
    assert client.put(f"/api/tribes/{seeded['t1']}", json={"name": "Autre"}).status_code == 200


def test_org_import_respects_the_licence(db, seeded):
    from app.import_org import import_org
    with pytest.raises(ValueError, match="1 tribe"):
        import_org(db, {"tribe": {"name": "Nouvelle tribe"}})
