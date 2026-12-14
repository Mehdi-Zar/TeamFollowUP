"""Nature d'un jalon et dependances entre jalons (docs/42, ADR 0027).

- la nature (tech, func) est obligatoire a la creation, nulle (« a qualifier »)
  sur les jalons d'avant;
- un jalon peut attendre plusieurs jalons, de toute tribu; pas de boucle;
- ``late`` signale une dependance prevue plus tard, a risque ou bloquee, sans
  jamais toucher au statut;
- le jalon attendu voit qui l'attend; supprime, il laisse un texte.
"""
from datetime import datetime, timezone

from app import report as report_mod
from app.models import RoadmapItem
from tests.conftest import jalon_initiative, login

YEAR = datetime.now(timezone.utc).year


def _jalon(client, squad_id, title, quarter=2, nature="tech", deps=None, **extra):
    body = {"squad_id": squad_id, "year": YEAR, "quarter": quarter, "title": title, "nature": nature,
            "initiative_id": jalon_initiative(squad_id, YEAR, "LZ"), **extra}
    if deps is not None:
        body["dependency_list"] = deps
    r = client.post("/api/roadmap-items", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def test_nature_is_mandatory_at_creation(client, seeded):
    login(client, seeded["admin"])
    body = {"squad_id": seeded["squad_a"], "year": YEAR, "quarter": 1, "title": "Sans nature",
            "initiative_id": jalon_initiative(seeded["squad_a"], YEAR, "LZ")}
    assert client.post("/api/roadmap-items", json=body).status_code == 422
    assert client.post("/api/roadmap-items", json={**body, "nature": "autre"}).status_code == 422
    out = _jalon(client, seeded["squad_a"], "Socle", nature="tech")
    assert out["nature"] == "tech"
    r = client.put(f"/api/roadmap-items/{out['id']}", json={"nature": "func"})
    assert r.json()["nature"] == "func"


def test_an_older_jalon_reads_to_qualify(client, db, seeded):
    login(client, seeded["admin"])
    out = _jalon(client, seeded["squad_a"], "Ancien")
    db.get(RoadmapItem, out["id"]).nature = None
    db.commit()
    rows = client.get(f"/api/squads/{seeded['squad_a']}").json()["roadmap_items"]
    assert next(r for r in rows if r["id"] == out["id"])["nature"] is None


def test_a_jalon_waits_on_several_jalons_across_tribes(client, seeded):
    login(client, seeded["admin"])
    socle = _jalon(client, seeded["squad_a"], "Socle reseau", quarter=1)
    other = _jalon(client, seeded["squad_c"], "Annuaire", quarter=1)   # another tribe
    feat = _jalon(client, seeded["squad_b"], "Portail", quarter=2, nature="func", deps=[
        {"kind": "jalon", "jalon_id": socle["id"]},
        {"kind": "jalon", "jalon_id": other["id"]},
        {"kind": "jalon", "jalon_id": socle["id"]},                     # duplicate, dropped
        {"kind": "text", "text": "Achats"},
    ])
    kinds = [(d["kind"], d.get("jalon_id")) for d in feat["dependency_list"]]
    assert kinds == [("jalon", socle["id"]), ("jalon", other["id"]), ("text", None)]
    first = feat["dependency_list"][0]
    assert first["jalon_title"] == "Socle reseau" and first["jalon_quarter"] == 1
    assert first["jalon_nature"] == "tech" and first["late"] is False
    # older single fields: a jalon kind is mirrored as text
    assert feat["dependency_kind"] == "text" and feat["dependencies"].startswith("Socle reseau")

    deps = client.get(f"/api/roadmap-items/{socle['id']}/dependents").json()
    assert [d["title"] for d in deps] == ["Portail"]
    assert client.get(f"/api/squads/{seeded['squad_a']}").json()["roadmap_items"][0]["dependents_count"] == 1

    pick = client.get("/api/roadmap-items/pickable", params={"year": YEAR, "exclude_id": feat["id"]}).json()
    ids = {p["id"] for p in pick}
    assert {socle["id"], other["id"]} <= ids and feat["id"] not in ids


def test_unknown_jalon_and_loops_are_refused(client, seeded):
    login(client, seeded["admin"])
    a = _jalon(client, seeded["squad_a"], "A")
    b = _jalon(client, seeded["squad_b"], "B", deps=[{"kind": "jalon", "jalon_id": a["id"]}])
    c = _jalon(client, seeded["squad_b"], "C", deps=[{"kind": "jalon", "jalon_id": b["id"]}])
    r = client.put(f"/api/roadmap-items/{a['id']}", json={"dependency_list": [{"kind": "jalon", "jalon_id": c["id"]}]})
    assert r.status_code == 422 and "Boucle" in r.json()["detail"]
    r = client.put(f"/api/roadmap-items/{a['id']}", json={"dependency_list": [{"kind": "jalon", "jalon_id": 999999}]})
    assert r.status_code == 400
    # itself: silently dropped
    r = client.put(f"/api/roadmap-items/{a['id']}", json={"dependency_list": [{"kind": "jalon", "jalon_id": a["id"]}]})
    assert r.status_code == 200 and r.json()["dependency_list"] == []


def test_late_dependency_is_a_signal_only(client, seeded):
    login(client, seeded["admin"])
    socle = _jalon(client, seeded["squad_a"], "Socle", quarter=3)
    feat = _jalon(client, seeded["squad_b"], "Feature", quarter=2, nature="func",
                  deps=[{"kind": "jalon", "jalon_id": socle["id"]}])
    assert feat["dependency_list"][0]["late"] is True          # planned after
    assert feat["status"] == "on_track"                         # never changed
    client.put(f"/api/roadmap-items/{socle['id']}", json={"quarter": 1})
    feat = client.put(f"/api/roadmap-items/{feat['id']}", json={}).json()
    assert feat["dependency_list"][0]["late"] is False
    client.put(f"/api/roadmap-items/{socle['id']}", json={"status": "blocked"})
    assert client.get(f"/api/roadmap-items/{socle['id']}/dependents").json()[0]["late"] is True
    client.put(f"/api/roadmap-items/{socle['id']}", json={"status": "done"})
    assert client.get(f"/api/roadmap-items/{socle['id']}/dependents").json()[0]["late"] is False


def test_deleting_the_jalon_waited_on_leaves_text(client, db, seeded):
    login(client, seeded["admin"])
    socle = _jalon(client, seeded["squad_a"], "Socle IAM")
    feat = _jalon(client, seeded["squad_b"], "SSO", nature="func", deps=[{"kind": "jalon", "jalon_id": socle["id"]}])
    assert client.delete(f"/api/roadmap-items/{socle['id']}").status_code == 204
    db.expire_all()
    out = client.put(f"/api/roadmap-items/{feat['id']}", json={}).json()
    assert out["dependency_list"][0]["kind"] == "text"
    assert out["dependency_list"][0]["label"] == "Jalon supprimé : Socle IAM (Squad A)"


def test_dependencies_document_groups_by_jalon_waited_on(client, db, seeded):
    login(client, seeded["admin"])
    socle = _jalon(client, seeded["squad_a"], "Socle K8s", quarter=3)
    _jalon(client, seeded["squad_b"], "Appli", quarter=2, nature="func",
           deps=[{"kind": "jalon", "jalon_id": socle["id"]}])
    data = report_mod.build_dependencies_data(db, None, YEAR)
    g = next(g for g in data["groups"] if g["target_type"] == "jalon")
    assert g["target_label"].startswith("Socle K8s")
    assert g["items"][0]["jalon"] == "Appli" and g["items"][0]["late"] is True
    # incoherent groups come first
    assert data["groups"][0]["target_type"] == "jalon"
    assert data["chains"] and data["chains"][0]["links"][0]["late"] is True


def test_roadmap_export_keeps_one_nature(client, seeded):
    """The quick roadmap export (docs/42) can show only functional or only
    technical jalons; a jalon still to qualify shows only with "any"."""
    login(client, seeded["admin"])
    _jalon(client, seeded["squad_a"], "Socle export", nature="tech")
    _jalon(client, seeded["squad_a"], "Portail export", nature="func")
    base = f"/api/reports/roadmap.html?year={YEAR}&squad_ids={seeded['squad_a']}"
    every = client.get(base).text
    assert "Socle export" in every and "Portail export" in every
    func = client.get(base + "&natures=func").text
    assert "Portail export" in func and "Socle export" not in func
    tech = client.get(base + "&natures=tech").text
    assert "Socle export" in tech and "Portail export" not in tech
    assert client.get(base + "&natures=autre").status_code == 422
    assert client.get(f"/api/reports/roadmap.pptx?year={YEAR}&natures=tech").status_code == 200


def test_a_jalon_can_be_not_started(client, seeded):
    """'Pas démarré' (5.3): a status of its own, grey in the exports, not done."""
    login(client, seeded["admin"])
    out = _jalon(client, seeded["squad_a"], "Pas commence", nature="func", status="not_started")
    assert out["status"] == "not_started"
    html = client.get(f"/api/reports/roadmap.html?year={YEAR}&squad_ids={seeded['squad_a']}").text
    assert "Pas commence" in html
    assert client.get(f"/api/reports/roadmap.pptx?year={YEAR}").status_code == 200
    assert client.get(f"/api/squads/{seeded['squad_a']}/roadmap.pptx?year={YEAR}").status_code == 200
    from app.reportcommon import _status_label, _status_rag
    assert _status_label("not_started", "fr") == "Pas démarré" and _status_rag("not_started") == "grey"
