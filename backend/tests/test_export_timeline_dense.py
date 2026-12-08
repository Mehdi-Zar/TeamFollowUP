"""La frise a la densite du jeu de donnees de demonstration.

``test_export_timeline.py`` monte une squad a la main, avec ce qu'il faut pour
verifier une regle a la fois. Une mise en page, elle, ne casse pas sur un cas:
elle casse quand tout arrive ensemble, neuf jalons dont trois dans le meme
trimestre, plusieurs initiatives et des titres de soixante-dix caracteres. C'est
ce que produit ``seed_fake``, et ce fichier s'en sert comme d'un cas de charge.

Il tient donc deux choses, et la premiere garde la seconde: que le jeu de donnees
reste assez dense pour avoir une valeur de test, puis que **rien ne se recouvre
et rien ne soit coupe** a cette densite, sur aucune des slides.

Les boites de jalons (une par initiative et par trimestre) sont rangees dans
l'ordre des dates: aucun trait ne peut donc en traverser un autre. Depuis la 5.0
la frise n'a plus de bande d'engagements: l'OTD est confidentiel et ne sort dans
aucun document.
"""
from __future__ import annotations

import io
from datetime import datetime, timezone

import pytest
from sqlalchemy import select

from app import report as report_mod
from app import seed_fake
from app.models import User

YEAR = datetime.now(timezone.utc).year


@pytest.fixture()
def fake(db):
    """La tribe de demonstration, avec le tribe leader comme lecteur."""
    seed_fake.run(db)
    return db.scalar(select(User).where(User.role == "tribe_leader"))


def _details(db, viewer):
    """Le detail de chaque squad, tel que les exports le recoivent."""
    data = report_mod.build_report_data(db, None, YEAR, 7, lang="fr", viewer=viewer)
    return [r["detail"] for blk in data["tribes"] for r in blk["squads"] if r.get("detail")]


def _deck(db, viewer):
    pptx = pytest.importorskip("pptx")
    data = report_mod.build_report_data(db, None, YEAR, 7, lang="fr", viewer=viewer)
    return pptx.Presentation(io.BytesIO(report_mod.render_pptx(data))), data


def _squad_slides(prs):
    """Les slides de squad, sans la synthese ni les slides de detail qui suivent
    une squad dont la frise ne tenait pas tout."""
    return [s for s in list(prs.slides)[1:]
            if not any(sh.has_text_frame and " : détail" in sh.text_frame.text for sh in s.shapes)]


def _texts(slide):
    """Les formes qui portent du texte, en rectangles (gauche, haut, droite, bas)."""
    return [(sh.left, sh.top, sh.left + sh.width, sh.top + sh.height, sh.text_frame.text)
            for sh in slide.shapes
            if sh.has_text_frame and sh.text_frame.text.strip()]


def test_the_demo_data_is_dense_enough_to_be_a_test_case(db, fake):
    """Un jeu de donnees trop sage valide une mise en page qui n'a rien eu a ranger."""
    dets = _details(db, fake)
    assert len(dets) >= 10

    jalons = [(d, it) for d in dets for q in d["quarters"] for it in q["items"]]
    assert len(jalons) >= 100, "il faut des jalons en nombre, pas un par trimestre"
    # Un trimestre charge est ce qui fait grandir une voie de la frise.
    assert max(len(q["items"]) for d in dets for q in d["quarters"]) >= 3
    # Un titre plus long qu'une ligne est ce qui fait travailler le rangement.
    assert max(len(it["title"]) for _, it in jalons) >= 70
    # Plusieurs boites par squad, sinon la frise n'a rien eu a ranger.
    assert max(len(report_mod.timeline_groups(d)) for d in dets) >= 4


def test_the_demo_milestones_carry_months_and_no_commitment(db, fake):
    """Le mois d'un jalon est ce qui pose sa boite sur l'axe: le cas de charge en
    porte sur toute l'annee, et des jalons sans mois a cote. L'OTD, lui, n'est
    dans aucun detail de rapport, meme lu par le tribe leader."""
    dets = _details(db, fake)
    jalons = [it for d in dets for q in d["quarters"] for it in q["items"]]
    months = {it.get("month") for it in jalons}
    assert None in months, "des jalons sans mois"
    assert len(months - {None}) >= 6, "des jalons dates sur toute l'annee"
    assert all(it.get("initiative_tag") for it in jalons), "chaque jalon a son initiative"
    assert all("otds" not in d for d in dets)


