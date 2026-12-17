"""Backend audit fixes: each finding, locked by a test.

Escalations through delegated tabs (import, tribes, personas, accounts), the
access screen of a tribe leader, SCIM and SAML, and three data losses (squad
delete, re-import, OTDs). One test per finding, named after what it protects.
"""
import importlib.util
import io
from pathlib import Path

import pytest
import yaml
from sqlalchemy import select

from app import import_org as mod
from app.models import Initiative, Otd, RoadmapItem, Squad, Tribe, User
from app.personasconfig import get_personas, set_personas
from app.security import hash_password, verify_password
from tests.conftest import initiative, login


def _give_tabs(db, role, tabs):
    personas = get_personas(db)
    for p in personas:
        if p["key"] == role:
            p["admin_tabs"] = list(tabs)
    set_personas(db, personas)
    db.commit()


def _user(db, email):
    return db.scalar(select(User).where(User.email == email))


def _org(tribe="Tribe One", leader=None, squads=()):
    return {"year": 2026, "tribe": {"name": tribe, "leader": leader or {}},
            "squads": list(squads), "initiatives": [], "platforms": []}


def _yaml_file(data):
    return {"file": ("org.yaml", io.BytesIO(yaml.safe_dump(data).encode()), "application/x-yaml")}


# 1. Imported accounts had the known password "changeme" -------------------------

def test_imported_leaders_get_no_password_by_default(db, client, monkeypatch):
    monkeypatch.setattr(mod, "DEFAULT_PASSWORD", None)
    mod.import_org(db, _org("Cloud", {"name": "Ada", "email": "ada@example.com"}))
    ada = _user(db, "ada@example.com")
    assert ada.status == "active" and ada.password_hash is None
    r = client.post("/api/auth/login", json={"email": "ada@example.com", "password": "changeme"})
    assert r.status_code == 401


def test_an_explicit_import_password_is_still_used(db, monkeypatch):
    monkeypatch.setattr(mod, "DEFAULT_PASSWORD", "a-chosen-import-password")
    mod.import_org(db, _org("Cloud", {"name": "Ada", "email": "ada@example.com"}))
    assert verify_password("a-chosen-import-password", _user(db, "ada@example.com").password_hash)


def test_the_migration_clears_the_old_import_password_but_not_an_admins(db, seeded):
    path = Path(__file__).resolve().parent.parent / "alembic" / "versions" / "0062_import_default_password.py"
    spec = importlib.util.spec_from_file_location("mig0062", path)
    mig = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mig)
    leader = _user(db, seeded["sl_a"])
    admin = _user(db, seeded["admin"])
    leader.password_hash = hash_password("changeme")
    admin.password_hash = hash_password("changeme")
    db.commit()
    before = leader.session_version
    assert mig.clear_default_passwords(db.connection()) == 1
    db.commit()
    db.expire_all()
    assert _user(db, seeded["sl_a"]).password_hash is None
    assert _user(db, seeded["sl_a"]).session_version == before + 1
    assert _user(db, seeded["admin"]).password_hash is not None
    assert _user(db, seeded["sl_b"]).password_hash is not None   # another password: kept


# 2. and 15. Import by a delegate, and leaders moved between tribes --------------

def test_an_import_delegate_imports_their_own_tribe_and_names_no_tribe_leader(db, client, seeded):
    _give_tabs(db, "squad_leader", ["import"])
    login(client, seeded["sl_a"])
    with pytest.raises(ValueError, match="propre tribe"):
        mod.import_org(db, _org("Tribe Two"), User(id=1, role="tribe_leader", tribe_id=seeded["t1"]))
    db.rollback()
    data = _org("Tribe One", {"name": "SL A", "email": seeded["sl_a"]},
                [{"name": "Squad A", "leader": {"name": "Tribe2", "email": seeded["tribe2"]}}])
    r = client.post("/api/admin/import-org", files=_yaml_file(data))
    assert r.status_code == 200, r.text
    db.expire_all()
    assert _user(db, seeded["sl_a"]).role == "squad_leader"            # not promoted to tribe leader
    t2 = _user(db, seeded["tribe2"])
    assert (t2.role, t2.tribe_id) == ("tribe_leader", seeded["t2"])   # out of reach, untouched
    assert any("tribe leader" in w for w in r.json()["warnings"])
    assert client.post("/api/admin/import-org", files=_yaml_file(_org("Tribe Two"))).status_code == 400


