"""Customer Success finances (app/csfinance.py, docs/37 section 6, ADR 0023): the
schedule, the costs and margin, the year, the workbook, and who sees the money."""
import gzip
import io
import json
from datetime import date

import pytest

from tests.conftest import login

TODAY = date(2026, 6, 15)


@pytest.fixture
def cs(client, seeded, monkeypatch):
    monkeypatch.setattr("app.routers.cs._today", lambda: TODAY)
    monkeypatch.setattr("app.routers.csfinance._today", lambda: TODAY)
    login(client, "admin@test")
    assert client.put("/api/admin/modules-config", json={"customer_success": {"enabled": True}}).status_code == 200
    login(client, "tribe@test")
    return seeded


def _project(c, tid, **kw):
    r = c.post("/api/cs/projects", json={"tribe_id": tid, "title": "Projet", **kw})
    assert r.status_code == 201, r.text
    return r.json()


def test_the_price_makes_the_default_instalment_which_follows_it(client, cs):
    tid = cs["t1"]
    p = _project(client, tid, build_amount=10000, discount_value=10, discount_kind="pct", billing="invoiced",
                 planned_delivery="2026-07-01")
    assert p["lines_count"] == 1 and p["billing"] == "invoiced"
    f = client.get(f"/api/cs/projects/{p['id']}/finance").json()
    [line] = f["lines"]
    assert line["amount"] == 9000 and line["status"] == "invoiced" and line["invoiced_on"] == TODAY.isoformat()
    assert line["planned_on"] == "2026-07-01"
    # Back to "to invoice", then a new price: the untouched instalment follows it.
    client.put(f"/api/cs/projects/{p['id']}", json={"billing": "todo"})
    client.put(f"/api/cs/projects/{p['id']}", json={"build_amount": 20000})
    f = client.get(f"/api/cs/projects/{p['id']}/finance").json()
    assert [l["amount"] for l in f["lines"]] == [18000] and f["lines"][0]["invoiced_on"] is None
    # Split by hand: the price no longer moves the schedule.
    client.put(f"/api/cs/lines/{f['lines'][0]['id']}", json={"amount": 9000, "label": "Acompte"})
    client.post(f"/api/cs/projects/{p['id']}/lines", json={"amount": 9000, "label": "Solde", "planned_on": "2026-09-01"})
    client.put(f"/api/cs/projects/{p['id']}", json={"build_amount": 30000})
    f = client.get(f"/api/cs/projects/{p['id']}/finance").json()
    assert sorted(l["amount"] for l in f["lines"]) == [9000, 9000] and f["unscheduled"] == 9000
    # Two instalments: the card cannot set another status, the schedule does.
    r = client.put(f"/api/cs/projects/{p['id']}", json={"billing": "paid"})
    assert r.status_code == 400
    acompte = next(l for l in f["lines"] if l["label"] == "Acompte")
    f = client.put(f"/api/cs/lines/{acompte['id']}", json={"status": "paid"}).json()
    paid = next(l for l in f["lines"] if l["id"] == acompte["id"])
    assert paid["paid_on"] == TODAY.isoformat() and paid["invoiced_on"] == TODAY.isoformat()
    assert client.get(f"/api/cs/projects/{p['id']}").json()["billing"] == "todo"   # the Solde is still to invoice
    d = client.get("/api/cs/dashboard", params={"tribe_id": tid}).json()
    assert d["paid_total"] == 9000 and d["todo_total"] == 9000


def test_only_the_cs_leaders_see_the_money(client, cs):
    tid = cs["t1"]
    p = _project(client, tid, build_amount=1000)
    client.post("/api/cs/leaders", json={"tribe_id": tid, "user_id": cs["sl_a_id"]})
    client.post("/api/cs/leaders", json={"tribe_id": tid, "user_id": cs["member_id"], "kind": "editor"})
    login(client, cs["sl_a"])
    assert client.get("/api/cs/finance", params={"tribe_id": tid}).status_code == 200
    assert client.get(f"/api/cs/projects/{p['id']}/finance").status_code == 200
    login(client, cs["member"])   # a CS contributor: the projects, not the money
    assert client.get("/api/cs/finance", params={"tribe_id": tid}).status_code == 403
    assert client.get(f"/api/cs/projects/{p['id']}/finance").status_code == 403
    assert client.post(f"/api/cs/projects/{p['id']}/lines", json={"amount": 5}).status_code == 403
    assert client.put("/api/cs/finance/settings", params={"tribe_id": tid}, json={"day_rate": 1}).status_code == 403
    assert client.get("/api/cs/finance.xlsx", params={"tribe_id": tid}).status_code == 403
    login(client, cs["sl_b"])     # another tribe's member does not even see the project
    assert client.get(f"/api/cs/projects/{p['id']}/finance").status_code in (403, 404)