def test_the_deck_draws_no_commitment_star(db, fake):
    """Plus de bande d'engagements: aucune etoile sur aucune slide."""
    pytest.importorskip("pptx")
    from pptx.enum.shapes import MSO_SHAPE, MSO_SHAPE_TYPE
    prs, _ = _deck(db, fake)
    stars = [(i, sh.name) for i, s in enumerate(prs.slides) for sh in s.shapes
             if sh.shape_type == MSO_SHAPE_TYPE.AUTO_SHAPE
             and sh.auto_shape_type == MSO_SHAPE.STAR_5_POINT]
    assert not stars, stars[:5]


def test_no_shape_falls_outside_a_loaded_slide(db, fake):
    """Une forme hors cadre ne se voit pas a la lecture du code, seulement a la
    projection, et c'est la densite qui l'y pousse."""
    prs, _ = _deck(db, fake)
    w, h = prs.slide_width, prs.slide_height

    outside = [(i, sh.name, sh.left, sh.top, sh.width, sh.height)
               for i, s in enumerate(prs.slides) for sh in s.shapes
               if sh.left < 0 or sh.top < 0 or sh.left + sh.width > w or sh.top + sh.height > h]
    assert not outside, outside[:5]


def test_no_two_texts_ever_overlap(db, fake):
    """La promesse de la grille, et la seule qui vaille: deux textes ne se
    recouvrent jamais.

    Un titre pose sur un autre en cache un. Le jalon est toujours
    la, mais il ne se lit plus, ce qui revient au meme en comite. Une forme qui en
    contient une autre n'est pas un recouvrement: c'est le cas d'une carte et de
    son titre, ou d'une voie et de ses jalons.
    """
    prs, _ = _deck(db, fake)
    clashes = []
    for i, slide in enumerate(prs.slides):
        boxes = _texts(slide)
        for a in range(len(boxes)):
            for b in range(a + 1, len(boxes)):
                l1, t1, r1, b1, x1 = boxes[a]
                l2, t2, r2, b2, x2 = boxes[b]
                if not (l1 < r2 and l2 < r1 and t1 < b2 and t2 < b1):
                    continue
                if (l1 <= l2 and t1 <= t2 and r1 >= r2 and b1 >= b2) or \
                   (l2 <= l1 and t2 <= t1 and r2 >= r1 and b2 >= b1):
                    continue                      # l'un contient l'autre
                clashes.append(f"slide {i}: « {x1[:30]} » recouvre « {x2[:30]} »")
    assert not clashes, clashes[:5]


def test_nothing_is_dropped_and_nothing_is_written_below_8_points(db, fake):
    """A cette densite, aucune boite de jalons ne disparait et aucun texte ne
    descend sous 8 points.

    La regle a change: la frise descendait jusqu'a 6,6 points pour ne jamais
    couper un titre, et ce texte ne se lisait plus une fois la slide projetee. Le
    corps s'arrete maintenant a 8 points, et c'est le titre qui se coupe, avec
    « … » (sur un mot, jamais au milieu d'un mot sans le signaler). Une coupe
    reste preferable a une boite retiree: la boite absente ne dit plus rien.
    """
    prs, _ = _deck(db, fake)
    small = [(i, r.font.size.pt, r.text[:30]) for i, s in enumerate(prs.slides) for sh in s.shapes
             if sh.has_text_frame for p in sh.text_frame.paragraphs for r in p.runs
             if r.font.size is not None and r.font.size.pt < 8 and r.text.strip()]
    assert not small, small[:5]
    dropped = [(i, sh.text_frame.text[:60]) for i, s in enumerate(prs.slides) for sh in s.shapes
               if sh.has_text_frame and "faute de place" in sh.text_frame.text]
    assert not dropped, dropped[:5]


def _late_frame(sh, width) -> bool:
    """Le cadre d'une boite en retard: trait rouge plein de 1,5 pt, fond blanc,
    large comme une boite (la pastille « en retard » a le meme trait)."""
    from pptx.util import Inches
    try:
        return (sh.width >= Inches(1) and sh.line.width == width and str(sh.line.color.rgb) == "B42318"
                and str(sh.fill.fore_color.rgb) == "FFFFFF")
    except (AttributeError, TypeError, ValueError):
        return False


def _box_top(slide):
    """Le haut des boites de jalons, qui separe l'en-tete de la frise du reste.

    Une boite est un rectangle arrondi en pointille, ou a cadre rouge plein
    (1,5 pt) quand elle est en retard. Ne compter que les pointilles faisait
    echouer le test des que des echeances du jeu de demonstration etaient
    passees (fin d'annee).
    """
    from pptx.enum.shapes import MSO_SHAPE, MSO_SHAPE_TYPE
    from pptx.enum.dml import MSO_LINE_DASH_STYLE
    from pptx.util import Pt
    tops = [sh.top for sh in slide.shapes
            if sh.shape_type == MSO_SHAPE_TYPE.AUTO_SHAPE
            and sh.auto_shape_type == MSO_SHAPE.ROUNDED_RECTANGLE
            and (sh.line.dash_style == MSO_LINE_DASH_STYLE.DASH or _late_frame(sh, Pt(1.5)))]
    return min(tops) if tops else None