def test_a_reimport_does_not_move_a_tribe_leader_to_another_tribe(db, seeded):
    summary = mod.import_org(db, _org("Tribe Two", squads=[
        {"name": "Squad C", "leader": {"name": "Tribe", "email": seeded["tribe"]}}]))
    t = _user(db, seeded["tribe"])
    assert (t.role, t.tribe_id) == ("tribe_leader", seeded["t1"])
    assert any(seeded["tribe"] in w for w in summary["warnings"])


# 3. A Tribes delegate made themselves leader of a new tribe ---------------------

def test_a_tribes_delegate_cannot_name_a_tribe_leader(db, client, seeded):
    _give_tabs(db, "squad_leader", ["tribes"])
    login(client, seeded["sl_a"])
    r = client.post("/api/tribes", json={"name": "Mine", "leader_user_id": seeded["sl_a_id"]})
    assert r.status_code == 403
    assert _user(db, seeded["sl_a"]).role == "squad_leader"
    assert db.scalar(select(Tribe).where(Tribe.name == "Mine")) is None


# 4. and 5. A tribe leader revoking a peer, or acting with no tribe ---------------

def test_a_tribe_leader_cannot_revoke_another_tribe_leader_of_the_tribe(db, client, seeded):
    peer = User(email="peer@test", display_name="Peer", role="tribe_leader", tribe_id=seeded["t1"],
                password_hash=hash_password("pw"))
    custom = User(email="custom@test", display_name="Custom", role="steerco_boss", tribe_id=seeded["t1"])
    db.add_all([peer, custom])
    db.commit()
    login(client, seeded["tribe"])
    assert client.post(f"/api/access-requests/{peer.id}/deny", json={}).status_code == 403
    assert client.post(f"/api/access-requests/{custom.id}/deny", json={}).status_code == 403
    emails = {a["email"] for a in client.get("/api/access-requests/accounts").json()["accounts"]}
    assert "peer@test" not in emails and "custom@test" not in emails
    assert seeded["tribe"] in emails and seeded["member"] in emails   # self shown, members managed
    assert client.post(f"/api/access-requests/{seeded['member_id']}/deny", json={}).status_code == 200


def test_a_tribe_leader_without_a_tribe_reviews_nothing(db, client, seeded):
    lost = User(email="lost@test", display_name="Lost", role="tribe_leader", tribe_id=None,
                password_hash=hash_password("pw"))
    loose = User(email="loose@test", display_name="Loose", role="member", tribe_id=None, status="active")
    pending = User(email="pend@test", display_name="Pend", role="member", tribe_id=None, status="pending")
    db.add_all([lost, loose, pending])
    db.commit()
    login(client, "lost@test")
    assert client.get("/api/access-requests/accounts").status_code == 403
    assert client.post(f"/api/access-requests/{loose.id}/deny", json={}).status_code == 403
    assert client.post(f"/api/access-requests/{pending.id}/approve",
                       json={"role": "member", "tribe_id": None, "squad_id": None}).status_code == 403
    db.expire_all()
    assert db.get(User, loose.id).status == "active" and db.get(User, pending.id).status == "pending"


# 6. A local password set at creation by a non-admin -----------------------------