def test_the_year_margin_run_and_lists(client, cs):
    tid = cs["t1"]
    s = client.put("/api/cs/finance/settings", params={"tribe_id": tid},
                   json={"day_rate": 500, "margin_target": 20, "year": 2026, "revenue_target": 100000,
                         "expense_budget": 5000})
    assert s.status_code == 200 and s.json()["years"]["2026"]["revenue_target"] == 100000
    a = _project(client, tid, title="Alpha", build_amount=10000, planned_delivery="2026-06-30")
    client.put(f"/api/cs/projects/{a['id']}/finance", json={"days_estimated": 8, "days_spent": 3})
    client.post(f"/api/cs/projects/{a['id']}/expenses", json={"label": "Licence", "amount": 1000, "spent_on": "2026-03-10"})
    f = client.get(f"/api/cs/projects/{a['id']}/finance").json()
    # Open project: at least the days planned (8 x 500) plus the licence.
    assert f["cost"] == 5000 and f["margin"] == 5000 and f["margin_pct"] == 50.0
    # The run: 1 000 a month for 3 months from April.
    r = client.post(f"/api/cs/projects/{a['id']}/lines/run", json={"amount": 1000, "start": "2026-04", "months": 3})
    assert r.status_code == 201
    runs = [l for l in r.json()["lines"] if l["kind"] == "run"]
    assert [l["planned_on"] for l in runs] == ["2026-04-01", "2026-05-01", "2026-06-01"]
    assert runs[0]["label"] == "Run 04/2026" and r.json()["sold"] == 13000
    # April invoiced in April and paid; May invoiced long ago and still unpaid.
    client.put(f"/api/cs/lines/{runs[0]['id']}", json={"status": "paid", "invoiced_on": "2026-04-02", "paid_on": "2026-04-20"})
    client.put(f"/api/cs/lines/{runs[1]['id']}", json={"status": "invoiced", "invoiced_on": "2026-05-02"})
    ov = client.get("/api/cs/finance", params={"tribe_id": tid, "year": 2026}).json()
    t = ov["tiles"]
    assert t["landing"] == 13000 and t["revenue_target"] == 100000
    assert t["invoiced"] == 2000 and t["paid"] == 1000 and t["pending"] == 1000
    assert t["expenses"] == 1000 and t["expense_budget"] == 5000 and t["margin_target"] == 20
    assert ov["months"][3]["invoiced"] == 1000 and ov["months"][3]["paid"] == 1000
    assert ov["months"][4]["invoiced"] == 1000 and ov["months"][5]["planned"] == 11000
    assert ov["months"][2]["expenses"] == 1000
    # To invoice by the end of this month: June's run (late since the 1st) and the build.
    assert sorted((x["label"], x["late"]) for x in ov["to_invoice"]) == [("Build", False), ("Run 06/2026", True)]
    assert [x["label"] for x in ov["unpaid"]] == ["Run 05/2026"] and ov["unpaid"][0]["days"] == 44
    [row] = ov["projects"]
    assert row["title"] == "Alpha" and row["sold"] == 13000 and row["in_year"]
    # Another year: nothing lands there.
    assert client.get("/api/cs/finance", params={"tribe_id": tid, "year": 2027}).json()["tiles"]["landing"] == 0


