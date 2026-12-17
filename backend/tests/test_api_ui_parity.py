"""L'API et l'interface doivent se couvrir l'une l'autre, dans les deux sens.

Une route servie qu'aucun ecran n'appelle est une fonctionnalite que personne ne
peut utiliser: elle a coute son code, ses tests et sa maintenance, et elle ment sur
ce que l'application sait faire. C'est ainsi que l'avancement trimestriel a vecu,
affiche par trois ecrans, modifiable par aucun.

Un chemin appele par l'interface qu'aucune route ne sert est l'inverse: un bouton
qui repond 404 le jour ou quelqu'un clique dessus.

Ce test compare les CHEMINS, pas les verbes: les appels de l'interface passent par
des generiques TypeScript, des litteraux de gabarit et des concatenations, et en
extraire le verbe de facon fiable produit surtout du faux positif. Un chemin cite
dans les sources compte comme atteignable.
"""
import pathlib
import re

from app.main import app

SRC = pathlib.Path(__file__).resolve().parents[2] / "frontend" / "src"

# Routes qui n'ont deliberement pas d'ecran, avec la raison. Une entree ici est une
# decision, pas un oubli: la liste est courte et doit le rester.
NO_SCREEN_ON_PURPOSE: dict[str, str] = {
    # (vide pour l'instant: tout ce que l'API sert est atteignable depuis l'ecran)
}


def _norm(url: str) -> str:
    """Ramene un litteral d'appel au chemin de route qu'il vise.

    `${id}` dans le chemin devient un segment; une chaine de requete ou un ternaire
    ouvert est coupe, il ne fait pas partie du chemin.
    """
    url = re.sub(r"\$\{[^}]*\}", "{}", url)
    url = re.split(r"[?#$]", url)[0]
    url = re.sub(r"\{[^}]*\}", "{}", url)
    url = re.sub(r"(?<!/)\{\}$", "", url)
    url = re.sub(r"/\d+", "/{}", url)
    return url.rstrip("/")


def _covers(ui: str, api: str) -> bool:
    """Le chemin cite par l'interface atteint-il cette route ?

    Exact, ou bien la route ajoute un suffixe au DERNIER segment: l'interface
    construit `/api/org/export.${fmt}` et `/api/admin/log-export-config/${action}`,
    donc le litteral s'arrete avant l'extension ou l'action. Le suffixe est limite
    au dernier segment, sinon `/api/squads/{}` couvrirait tout ce qui pend dessous
    et le test ne verrait plus aucun orphelin.
    """
    if ui == api:
        return True
    ui_head, _, ui_last = ui.rpartition("/")
    api_head, _, api_last = api.rpartition("/")
    if ui_head != api_head:
        return False
    def pattern(last: str) -> str:
        return "^" + "".join(".+?" if part == "{}" else re.escape(part)
                             for part in re.split(r"(\{\})", last) if part)
    # Either side may hold the parameter: `/api/org/export.${fmt}` in the
    # interface, or `/api/otds/export.{fmt}` in the route with literal links.
    return (re.match(pattern(ui_last), api_last) is not None
            or ("{}" in api_last and re.fullmatch(pattern(api_last), ui_last) is not None))


def _all_routes(routes):
    """Every route, the included routers unfolded: FastAPI 0.16x keeps an
    included router as one entry (``original_router``) instead of copying its
    routes into ``app.routes``. No router is included with a prefix (main.py)."""
    for r in routes:
        inner = getattr(r, "original_router", None)
        if inner is not None:
            yield from _all_routes(inner.routes)
        else:
            yield r


def _api_paths() -> set[str]:
    return {_norm(getattr(r, "path", "")) for r in _all_routes(app.routes)
            if getattr(r, "path", "").startswith("/api")}


def _ui_paths() -> dict[str, set[str]]:
    literal = re.compile(r"""['"`](/api/[^'"`]*)['"`]""")
    partial = re.compile(r"""['"`](/api/[A-Za-z0-9_\-/${}.]*)""")
    out: dict[str, set[str]] = {}
    for path in sorted(SRC.rglob("*.ts*")):
        if path.name.endswith((".test.ts", ".test.tsx")):
            continue
        text = path.read_text(encoding="utf-8")
        for raw in set(literal.findall(text)) | set(partial.findall(text)):
            out.setdefault(_norm(raw), set()).add(path.relative_to(SRC).as_posix())
    return out


def test_every_served_route_is_reachable_from_a_screen():
    """Une route sans ecran est une fonctionnalite que personne ne peut utiliser."""
    ui = set(_ui_paths())
    orphans = sorted(api for api in _api_paths()
                     if api not in NO_SCREEN_ON_PURPOSE
                     and not any(_covers(u, api) for u in ui))
    assert orphans == [], (
        "ces routes ne sont appelees par aucun ecran: ouvrez-les dans l'interface, "
        "supprimez-les, ou justifiez-les dans NO_SCREEN_ON_PURPOSE"
    )


def test_every_path_the_interface_calls_is_served():
    """Un chemin sans route est un bouton qui repondra 404 le jour du clic."""
    api = _api_paths()
    unknown = sorted(u for u, files in _ui_paths().items()
                     if not any(_covers(u, a) for a in api))
    assert unknown == [], "ces chemins ne correspondent a aucune route servie"


def test_the_comparison_actually_compares_something():
    """Chaque filtre ci-dessus est facile a resserrer jusqu'a un test toujours vert."""
    api, ui = _api_paths(), _ui_paths()
    assert len(api) > 120 and len(ui) > 120
    assert "/api/squads/{}/quarter-progress" in api
    # Le suffixe dynamique est couvert, mais pas n'importe quoi en dessous.
    assert _covers("/api/org/export.", "/api/org/export.html")
    assert _covers("/api/reports/{}.", "/api/reports/weekly.pptx")
    assert not _covers("/api/squads/{}", "/api/squads/{}/actions")
    assert not _covers("/api/squads", "/api/tribes")


def test_a_quarter_is_flagged_not_concerned_and_its_percentage_is_derived(client, db, seeded):
    """Le pourcentage vient des jalons termines, jamais d'une saisie; la seule
    chose qu'on dit d'un trimestre est qu'il ne concerne pas la squad (docs/41).
    Plus de commentaire de trimestre, ni d'interrupteur de module devant la route.
    """
    from app.models import RoadmapItem
    from tests.conftest import jalon_initiative, login

    sid = seeded["squad_a"]
    init = jalon_initiative(sid, 2026)
    db.add(RoadmapItem(squad_id=sid, year=2026, quarter=1, title="Fait", status="done", initiative_id=init))
    db.add(RoadmapItem(squad_id=sid, year=2026, quarter=1, title="En cours", status="on_track",
                       initiative_id=init))
    db.commit()

    login(client, seeded["sl_a"])
    # Un trimestre qui a des jalons concerne la squad.
    r = client.put(f"/api/squads/{sid}/quarter-progress",
                   json={"year": 2026, "quarter": 1, "not_applicable": True})
    assert r.status_code == 409
    r = client.put(f"/api/squads/{sid}/quarter-progress",
                   json={"year": 2026, "quarter": 4, "not_applicable": True})
    assert r.status_code == 200, r.text
    assert r.json()["not_applicable"] is True and "comment" not in r.json()

    qp = client.get(f"/api/squads/{sid}?year=2026").json()["quarter_progress"]
    assert qp["1"]["progress_pct"] == 50          # un jalon sur deux est termine
    assert qp["4"]["not_applicable"] is True
    assert not any("comment" in v for v in qp.values())