def test_only_the_admin_sets_a_password_when_creating_an_account(db, client, seeded):
    login(client, seeded["tribe"])
    body = {"email": "new@test", "display_name": "New", "role": "member", "tribe_id": seeded["t1"],
            "password": "a-long-enough-password"}
    assert client.post("/api/admin/users", json=body).status_code == 403
    assert client.post("/api/admin/users", json={**body, "password": None}).status_code == 201
    login(client, seeded["admin"])
    assert client.post("/api/admin/users", json={**body, "email": "short@test", "password": "short"}).status_code == 422
    assert client.post("/api/admin/users", json={**body, "email": "ok@test"}).status_code == 201


# 7. SCIM and the statuses the application decided -------------------------------

def _scim(client, seeded):
    login(client, seeded["admin"])
    client.put("/api/admin/directory-config", json={"scim_enabled": True})
    tok = client.post("/api/admin/directory-config/scim-token").json()["token"]
    client.cookies.clear()
    return {"Content-Type": "application/scim+json", "Authorization": f"Bearer {tok}"}


def _set(client, auth, uid, active):
    return client.patch(f"/scim/v2/Users/{uid}", headers=auth,
                        json={"Operations": [{"op": "replace", "path": "active", "value": active}]})


def test_scim_never_changes_an_administrators_status(db, client, seeded):
    other = User(email="admin2@test", display_name="Admin 2", role="admin", password_hash=hash_password("pw"))
    db.add(other)
    db.commit()
    auth = _scim(client, seeded)
    assert _set(client, auth, other.id, False).status_code == 403
    assert client.delete(f"/scim/v2/Users/{other.id}", headers=auth).status_code == 403
    db.expire_all()
    assert db.get(User, other.id).status == "active"
    # Saying "active" for an admin who is active changes nothing and is accepted.
    assert _set(client, auth, other.id, True).status_code == 200


def test_scim_does_not_undo_a_revocation_nor_skip_an_approval(db, client, seeded):
    pending = User(email="pend@test", display_name="Pend", role="member", status="pending")
    db.add(pending)
    db.commit()
    login(client, seeded["admin"])
    assert client.post(f"/api/access-requests/{seeded['member_id']}/deny", json={}).status_code == 200
    auth = _scim(client, seeded)
    assert _set(client, auth, seeded["member_id"], True).json()["active"] is False
    assert _set(client, auth, pending.id, True).json()["active"] is False
    db.expire_all()
    assert db.get(User, seeded["member_id"]).status == "disabled"
    assert db.get(User, pending.id).status == "pending"
    # What SCIM disabled, SCIM brings back; deactivating a non-admin still works.
    assert _set(client, auth, seeded["sl_a_id"], False).json()["active"] is False
    assert _set(client, auth, seeded["sl_a_id"], True).json()["active"] is True


# 8. SAML: the browser that finishes the login is the one that started it ---------

def test_saml_acs_wants_the_request_cookie_of_the_browser(db, client, monkeypatch):
    import base64
    from app import saml
    from app.config import settings
    from app.routers import auth as auth_router
    monkeypatch.setattr(auth_router, "get_auth_config", lambda db, request=None: {"saml_enabled": True})
    monkeypatch.setattr(settings, "cookie_secure", True)
    saml.remember_request(db, "ONELOGIN_attacker")
    db.commit()
    resp = base64.b64encode(b'<samlp:Response xmlns:samlp="urn:oasis:names:tc:SAML:2.0:protocol" '
                            b'InResponseTo="ONELOGIN_attacker"/>').decode()
    # The victim's browser has no cookie for that request: refused, and the
    # attacker's request id is not even spent.
    assert client.post("/api/auth/saml/acs", data={"SAMLResponse": resp}).status_code == 401
    assert saml.consume_request(db, "ONELOGIN_attacker") is True


