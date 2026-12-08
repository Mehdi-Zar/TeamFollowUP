"""Squad budget: role split (tribe sets the envelope, squad leader reports),
derived on-track/at-risk/over status, and strict per-squad visibility."""
from .conftest import login

YEAR = 2026


def _enable(client, squad_id):
    r = client.put(f"/api/squads/{squad_id}", json={"budget_enabled": True})
    assert r.status_code == 200, r.text


def test_tribe_sets_total_squad_leader_reports_and_status(seeded, client):
    sa = seeded["squad_a"]
    # Tribe leader enables budget and fixes the envelope.
    login(client, seeded["tribe"])
    _enable(client, sa)
    r = client.put(f"/api/squads/{sa}/budget?year={YEAR}", json={"total": 1000})
    assert r.status_code == 200, r.text
    assert r.json()["total"] == 1000

    # Squad leader reports spend/forecast; total must stay locked at 1000 even if sent.
    login(client, seeded["sl_a"])
    r = client.put(f"/api/squads/{sa}/budget?year={YEAR}",
                   json={"total": 9999, "spent": 300, "forecast": 500})
    assert r.status_code == 200, r.text  # regression: Decimal total must not 500
    b = r.json()
    assert b["total"] == 1000          # squad leader cannot move the envelope
    assert b["spent"] == 300 and b["forecast"] == 500
    assert b["status"] == "on_track"

    # Forecast at 95% -> at risk (before any overspend).
    r = client.put(f"/api/squads/{sa}/budget?year={YEAR}", json={"forecast": 950})
    assert r.json()["status"] == "at_risk"

    # Forecast over the envelope -> over, with overrun figures.
    r = client.put(f"/api/squads/{sa}/budget?year={YEAR}", json={"forecast": 1100})
    b = r.json()
    assert b["status"] == "over" and b["overrun"] == 100 and b["overrun_pct"] == 10


def test_status_falls_back_to_spent_when_no_forecast(seeded, client):
    sa = seeded["squad_a"]
    login(client, seeded["admin"])
    _enable(client, sa)
    r = client.put(f"/api/squads/{sa}/budget?year={YEAR}", json={"total": 1000, "spent": 1200})
    assert r.json()["status"] == "over"


def test_squad_leader_cannot_enable_or_edit_other_squad(seeded, client):
    sa, sb = seeded["squad_a"], seeded["squad_b"]
    login(client, seeded["tribe"])
    _enable(client, sa)
    _enable(client, sb)

    login(client, seeded["sl_a"])
    # Enabling/disabling budget is reserved to the tribe leader.
    assert client.put(f"/api/squads/{sa}", json={"budget_enabled": False}).status_code == 403
    # Cannot edit another squad's budget.
    assert client.put(f"/api/squads/{sb}/budget?year={YEAR}", json={"spent": 1}).status_code == 403


def test_budget_visibility_is_per_squad(seeded, client):
    sa = seeded["squad_a"]
    login(client, seeded["tribe"])
    _enable(client, sa)
    client.put(f"/api/squads/{sa}/budget?year={YEAR}", json={"total": 1000, "spent": 200})

    # Owner squad leader sees the figures.
    login(client, seeded["sl_a"])
    assert client.get(f"/api/squads/{sa}?year={YEAR}").json()["budget"] is not None

    # Another squad leader (same tribe) does NOT see this squad's budget.
    login(client, seeded["sl_b"])
    assert client.get(f"/api/squads/{sa}?year={YEAR}").json()["budget"] is None

    # A plain member does not see budget figures either.
    login(client, seeded["member"])
    assert client.get(f"/api/squads/{sa}?year={YEAR}").json()["budget"] is None

    # Admin and the tribe leader do see it.
    login(client, seeded["admin"])
    assert client.get(f"/api/squads/{sa}?year={YEAR}").json()["budget"] is not None


def test_budget_and_key_messages_in_squad_export(seeded, client):
    sa = seeded["squad_a"]
    # Budget: the tribe leader sets the envelope (allowed).
    login(client, seeded["tribe"])
    _enable(client, sa)
    client.put(f"/api/squads/{sa}/budget?year={YEAR}", json={"total": 12345, "spent": 4000, "forecast": 9000})
    # Key messages: stewarded by the squad's OWN leader only - the tribe leader is
    # now denied (assert_leads_squad).
    r_tribe = client.post(f"/api/squads/{sa}/key-messages?year={YEAR}", json={"kind": "alert", "text": "nope"})
    assert r_tribe.status_code == 403, r_tribe.text
    login(client, seeded["sl_a"])
    r = client.post(f"/api/squads/{sa}/key-messages?year={YEAR}", json={"kind": "risk", "text": "Vendor slipping"})
    assert r.status_code == 201, r.text

    # Tribe leader export: key message AND budget figures are present.
    login(client, seeded["tribe"])
    html_priv = client.get(f"/api/reports/dashboard.html?squad_id={sa}&year={YEAR}").text
    assert "Vendor slipping" in html_priv
    assert "12\u202f345" in html_priv          # budget total is shown to a privileged viewer

    # Plain member export: key message stays, but budget figures are hidden.
    login(client, seeded["member"])
    html_member = client.get(f"/api/reports/dashboard.html?squad_id={sa}&year={YEAR}").text
    assert "Vendor slipping" in html_member
    assert "12\u202f345" not in html_member



