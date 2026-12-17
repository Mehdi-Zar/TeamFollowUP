import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.models import Squad, Tribe, User
from app.security import hash_password

engine = create_engine(
    "sqlite+pysqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
    future=True,
)
TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)


@event.listens_for(engine, "connect")
def _enforce_foreign_keys(dbapi_connection, _record):
    """SQLite ignores foreign keys unless asked, and the silence was expensive.

    Production runs PostgreSQL, which enforces them. The suite ran on a SQLite
    that did not, so a whole class of defect was invisible here and fatal there:
    `DELETE /api/admin/users/{id}` returned 500 on any account that had ever
    logged in, because nineteen tables reference `users` with NO ACTION and
    nothing detached them first. 402 tests passed over that.
    """
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


def _override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


app.dependency_overrides[get_db] = _override_get_db

# Les fixtures creent leurs tribes librement: la licence n'est appliquee que dans
# les tests qui la testent (test_licence, qui la rallume).
import app.licensing as _licensing  # noqa: E402

_licensing.ENFORCED = False


@pytest.fixture(autouse=True)
def _test_hostnames_resolve(monkeypatch):
    """netguard refuses a host that does not resolve (fail closed). The tests use
    made-up names (smtp.internal, login.example.com, relay) behind fake clients:
    those resolve here to a public documentation address (TEST-NET-3), while a
    real name or an IP literal is still checked as it is."""
    from app import netguard
    real = netguard._resolve

    def resolve(host, port):
        try:
            return real(host, port)
        except OSError:
            return {"203.0.113.10"}

    monkeypatch.setattr(netguard, "_resolve", resolve)


@pytest.fixture()
def db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    session = TestingSessionLocal()
    try:
        _all_modules_available(session)
        yield session
    finally:
        session.close()


def _all_modules_available(session) -> None:
    """Monte la base de test avec les services optionnels disponibles.

    Le fil, les conges, la comitologie et le steerco sont eteints dans une
    installation neuve: ce sont des services en plus. La plupart des tests ne
    testent pas l'interrupteur mais ce qu'il y a derriere, et repeter la meme
    ligne de preparation dans chacun n'aurait rien appris a personne. La valeur
    par defaut, elle, reste gardee la ou elle est ecrite
    (test_modules.test_the_optional_services_start_off).
    """
    from app.modulesconfig import set_modules

    set_modules(session, {"feed": {"enabled": True}, "leaves": {"enabled": True}})
    session.commit()


@pytest.fixture()
def seeded(db):
    t1 = Tribe(name="Tribe One", display_order=1)
    t2 = Tribe(name="Tribe Two", display_order=2)
    db.add_all([t1, t2])
    db.flush()

    admin = User(email="admin@test", display_name="Admin", role="admin",
                 is_break_glass=True, password_hash=hash_password("pw"))
    tribe = User(email="tribe@test", display_name="Tribe", role="tribe_leader", tribe_id=t1.id, password_hash=hash_password("pw"))
    tribe2 = User(email="tribe2@test", display_name="Tribe2", role="tribe_leader", tribe_id=t2.id, password_hash=hash_password("pw"))
    sl_a = User(email="sl_a@test", display_name="SL A", role="squad_leader", tribe_id=t1.id, password_hash=hash_password("pw"))
    sl_b = User(email="sl_b@test", display_name="SL B", role="squad_leader", tribe_id=t1.id, password_hash=hash_password("pw"))
    member = User(email="member@test", display_name="Member", role="member", tribe_id=t1.id, password_hash=hash_password("pw"))
    db.add_all([admin, tribe, tribe2, sl_a, sl_b, member])
    db.flush()

    squad_a = Squad(name="Squad A", tribe_id=t1.id, leader_user_id=sl_a.id, display_order=1)
    squad_b = Squad(name="Squad B", tribe_id=t1.id, leader_user_id=sl_b.id, display_order=2)
    squad_c = Squad(name="Squad C", tribe_id=t2.id, display_order=3)  # other tribe
    db.add_all([squad_a, squad_b, squad_c])
    db.commit()
    return {
        "admin": admin.email, "tribe": tribe.email, "tribe2": tribe2.email,
        "sl_a": sl_a.email, "sl_b": sl_b.email, "member": member.email,
        "squad_a": squad_a.id, "squad_b": squad_b.id, "squad_c": squad_c.id,
        "t1": t1.id, "t2": t2.id,
        # user ids (for endpoints that take an owner/user id, not an email)
        "sl_a_id": sl_a.id, "sl_b_id": sl_b.id, "member_id": member.id,
    }


@pytest.fixture()
def client():
    return TestClient(app)


def login(client: TestClient, email: str, password: str = "pw") -> TestClient:
    resp = client.post("/api/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return client


def diffusion(db, tribe_id=None, **patch) -> dict:
    """The first diffusion of a scope (None = the Direction), created if there is
    none, with ``patch`` applied and saved (tests). ``recipients`` (addresses)
    become the copies."""
    from app.reportconfig import create_diffusion, list_diffusions, normalize, save_diffusion
    if "recipients" in patch:
        patch["copies"] = [{"type": "email", "value": a} for a in patch.pop("recipients")]
    mine = list_diffusions(db, tribe_id, every=False)
    cfg = save_diffusion(db, normalize(mine[0], patch)) if mine else create_diffusion(db, tribe_id, patch)
    db.flush()
    return cfg


def initiative(tribe_id: int, year: int | None = None, tag: str = "Socle") -> int:
    """The id of the initiative ``tag`` of a tribe and a year, created when there
    is none (docs/41: every jalon belongs to one). ``year`` defaults to the
    reference year, the one the API uses when a request names none."""
    from app.generalconfig import reference_year
    from app.models import Initiative
    session = TestingSessionLocal()
    try:
        year = year if year is not None else reference_year(session)
        found = session.query(Initiative).filter_by(tribe_id=tribe_id, year=year, tag=tag).first()
        if found is None:
            found = Initiative(tribe_id=tribe_id, year=year, tag=tag, title=tag)
            session.add(found)
            session.commit()
        return found.id
    finally:
        session.close()


def jalon_initiative(squad_id: int, year: int | None = None, tag: str = "Socle") -> int:
    """The initiative a test jalon of this squad goes in (see ``initiative``)."""
    session = TestingSessionLocal()
    try:
        tribe_id = session.get(Squad, squad_id).tribe_id
    finally:
        session.close()
    return initiative(tribe_id, year, tag)