def test_saml_binding_rule(monkeypatch):
    from types import SimpleNamespace
    from app.config import settings
    from app.routers.auth import SAML_REQUEST_COOKIE, _saml_binding_ok

    def req(cookies, scheme="http"):
        return SimpleNamespace(cookies=cookies, url=SimpleNamespace(scheme=scheme))

    monkeypatch.setattr(settings, "cookie_secure", True)
    assert _saml_binding_ok(req({SAML_REQUEST_COOKIE: "ID1"}), "ID1") is True
    assert _saml_binding_ok(req({SAML_REQUEST_COOKIE: "ID2"}), "ID1") is False
    assert _saml_binding_ok(req({}), "ID1") is False
    monkeypatch.setattr(settings, "cookie_secure", False)   # plain HTTP: the cookie cannot travel cross-site
    assert _saml_binding_ok(req({}), "ID1") is True
    # Behind TLS the check applies even when COOKIE_SECURE was left unset.
    assert _saml_binding_ok(req({}, "https"), "ID1") is False
    assert _saml_binding_ok(req({SAML_REQUEST_COOKIE: "ID1"}, "https"), "ID1") is True


# 9. A Personas delegate widening their own persona's capabilities --------------

def test_a_personas_delegate_cannot_change_their_own_capabilities(db, client, seeded):
    _give_tabs(db, "tribe_leader", ["personas", "tribe", "users"])
    login(client, seeded["tribe"])
    personas = client.get("/api/admin/personas").json()["personas"]
    for p in personas:
        if p["key"] == "tribe_leader":
            p["caps"] = {**p["caps"], "reporting": True}
    assert client.put("/api/admin/personas", json={"personas": personas}).status_code == 403
    # Left out of the list, a built-in would return to its defaults: a change too.
    narrowed = get_personas(db)
    for p in narrowed:
        if p["key"] == "tribe_leader":
            p["caps"] = {**p["caps"], "exports": False}
    set_personas(db, narrowed)
    db.commit()
    personas = [p for p in client.get("/api/admin/personas").json()["personas"] if p["key"] != "tribe_leader"]
    assert client.put("/api/admin/personas", json={"personas": personas}).status_code == 403
    # Another persona's capabilities stay editable.
    personas = client.get("/api/admin/personas").json()["personas"]
    for p in personas:
        if p["key"] == "member":
            p["caps"] = {**p["caps"], "exports": True}
    assert client.put("/api/admin/personas", json={"personas": personas}).status_code == 200


# 10. and 11. Initiatives --------------------------------------------------------

def test_a_leader_of_a_squad_in_another_tribe_lists_that_tribes_initiatives(db, client, seeded):
    sq = db.get(Squad, seeded["squad_c"])
    sq.leader_user_id = seeded["sl_a_id"]
    db.commit()
    other = initiative(seeded["t2"], 2026, "Ailleurs")
    initiative(seeded["t1"], 2026, "Ici")
    login(client, seeded["sl_a"])
    rows = client.get(f"/api/initiatives?tribe_id={seeded['t2']}&year=2026").json()
    assert [r["id"] for r in rows] == [other]
    # A tribe they report for nothing in stays out of reach (their own is listed).
    login(client, seeded["sl_b"])
    rows = client.get(f"/api/initiatives?tribe_id={seeded['t2']}&year=2026").json()
    assert {r["tag"] for r in rows} == {"Ici"}


def test_a_tag_or_title_of_spaces_only_is_refused(db, client, seeded):
    login(client, seeded["tribe"])
    base = {"tribe_id": seeded["t1"], "year": 2026, "tag": "Socle", "title": "Le socle"}
    assert client.post("/api/initiatives", json={**base, "tag": "   "}).status_code == 422
    assert client.post("/api/initiatives", json={**base, "title": "   "}).status_code == 422
    r = client.post("/api/initiatives", json=base)
    assert r.status_code == 201
    iid = r.json()["id"]
    assert client.put(f"/api/initiatives/{iid}", json={"tag": "  "}).status_code == 422
    assert client.put(f"/api/initiatives/{iid}", json={"title": "  "}).status_code == 422
    db.expire_all()
    assert (db.get(Initiative, iid).tag, db.get(Initiative, iid).title) == ("Socle", "Le socle")