def test_the_workbook_for_the_accounting(client, cs):
    from openpyxl import load_workbook
    tid = cs["t1"]
    p = _project(client, tid, title="Alpha", client="Entité X", cost_code="CC-1", build_amount=4200)
    client.post(f"/api/cs/projects/{p['id']}/expenses", json={"label": "Sous-traitance", "amount": 300})
    r = client.get("/api/cs/finance.xlsx", params={"tribe_id": tid, "year": 2026})
    assert r.status_code == 200 and "finances-2026.xlsx" in r.headers["content-disposition"]
    wb = load_workbook(io.BytesIO(r.content))
    assert wb.sheetnames == ["Echeancier", "Depenses", "Projets", "Mois 2026"]
    rows = list(wb["Echeancier"].iter_rows(values_only=True))
    assert rows[1][:6] == ("Alpha", "Entité X", "CC-1", "Build", "Build", 4200)
    assert list(wb["Depenses"].iter_rows(values_only=True))[1][3:5] == ("Sous-traitance", 300)
    for ws in wb.worksheets:
        for row in ws.iter_rows(values_only=True):
            for v in row:
                assert not (isinstance(v, str) and (chr(0x2014) in v or chr(0xB7) in v))


def test_the_backup_carries_the_finances_and_reads_an_old_file(client, cs, db):
    from app.models import CsProject
    tid = cs["t1"]
    client.put("/api/cs/finance/settings", params={"tribe_id": tid}, json={"day_rate": 600})
    p = _project(client, tid, title="Alpha", build_amount=5000)
    client.post(f"/api/cs/projects/{p['id']}/lines/run", json={"amount": 100, "start": "2026-01", "months": 2})
    client.post(f"/api/cs/projects/{p['id']}/expenses", json={"label": "Licence", "amount": 50, "spent_on": "2026-02-01"})
    client.put(f"/api/cs/projects/{p['id']}/finance", json={"days_spent": 2.5})
    raw = client.get("/api/cs/backup.json.gz", params={"tribe_id": tid}).content
    doc = json.loads(gzip.decompress(raw))
    proj = doc["tribes"][0]["projects"][0]
    assert len(proj["billing_lines"]) == 3 and proj["expenses"][0]["amount"] == "50.00" and proj["days_spent"] == "2.50"
    assert doc["tribes"][0]["finance"]["day_rate"] == 600
    # Unchanged: the import sees the same project.
    r = client.post("/api/cs/backup/preview", params={"tribe_id": tid}, files={"file": ("b.json.gz", raw)})
    assert r.json()["projects"][0]["action"] == "same"
    # Lost, then restored: the schedule, the expenses and the days come back.
    client.delete(f"/api/cs/lines/{client.get(f'/api/cs/projects/{p['id']}/finance').json()['lines'][0]['id']}")
    r = client.post("/api/cs/backup/restore", params={"tribe_id": tid}, files={"file": ("b.json.gz", raw)},
                    data={"uids": proj["uid"], "confirm": "true"})
    assert r.status_code == 200, r.text
    f = client.get(f"/api/cs/projects/{p['id']}/finance").json()
    assert len(f["lines"]) == 3 and f["expenses"][0]["label"] == "Licence" and f["days_spent"] == 2.5
    # A version 1 file (no finances): its price becomes one instalment.
    for k in ("billing_lines", "expenses", "days_estimated", "days_spent"):
        proj.pop(k)
    doc["schema_version"] = 1
    doc.pop("sha256")
    proj["uid"] = "11111111-2222-3333-4444-555555555555"
    proj["billing"] = "paid"
    r = client.post("/api/cs/backup/restore", params={"tribe_id": tid},
                    files={"file": ("old.json", json.dumps(doc).encode())},
                    data={"uids": proj["uid"], "confirm": "true"})
    assert r.status_code == 200 and r.json()["created"] == ["Alpha"], r.text
    old = db.query(CsProject).filter(CsProject.uid == proj["uid"]).one()
    assert [(float(l.amount), l.status) for l in old.billing_lines] == [(5000.0, "paid")]


def test_the_recap_can_carry_the_year_figures(client, cs):
    tid = cs["t1"]
    p = _project(client, tid, title="Alpha", build_amount=3000, billing="invoiced")
    login(client, "admin@test")
    cfg = {"tribe_id": tid, "content": "cs"}
    html = client.post("/api/admin/diffusions/preview", json={"cfg": cfg}).json()["html"]
    assert "Finances" not in html                     # off by default
    html = client.post("/api/admin/diffusions/preview", json={"cfg": {**cfg, "cs_finance": True}}).json()["html"]
    assert "Finances 2026 : facturé 3 000 € HT, encaissé 0 € HT" in html.replace(" ", " "), html[-400:]
    assert p["id"]