def test_every_milestone_carries_a_status_tick(db, fake):
    """Une coche par jalon, pleine quand il est livre: c'est ce qui se lit en
    premier dans une boite, avant meme son titre."""
    pytest.importorskip("pptx")
    from pptx.enum.shapes import MSO_SHAPE, MSO_SHAPE_TYPE
    from pptx.util import Inches

    prs, data = _deck(db, fake)
    rows = [r for blk in data["tribes"] for r in blk["squads"] if r.get("detail")]
    for i, (slide, r) in enumerate(zip(_squad_slides(prs), rows)):
        expected = sum(len(g["items"]) for g in report_mod.timeline_groups(r["detail"]))
        top = _box_top(slide)
        ticks = [sh for sh in slide.shapes
                 if sh.shape_type == MSO_SHAPE_TYPE.AUTO_SHAPE
                 and sh.auto_shape_type == MSO_SHAPE.OVAL
                 and top is not None and sh.top > top
                 and Inches(0.13) <= sh.width <= Inches(0.17)]
        # Les boites qui n'ont pas trouve de place sont comptees sous la frise: la
        # slide en porte donc au plus autant que la donnee en compte.
        assert 0 < len(ticks) <= expected, f"slide {i}: {len(ticks)} coches pour {expected} jalons"


def test_the_tick_tells_three_states_by_its_drawing(db, fake):
    """Fait, en cours, pas commence: trois dessins, pas trois nuances de la meme
    pastille. Une couleur seule ne se lit pas une fois la slide projetee."""
    pytest.importorskip("pptx")
    from pptx.enum.shapes import MSO_SHAPE, MSO_SHAPE_TYPE
    from pptx.util import Inches

    prs, data = _deck(db, fake)
    checks = dots = 0
    for slide in _squad_slides(prs):
        top = _box_top(slide)
        if top is None:
            continue
        checks += sum(1 for sh in slide.shapes
                      if sh.shape_type == MSO_SHAPE_TYPE.FREEFORM and sh.top > top)
        dots += sum(1 for sh in slide.shapes
                    if sh.shape_type == MSO_SHAPE_TYPE.AUTO_SHAPE
                    and sh.auto_shape_type == MSO_SHAPE.OVAL
                    and sh.top > top and sh.width < Inches(0.10))
    assert checks > 0, "aucun jalon livre n'est coche"
    assert dots > 0, "aucun jalon en cours n'a son point central"


def test_no_box_is_dropped_at_this_density(db, fake):
    """Aucune boite comptee en « +... » sous la frise: le calcul doit trouver une
    mise en page pour toutes, quitte a empiler et a descendre d'un corps.

    C'est l'invariant qui paie les autres. Un corps plus gros qui fait tomber deux
    boites sous la frise rend le document moins lisible, pas plus: ce qui manque
    ne se lit pas du tout.
    """
    prs, _ = _deck(db, fake)
    notes = [(i, sh.text_frame.text) for i, s in enumerate(list(prs.slides)[1:])
             for sh in s.shapes
             if sh.has_text_frame and sh.text_frame.text.startswith("+")]
    assert not notes, notes[:5]


def test_no_milestone_is_lost_at_this_density(db, fake):
    """Ce que la frise ne tient pas a un corps lisible part sur la slide de detail
    de la squad: chaque jalon se lit sur l'une ou l'autre, aucun n'est tu."""
    prs, data = _deck(db, fake)
    rows = [r for blk in data["tribes"] for r in blk["squads"] if r.get("detail")]
    slides = list(prs.slides)[1:]
    text = {}
    k = 0
    for r in rows:
        own = [slides[k]]
        k += 1
        while k < len(slides) and any(sh.has_text_frame and " : détail" in sh.text_frame.text
                                      for sh in slides[k].shapes):
            own.append(slides[k]); k += 1
        parts = []
        for s in own:
            for sh in s.shapes:
                if sh.has_text_frame:
                    parts.append(sh.text_frame.text)
                elif sh.has_table:
                    parts += [c.text for row in sh.table.rows for c in row.cells]
        text[r["name"]] = " ".join(" ".join(parts).split())
    for r in rows:
        for g in report_mod.timeline_groups(r["detail"]):
            for it in g["items"]:
                # Le debut du titre: sur la frise, un titre long peut finir en « … ».
                head = " ".join(it["title"].split())[:12]
                assert head in text[r["name"]], (r["name"], it["title"])