# 12. and 13. Squads --------------------------------------------------------------

def test_deleting_a_squad_with_an_otd_is_refused(db, client, seeded):
    ini = initiative(seeded["t1"], 2026)
    item = RoadmapItem(squad_id=seeded["squad_b"], title="B", quarter=1, year=2026, initiative_id=ini)
    db.add(item)
    db.flush()
    db.add(Otd(tribe_id=seeded["t1"], year=2026, squad_id=seeded["squad_b"], roadmap_item_id=item.id, title="OTD"))
    db.commit()
    login(client, seeded["admin"])
    r = client.delete(f"/api/squads/{seeded['squad_b']}")
    assert r.status_code == 409 and "OTD" in r.json()["detail"]
    db.expire_all()
    assert db.get(Squad, seeded["squad_b"]) is not None and db.query(Otd).count() == 1


def test_moving_a_squad_into_a_tribe_that_has_its_name_is_refused(db, client, seeded):
    db.add(Squad(name="Squad A", tribe_id=seeded["t2"], display_order=9))
    db.commit()
    login(client, seeded["admin"])
    r = client.put(f"/api/squads/{seeded['squad_a']}", json={"tribe_id": seeded["t2"]})
    assert r.status_code == 409
    db.expire_all()
    assert db.get(Squad, seeded["squad_a"]).tribe_id == seeded["t1"]


# 14. A re-import wiped what was set in the app since ----------------------------

def test_a_reimport_keeps_what_the_file_does_not_say(db, seeded):
    sq = db.get(Squad, seeded["squad_a"])
    sq.description, sq.display_order, sq.budget_enabled = "Ecrite dans l'app", 7, True
    db.commit()
    data = _org("Tribe One", squads=[{"name": "Squad A", "leader": {}, "products": ["P"], "hardware": [],
                                      "kpis_enabled": True, "budget_enabled": None}])
    mod.import_org(db, data)
    db.expire_all()
    sq = db.get(Squad, seeded["squad_a"])
    assert sq.description == "Ecrite dans l'app" and sq.display_order == 7
    assert sq.budget_enabled is True
    assert sq.leader_user_id == seeded["sl_a_id"]          # a blank leader cell removes nobody
    assert sq.products == ["P"]


def test_a_blank_budget_cell_reads_as_not_said():
    from tests.test_import_org import HEADERS, _minimal_workbook
    rows = {"Squads": [HEADERS["Squads"], ["Landing Zone", None, None, None, None, None, None],
                       ["Run", None, None, None, None, None, "oui"]]}
    data = mod.read_upload("org.xlsx", _minimal_workbook(**rows))
    assert data["squads"][0]["budget_enabled"] is None
    assert data["squads"][1]["budget_enabled"] is True


# 16. One query for the dependents of a squad's jalons ---------------------------

def test_squad_detail_counts_dependents_in_one_query(db, seeded, monkeypatch):
    from app import jalondeps, serializers
    ini = initiative(seeded["t1"], 2026)
    for i in range(4):
        db.add(RoadmapItem(squad_id=seeded["squad_a"], title=f"J{i}", quarter=1, year=2026, initiative_id=ini))
    db.commit()
    calls = []
    real = jalondeps.dependents_counts
    monkeypatch.setattr(jalondeps, "dependents_counts", lambda s, ids: calls.append(list(ids)) or real(s, ids))
    detail = serializers.squad_detail(db.get(Squad, seeded["squad_a"]), 2026, 14)
    assert len(detail.roadmap_items) == 4 and len(calls) == 1
    assert all(r.dependents_count == 0 for r in detail.roadmap_items)
    # Called alone, the jalon serializer still counts for itself.
    one = serializers.roadmap_item_out(db.scalars(select(RoadmapItem)).first())
    assert one.dependents_count == 0
