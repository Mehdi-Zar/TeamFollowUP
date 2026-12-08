"""The one reader of frozen submissions (``report_snapshots.payload``), old or new.

Submissions are never rewritten: production holds payloads in every shape the
application ever wrote (docs/41 section 6). Everything that reads one goes through
``public_payload``, which returns the current shape:

* each jalon carries ``initiative_tag`` / ``initiative_title`` (a payload of 4.x
  had a free-text ``theme`` instead: the theme becomes the tag, which is exactly
  what the data migration did to the live jalons) and ``month``;
* **nothing about an OTD**: the ``otds`` list, ``otd_id``, ``squad_otd_id`` go.
  The OTD is confidential and a submission is read by anyone who sees the squad;
* initiatives are ``{id, tag, title}``;
* a quarter is ``{progress_pct, not_applicable}`` (the comment is gone).

Kept literal and small on purpose: test_frozen_legacy.py holds a payload of each
shape and checks that it comes out of here readable.
"""
from __future__ import annotations

OTD_KEYS = ("otd_id", "squad_otd_id", "otd_title", "otd_label", "squad_otd_label")


def _item(r: dict, initiatives: dict) -> dict:
    r = {k: v for k, v in (r or {}).items() if k not in OTD_KEYS and k != "objective_id"}
    theme = r.pop("theme", None)
    if not r.get("initiative_tag"):
        init = initiatives.get(r.get("initiative_id")) or {}
        r["initiative_tag"] = init.get("tag") or (theme or "").strip() or init.get("title") or None
        r["initiative_title"] = r.get("initiative_title") or init.get("title") or r["initiative_tag"]
    r.setdefault("month", None)
    return r


def public_payload(payload: dict | None) -> dict:
    """A submission payload in the current shape, OTD-free (see the module doc)."""
    p = dict(payload or {})
    inits = [{"id": i.get("id"), "tag": i.get("tag") or i.get("title"), "title": i.get("title")}
             for i in p.get("initiatives") or [] if isinstance(i, dict)]
    by_id = {i["id"]: i for i in inits if i.get("id") is not None}
    p["initiatives"] = inits
    p["roadmap_items"] = [_item(r, by_id) for r in p.get("roadmap_items") or p.get("jalons") or []]
    p.pop("jalons", None)
    p.pop("otds", None)
    p.pop("objectives", None)
    p["quarter_progress"] = {
        str(q): {"progress_pct": (v or {}).get("progress_pct", 0),
                 "not_applicable": bool((v or {}).get("not_applicable"))}
        for q, v in (p.get("quarter_progress") or {}).items()}
    return p
