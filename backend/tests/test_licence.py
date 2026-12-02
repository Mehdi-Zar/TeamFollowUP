"""Licences: one per tribe, matched on its name; a tribe without one is a name only."""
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


def token(tribe="Tribe One", key=KEY, **payload) -> str:
    body = {"id": "L-TEST", "customer": "Client", "tribe": tribe, "issued": "2026-01-01",
            "expires": None, "grace_days": 30}
    body.update(payload)
    raw = json.dumps(body).encode()
    return f"TFU2.{_b64e(raw)}.{_b64e(key.sign(raw))}"


@pytest.fixture(autouse=True)
def enforced(monkeypatch):
    pub = KEY.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    monkeypatch.setattr(lic, "PUBLIC_KEYS", [base64.b64encode(pub).decode()])
    monkeypatch.setattr(lic, "ENFORCED", True)
    lic._verified.cache_clear()


def _install(client, seeded, tok):
    login(client, seeded["admin"])
    return client.put("/api/admin/licence", json={"token": tok})


def _relog(client, email):
    client.post("/api/auth/logout")
    return login(client, email)


def test_without_any_licence_only_the_admin_works(client, seeded):
    login(client, seeded["admin"])
    st = client.get("/api/admin/licence").json()
    assert st["open_count"] == 0 and st["alert"] is True
    assert {t["state"] for t in st["tribes"]} == {"none"}
    # The admin still works, and declares tribes freely.
    assert client.post("/api/tribes", json={"name": "Tribe Three"}).status_code == 201
    # Everyone else is kept out, and told why.
    _relog(client, seeded["tribe"])
    assert client.get("/api/auth/me").json()["licence_blocked"] is True
    r = client.get("/api/squads")
    assert r.status_code == 403 and r.json()["detail"] == "licence_missing"


def test_a_licence_opens_its_tribe_by_name(client, seeded):
    # Case and spacing aside: "tribe  ONE" opens "Tribe One".
    r = _install(client, seeded, token(tribe="tribe  ONE"))
    assert r.status_code == 200, r.text
    rows = {t["name"]: t for t in r.json()["tribes"]}
    assert rows["Tribe One"]["open"] and rows["Tribe One"]["state"] == "valid"
    assert not rows["Tribe Two"]["open"] and rows["Tribe Two"]["state"] == "none"
    _relog(client, seeded["tribe"])
    assert client.get("/api/auth/me").json()["licence_blocked"] is False
    assert client.get("/api/squads").status_code == 200
    # The leader of the closed tribe stays out.
    _relog(client, seeded["tribe2"])
    assert client.get("/api/squads").status_code == 403


def test_a_closed_tribe_is_a_name_only(client, seeded):
    _install(client, seeded, token(tribe="Tribe One"))
    # Its squads vanish, even for the admin, and the tribe stays listed.
    ids = {s["id"] for s in client.get("/api/squads").json()}
    assert seeded["squad_a"] in ids and seeded["squad_c"] not in ids
    assert {t["name"] for t in client.get("/api/tribes").json()} >= {"Tribe One", "Tribe Two"}
    assert client.get(f"/api/squads/{seeded['squad_c']}").status_code == 404
    # Nothing goes into it.
    r = client.post("/api/squads", json={"name": "Nouvelle", "tribe_id": seeded["t2"]})
    assert r.status_code == 403 and "Tribe Two" in r.json()["detail"]
    r = client.put(f"/api/squads/{seeded['squad_a']}", json={"tribe_id": seeded["t2"]})
    assert r.status_code == 403
    # A milestone of an open tribe may still depend on it, by name.
    tribes = client.get("/api/tribes").json()
    assert any(t["id"] == seeded["t2"] for t in tribes)
    # Its licence brings everything back.
    client.put("/api/admin/licence", json={"token": token(tribe="Tribe Two")})
    assert seeded["squad_c"] in {s["id"] for s in client.get("/api/squads").json()}


def test_forged_or_tampered_licence_is_refused(client, seeded):
    other = Ed25519PrivateKey.generate()
    r = _install(client, seeded, token(key=other))
    assert r.status_code == 400 and "signature" in r.json()["detail"]
    good = token().split(".")
    forged = json.dumps({"id": "X", "customer": "C", "tribe": "Tribe Two"}).encode()
    r = client.put("/api/admin/licence", json={"token": f"TFU2.{_b64e(forged)}.{good[2]}"})
    assert r.status_code == 400
    assert client.put("/api/admin/licence", json={"token": "n'importe quoi"}).status_code == 400
    assert client.get("/api/admin/licence").json()["open_count"] == 0


def test_only_the_admin_sees_and_installs_licences(client, seeded):
    _install(client, seeded, token())
    _relog(client, seeded["tribe"])
    assert client.get("/api/admin/licence").status_code == 403
    assert client.put("/api/admin/licence", json={"token": token(tribe="Tribe Two")}).status_code == 403


def test_end_date_warns_then_grace_then_closes(client, seeded):
    soon = (date.today() + timedelta(days=10)).isoformat()
    st = _install(client, seeded, token(expires=soon)).json()
    assert st["tribes"][0]["state"] == "expiring" and st["alert"] is True
    past = (date.today() - timedelta(days=5)).isoformat()
    st = client.put("/api/admin/licence", json={"token": token(expires=past)}).json()
    assert st["tribes"][0]["state"] == "grace" and st["tribes"][0]["open"] is True

    long_ago = (date.today() - timedelta(days=60)).isoformat()
    st = client.put("/api/admin/licence", json={"token": token(expires=long_ago)}).json()
    assert st["tribes"][0]["state"] == "expired" and st["tribes"][0]["open"] is False
    _relog(client, seeded["tribe"])
    assert client.get("/api/squads").status_code == 403

    # A renewed licence opens it again at once.
    _install(client, seeded, token(expires=None))
    _relog(client, seeded["tribe"])
    assert client.get("/api/squads").status_code == 200


def test_licensed_tribe_cannot_be_renamed_and_orphans_are_listed(client, seeded):
    _install(client, seeded, token(tribe="Tribe One"))
    r = client.put(f"/api/tribes/{seeded['t1']}", json={"name": "Autre nom"})
    assert r.status_code == 409
    # A licence whose tribe does not exist is shown apart, and can be removed.
    st = client.put("/api/admin/licence", json={"token": token(tribe="Fantome")}).json()
    assert [u["tribe"] for u in st["unmatched"]] == ["Fantome"]
    st = client.delete("/api/admin/licence", params={"tribe": "fantome"}).json()
    assert st["unmatched"] == []


def test_org_import_fills_only_a_licensed_tribe(db, seeded):
    from app.import_org import import_org
    with pytest.raises(ValueError, match="pas de licence"):
        import_org(db, {"tribe": {"name": "Nouvelle tribe"}, "squads": [{"name": "S1"}]})