def _slide_text(client, sa):
    import io
    from pptx import Presentation
    r = client.get(f"/api/reports/dashboard.pptx?squad_id={sa}&year={YEAR}")
    assert r.status_code == 200, r.text
    prs = Presentation(io.BytesIO(r.content))
    out = []
    for sl in prs.slides:
        for sh in sl.shapes:
            if sh.has_text_frame:
                out.append(sh.text_frame.text)
            elif sh.has_table:   # the detail slide is a table
                out += [c.text for row in sh.table.rows for c in row.cells]
    return "\n".join(out)


def test_key_messages_unlimited_and_carried_over_editable_after_a_submission(seeded, client):
    sa = seeded["squad_a"]
    base = f"/api/squads/{sa}/key-messages?year={YEAR}"
    login(client, seeded["sl_a"])
    texts = [f"Message numero {i}" for i in range(1, 5)]
    for i, txt in enumerate(texts):
        r = client.post(base, json={"kind": ["success", "alert", "risk", "success"][i], "text": txt})
        assert r.status_code == 201, r.text
    slide = _slide_text(client, sa)
    for txt in texts:
        assert txt in slide, txt

    # Submitting closes the reporting and its messages.
    r = client.post(f"/api/squads/{sa}/snapshots", json={"year": YEAR})
    assert r.status_code == 201, r.text
    snap = client.get(f"/api/squads/{sa}/snapshots/{r.json()['id']}").json()
    assert [m["text"] for m in snap["payload"]["key_messages"]] == texts

    # The submitted messages carry over into the next reporting, editable: the
    # submission keeps them as sent, the squad updates or deletes the copies.
    kms = client.get(f"/api/squads/{sa}?year={YEAR}").json()["key_messages"]
    assert [m["text"] for m in kms] == texts and not any(m["snapshot_id"] for m in kms)
    assert client.put(f"/api/squads/{sa}/key-messages/{kms[0]['id']}",
                      json={"text": "Modifie"}).status_code == 200
    assert client.delete(f"/api/squads/{sa}/key-messages/{kms[1]['id']}").status_code == 204
    # Adding one keeps the others (it used to make them all disappear).
    assert client.post(base, json={"kind": "success", "text": "Nouveau"}).status_code == 201
    kms = client.get(f"/api/squads/{sa}?year={YEAR}").json()["key_messages"]
    assert [m["text"] for m in kms] == ["Modifie", texts[2], texts[3], "Nouveau"]
    snap = client.get(f"/api/squads/{sa}/snapshots/{r.json()['id']}").json()
    assert [m["text"] for m in snap["payload"]["key_messages"]] == texts
    slide = _slide_text(client, sa)
    assert "Nouveau" in slide and "Modifie" in slide and texts[1] not in slide

    # Deleting them all leaves none: the old ones do not come back.
    for m in kms:
        assert client.delete(f"/api/squads/{sa}/key-messages/{m['id']}").status_code == 204
    assert client.get(f"/api/squads/{sa}?year={YEAR}").json()["key_messages"] == []
    for i in range(1, 5):
        assert client.post(base, json={"kind": "success", "text": f"Nouveau {i}"}).status_code == 201

    # No cap any more: a fifth and a sixth are accepted, the squad slide keeps
    # four and says where the rest went, and the detail slide carries them all.
    for txt in ("Cinquieme", "Sixieme"):
        assert client.post(base, json={"kind": "risk", "text": txt}).status_code == 201
    slide = _slide_text(client, sa)
    assert "+2 autres messages en slide suivante" in slide
    assert "Cinquieme" in slide and "Sixieme" in slide and "Nouveau 4" in slide


def test_a_contributor_neither_sees_nor_manages_the_budget(seeded, client):
    """Contributors fill the reporting, but the budget is the squad leadership's:
    the reporting's Budget step is not theirs."""
    sa = seeded["squad_a"]
    login(client, seeded["tribe"])
    _enable(client, sa)
    client.put(f"/api/squads/{sa}/budget?year={YEAR}", json={"total": 1000})
    login(client, seeded["sl_a"])
    assert client.put(f"/api/squads/{sa}", json={"contributor_user_ids": [seeded["member_id"]]}).status_code == 200

    login(client, seeded["member"])
    assert client.put(f"/api/squads/{sa}/budget?year={YEAR}", json={"spent": 200}).status_code == 403
    assert client.get(f"/api/squads/{sa}?year={YEAR}").json()["budget"] is None


def test_milestones_that_do_not_fit_go_to_a_detail_slide(seeded, client, db):
    """A squad may plan as many milestones as it wants: the boxes the timeline
    cannot hold at a readable size are listed in full on a detail slide."""
    from app.models import Initiative, RoadmapItem
    sa = seeded["squad_a"]
    for q in (1, 2, 3, 4):
        for k in range(10):
            # One initiative per (q, k): the timeline draws one box per initiative
            # and per quarter, so this makes forty boxes.
            ini = Initiative(tribe_id=seeded["t1"], year=YEAR, tag=f"Chantier {q}-{k} de modernisation",
                             title=f"Chantier {q}-{k}")
            db.add(ini)
            db.flush()
            for j in range(3):
                db.add(RoadmapItem(squad_id=sa, year=YEAR, quarter=q, initiative_id=ini.id,
                                   month=(q - 1) * 3 + 1 + j if k % 2 else None,
                                   title=f"Jalon {q}-{k}-{j} avec un intitule assez long", status="on_track"))
    db.commit()
    login(client, seeded["sl_a"])
    slide = _slide_text(client, sa)
    assert "en slide suivante" in slide
    assert "Squad A : détail" in slide
    # Nothing is lost: every milestone is on the squad slide or its detail slide.
    for q in (1, 2, 3, 4):
        for k in range(10):
            assert f"Jalon {q}-{k}-2" in slide, (q, k)
