from tests.conftest import jalon_initiative, login

YEAR = 2026


def test_submit_cycle_creates_immutable_snapshot(client, seeded):
    login(client, seeded["sl_a"])
    sid = seeded["squad_a"]

    jal = client.post("/api/roadmap-items", json={"nature": "func", 
        "squad_id": sid, "year": YEAR, "quarter": 2, "month": 5, "title": "Jalon 1", "status": "on_track",
        "initiative_id": jalon_initiative(sid, YEAR, "LZ"),
    })
    assert jal.status_code == 201, jal.text

    resp = client.post(f"/api/squads/{sid}/snapshots", json={"cycle_label": "S1", "year": YEAR})
    assert resp.status_code == 201, resp.text
    snap = resp.json()
    payload = snap["payload"]
    item = payload["roadmap_items"][0]
    assert item["status"] == "on_track"
    # The jalon carries its initiative in clear and its month; no theme, no OTD.
    assert (item["initiative_tag"], item["initiative_title"], item["month"]) == ("LZ", "LZ", 5)
    assert item["initiative_id"] == jal.json()["initiative_id"]
    assert not {"theme", "otd_id", "squad_otd_id", "otd_title"} & set(item)
    assert payload["initiatives"] == [{"id": item["initiative_id"], "tag": "LZ", "title": "LZ"}]
    assert "otds" not in payload
    assert payload["quarter_progress"]["2"] == {"progress_pct": 0, "not_applicable": False}

    client.put(f"/api/roadmap-items/{jal.json()['id']}", json={"status": "blocked"})

    fetched = client.get(f"/api/squads/{sid}/snapshots/{snap['id']}")
    assert fetched.json()["payload"]["roadmap_items"][0]["status"] == "on_track"
    assert client.put(f"/api/squads/{sid}/snapshots/{snap['id']}").status_code in (404, 405)


def test_snapshot_history_and_compare(client, seeded):
    login(client, seeded["sl_a"])
    sid = seeded["squad_a"]

    jal = client.post("/api/roadmap-items", json={"nature": "func", 
        "squad_id": sid, "year": YEAR, "quarter": 2, "title": "J", "status": "on_track",
        "initiative_id": jalon_initiative(sid, YEAR, "LZ"),
    })
    first = client.post(f"/api/squads/{sid}/snapshots", json={"cycle_label": "C1", "year": YEAR}).json()
    client.put(f"/api/roadmap-items/{jal.json()['id']}", json={"status": "blocked"})
    second = client.post(f"/api/squads/{sid}/snapshots", json={"cycle_label": "C2", "year": YEAR}).json()

    history = client.get(f"/api/squads/{sid}/snapshots").json()
    assert len(history) == 2

    cmp = client.get(f"/api/squads/{sid}/snapshots/{second['id']}/compare").json()
    assert cmp["previous"]["id"] == first["id"]
    changes = cmp["diff"]["roadmap_items"]
    assert any(c["type"] == "changed" and "status" in c.get("fields", {}) for c in changes)


def test_quarter_progress_is_derived_from_milestones(client, seeded):
    login(client, seeded["sl_a"])
    sid = seeded["squad_a"]
    # Progress is auto-derived (share of the quarter's milestones done), not typed.
    for status in ("done", "on_track"):
        rr = client.post("/api/roadmap-items", json={"nature": "func", 
            "squad_id": sid, "year": YEAR, "quarter": 2, "title": "J", "status": status,
            "initiative_id": jalon_initiative(sid, YEAR, "X")})
        assert rr.status_code == 201, rr.text
    detail = client.get(f"/api/squads/{sid}?year={YEAR}").json()
    assert detail["quarter_progress"]["2"]["progress_pct"] == 50
