"""PowerPoint rendering: the four decks the product exports.

Dashboard, roadmap swimlane, initiatives and cross-team dependencies. Kept apart
from ``report`` because it is 900 lines that share almost nothing with the HTML
path - eight names, all of which now live in ``reportcommon`` - and because the
python-pptx machinery reads very differently from string templating.

The public names stay importable from ``report`` as before: it re-exports them,
so nothing that used ``from .report import render_pptx`` had to change.
"""
from __future__ import annotations

import io
from datetime import datetime


from . import pptxtpl
from .exportspec import block_on, bparam, sparam
from .models import KEY_MESSAGES_MAX as KM_MAX
from .reportcommon import (_people_line, _sep, fmt_date, fmt_datetime, fmt_money, MOOD_CLOUD, MOOD_CLOUD_BOX, MOOD_CLOUD_EYES,
                           MOOD_CLOUD_STROKE,
                           STAGE_COLOR, _DEP_T, _INIT_T, _MONTHS, _lang, nature_label, natures_text, quarter_short,
                           _status_label, _status_rag, group_by_initiative,
                           mood_cloud_mouth_points, mood_cloud_outline, mood_label,
                           rt, timeline_groups,
                           wrap_lines)


# ----- PPTX rendering -------------------------------------------------------------

# Brand palette (mirrors the app theme): navy / accent + RAG.
_BRAND = {
    "navy": "#1E2761", "navy_deep": "#141B47", "accent": "#175CD3",
    "green": "#027A48", "orange": "#B54708", "red": "#B42318",
    # Une encre presque noire: sur un videoprojecteur fatigue, un gris anthracite
    # perd la moitie de son contraste et le texte se devine au lieu de se lire.
    "ink": "#111827", "muted": "#55606E", "card": "#F1F5F9",
    "line": "#E2E8F0", "white": "#FFFFFF", "zebra": "#F8FAFC",
}


_RAG_BRAND = {"red": "#B42318", "amber": "#B54708", "green": "#027A48", "grey": "#6B7280"}
# Les couleurs de statut suivent celles du theme du Studio quand il en fixe.
RAG_MAP = {"red": "red", "amber": "orange", "green": "green"}


# Libelles propres aux decks. Ils vivent ici plutot que dans reportcommon: seul le
# PowerPoint les ecrit (une colonne, une legende, une mention de bas de slide que
# le HTML dit autrement).
_PT = {
    "fr": {
        "h_last": "Dernière saisie",
        "never": "jamais",
        "last_on": "dernière saisie le {d}",
        "last_never": "aucune saisie",
        "stale_since": "périmée depuis {n} j",
        "gen_on": "Généré le {d}",
        "as_of": "Version du {d}",
        "as_of_missing_one": "1 squad sans saisie à cette date : {names}",
        "as_of_missing": "{n} squads sans saisie à cette date : {names}",
        "continued": "suite",
        "km_more_one": "+1 autre message",
        "km_more": "+{n} autres messages",
        "km_more_next_one": "+1 autre message en slide suivante",
        "km_more_next": "+{n} autres messages en slide suivante",
        "tl_dropped_next_one": "1 boîte de jalons en slide suivante",
        "tl_dropped_next": "{n} boîtes de jalons en slide suivante",
        "detail_title": "{squad} : détail",
        "detail_milestones": "Jalons qui ne tenaient pas sur la frise",
        "detail_messages": "Messages clés",
        "h_when": "Quand",
        "h_commitment": "Initiative",
        "h_milestone": "Jalon",
        "h_status": "Statut",
        "h_type": "Type",
        "h_message": "Message",
        "late_frame": "Engagement en retard",
        "budget_empty": "Montants non renseignés",
        "budget_none": "Pas de budget dans ce document",
        "budget_off": "Budget non suivi pour cette squad",
        "blocked_one": "1 jalon bloqué",
        "blocked": "{n} jalons bloqués",
        "nothing": "Rien à signaler.",
        "no_leave": "Aucune absence prévue.",
        "more": "+{n} autres",
        "more_next_one": "+1 autre en slide suivante",
        "more_next": "+{n} autres en slide suivante",
        "no_leader": "Aucun squad leader",
        "not_reported": "Non renseigné",
    },
    "en": {
        "h_last": "Last update",
        "never": "never",
        "last_on": "last update {d}",
        "last_never": "no update yet",
        "stale_since": "stale for {n} d",
        "gen_on": "Generated on {d}",
        "as_of": "Version of {d}",
        "as_of_missing_one": "1 squad with no update at that date: {names}",
        "as_of_missing": "{n} squads with no update at that date: {names}",
        "continued": "continued",
        "km_more_one": "+1 more message",
        "km_more": "+{n} more messages",
        "km_more_next_one": "+1 more message on the next slide",
        "km_more_next": "+{n} more messages on the next slide",
        "tl_dropped_next_one": "1 milestone box on the next slide",
        "tl_dropped_next": "{n} milestone boxes on the next slide",
        "detail_title": "{squad}: details",
        "detail_milestones": "Milestones that did not fit on the timeline",
        "detail_messages": "Key messages",
        "h_when": "When",
        "h_commitment": "Initiative",
        "h_milestone": "Milestone",
        "h_status": "Status",
        "h_type": "Type",
        "h_message": "Message",
        "late_frame": "Late commitment",
        "budget_empty": "Amounts not entered",
        "budget_none": "No budget in this document",
        "budget_off": "No budget tracking for this squad",
        "blocked_one": "1 blocked milestone",
        "blocked": "{n} blocked milestones",
        "nothing": "Nothing to report.",
        "no_leave": "No absence planned.",
        "more": "+{n} more",
        "more_next_one": "+1 more on the next slide",
        "more_next": "+{n} more on the next slide",
        "no_leader": "No squad leader",
        "not_reported": "Not reported",
    },
}


def _pt(lang: str, key: str, n: int | None = None, **kw) -> str:
    """Un libelle du deck, au singulier quand n vaut 1 (cle suffixee _one)."""
    table = _PT["en" if lang == "en" else "fr"]
    if n is not None:
        kw["n"] = n
        if n == 1 and key + "_one" in table:
            key += "_one"
    s = table.get(key, key)
    return s.format(**kw) if kw else s


def _cut(text: str, n: int) -> str:
    """Coupe a n caracteres, sur un mot quand c'est possible, avec des points de
    suspension. PowerPoint n'en met pas: sans coupe il passe a la ligne et sort
    de la forme."""
    text = (text or "").strip()
    if len(text) <= n:
        return text
    head = text[:max(1, n - 1)]
    if " " in head[n // 2:]:
        head = head.rsplit(" ", 1)[0]
    # Un mot deja abrege (« environnem… ») ne recoit pas un second signe: il en
    # sortait « …… », et le deuxieme passait seul sur une ligne de plus.
    return head.rstrip(" ,;:.…") + "…"


def _cut_middle(text: str, n: int) -> str:
    """Coupe au milieu en gardant la fin: « Squad supplementaire 12 » et « ... 13 »
    restent distincts (« Squad sup…taire 12 »), la ou une coupe a droite donnait
    trois fois le meme « Squad supplementai… »."""
    text = (text or "").strip()
    if len(text) <= n:
        return text
    tail = max(1, (n - 1) // 2)
    head = max(1, n - 1 - tail)
    return text[:head].rstrip() + "…" + text[-tail:].lstrip()


def _wrap_fit(text: str, cpl: int, lines: int, *, reserve: int = 0) -> str:
    """Le texte qui tient sur ``lines`` lignes de ``cpl`` caracteres, coupe aux
    espaces comme PowerPoint le fera, la derniere ligne finie par « … » s'il en
    reste. ``reserve`` garde de la place en fin de derniere ligne (une phase
    « (GA) » ajoutee apres). Un mot plus long qu'une ligne est seul abrege.

    Couper au nombre total de caracteres ne suffit pas: un mot qui ne tient pas en
    fin de ligne passe a la suivante, et un « … » isole finissait sur une ligne
    de plus que la forme n'en a."""
    cpl, lines = max(1, int(cpl)), max(1, int(lines))
    words = [w if len(w) <= cpl else w[:max(1, cpl - 1)] + "…" for w in (text or "").split()]
    out, cur, i = [], "", 0
    while i < len(words):
        w = words[i]
        cand = f"{cur} {w}" if cur else w
        limit = cpl - (reserve if len(out) == lines - 1 else 0)
        if len(cand) <= limit:
            cur, i = cand, i + 1
            continue
        if len(out) == lines - 1 or not cur:
            # Derniere ligne pleine: elle finit sur un mot entier suivi de « … »
            # (« certifiees… » plutot que « certi… »). Un mot seul trop long pour
            # elle est le seul cas ou l'on coupe dans un mot.
            if cur and len(cur) + 1 <= limit:
                out.append(cur.rstrip(" ,;:.…") + "…")
            else:
                rest = " ".join([cur] + words[i:]) if cur else " ".join(words[i:])
                out.append(_cut(rest, max(2, limit)))
            return " ".join(out)
        out.append(cur)
        cur = ""
    if cur:
        out.append(cur)
    return " ".join(out)


def _pct(n, lang: str) -> str:
    """Un pourcentage comme on l'ecrit: « 48 % » (espace fine insecable) en
    francais, « 48% » en anglais. Le deck melangeait « 33 % » et « 48% »."""
    return f"{n}\u202f%" if lang != "en" else f"{n}%"


def _short_words(text: str, cpl: int) -> str:
    """Abrege les mots plus longs qu'une ligne (« environnem… »): PowerPoint les
    couperait au milieu, sans signe, et « deploiemen / t » se lit plus mal."""
    return " ".join(w if len(w) <= cpl else w[:max(1, cpl - 1)] + "…"
                    for w in (text or "").split())


def _version_line(data: dict, lang: str) -> str:
    """La mention d'une version passee, datee comme on l'ecrit et nommant les
    squads qui n'avaient rien soumis (et non plus « version du 2026-08-22 »)."""
    if not data.get("as_of"):
        return ""
    out = _pt(lang, "as_of", d=fmt_date(data["as_of"], lang))
    missing = data.get("as_of_missing") or []
    if missing:
        names = [m if isinstance(m, str) else (m.get("name") or "") for m in missing]
        out += ", " + _pt(lang, "as_of_missing", n=len(names), names=_cut(", ".join(names), 90))
    return out


def _last_update(r: dict, gen, lang: str) -> tuple[str, bool]:
    """La date de la derniere saisie d'une squad et si elle est perimee.

    Le rapport donne l'age en jours a la generation: la date s'en deduit, et c'est
    elle qu'on lit en comite (« il y a 13 jours » ne dit rien une semaine apres)."""
    from datetime import timedelta
    age = r.get("age_days")
    if age is None:
        return _pt(lang, "never"), True
    when = gen - timedelta(days=int(age)) if isinstance(gen, datetime) else None
    return (fmt_date(when.date(), lang) if when else f"J-{age}"), bool(r.get("is_stale"))


# Le corps du texte des decks: voir pptxtpl.FONT_SCALE. Les deux noms sont repris ici
# parce que la largeur d'une pastille se calcule au caractere, donc a partir du meme
# facteur que la police qu'elle entoure.
FONT_SCALE = pptxtpl.FONT_SCALE
_fs = pptxtpl.font_size


# Runaway guard on per-squad detail slides. Set well above any realistic squad
# count so an explicit export never silently drops the squads the user picked;
# if it is ever exceeded, render_pptx adds a visible "N more squads" notice slide
# rather than dropping them without a trace.
_MAX_DETAIL_SLIDES = 300


def _pptx_toolkit():
    """Import python-pptx lazily and return the bits used to build a deck."""
    from pptx import Presentation
    from pptx.util import Inches, Pt, Emu
    from pptx.dml.color import RGBColor
    from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
    from pptx.enum.shapes import MSO_SHAPE
    return Presentation, Inches, Pt, Emu, RGBColor, PP_ALIGN, MSO_ANCHOR, MSO_SHAPE


def select_squads(rows: list[dict], sec: dict | None) -> list[dict]:
    """The squads a section shows, in the order it shows them (``filter`` and
    ``sort`` of the Studio). Without a section: all of them, in document order."""
    from .report import is_attention, severity_key
    flt = sparam(sec, "filter", "all")
    if flt == "attention":
        rows = [r for r in rows if is_attention(r)]
    elif flt == "reported":
        rows = [r for r in rows if r.get("age_days") is not None]
    elif flt == "stale":
        rows = [r for r in rows if r.get("is_stale") or r.get("age_days") is None]
    srt = sparam(sec, "sort", "order")
    if srt == "severity":
        rows = sorted(rows, key=severity_key)
    elif srt == "name":
        rows = sorted(rows, key=lambda r: (r.get("name") or "").lower())
    elif srt == "progress":
        rows = sorted(rows, key=lambda r: (r.get("annual_pct") or 0))
    return list(rows)


def render_pptx(data: dict) -> bytes:
    """Render the weekly report as a branded deck (requires python-pptx):
    a summary one-pager (dropped for a single-squad export) followed by one slide
    per squad, each built on the year's timeline: quarters and their progress, OTD
    commitments placed on their date, then one row per commitment carrying the
    milestones that hold it, with key messages and budget along the bottom. The
    roadmap-only swimlane deck is produced separately by render_roadmap_pptx."""
    from .exportspec import system_spec
    prs = pptxtpl.new_deck()
    deck = report_deck(prs, data)
    kind = "dashboard" if data.get("doc") == "dashboard" else "weekly"
    for sec in system_spec(kind)["sections"]:
        deck[sec["type"]](sec)
    deck["finish"]()
    return pptxtpl.save_deck(prs)


def report_deck(prs, data: dict) -> dict:
    """The section drawers of the report family (dashboard, weekly report), bound to
    one deck and one data set: ``{"summary": f(sec), "squad": f(sec), "attention":
    f(sec)}``, plus the squad slide's parts for the Studio's free layouts. A section
    is a Studio section (see ``exportspec``); its blocks and parameters switch parts
    of the slide on and off. The Standard sections draw the deck the product always
    made."""
    Presentation, Inches, Pt, Emu, RGBColor, PP_ALIGN, MSO_ANCHOR, MSO_SHAPE = _pptx_toolkit()

    def rgb(hexstr: str) -> RGBColor:
        return RGBColor.from_string(hexstr.lstrip("#").upper())

    B = {k: rgb(v) for k, v in pptxtpl.palette(_BRAND, pptxtpl.BRAND_MAP).items()}
    _RAG_BRAND = pptxtpl.palette(globals()["_RAG_BRAND"], RAG_MAP)
    lang = data.get("lang", "fr")

    def new_slide():
        return pptxtpl.add_slide(prs)

    def textbox(s, left, top, width, height, text, size, *, bold=False, color=None,
                align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP, wrap=True):
        box = s.shapes.add_textbox(left, top, width, height)
        tf = box.text_frame
        tf.word_wrap = wrap
        tf.vertical_anchor = anchor
        tf.margin_left = tf.margin_right = Emu(0)
        tf.margin_top = tf.margin_bottom = Emu(0)
        p = tf.paragraphs[0]
        p.alignment = align
        r = p.add_run(); r.text = text
        r.font.size = Pt(_fs(size)); r.font.bold = bold
        r.font.color.rgb = color if color is not None else B["ink"]
        return box

    def rect(s, left, top, width, height, fill, line=None):
        sh = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, left, top, width, height)
        sh.fill.solid(); sh.fill.fore_color.rgb = fill
        if line is None:
            sh.line.fill.background()
        else:
            sh.line.color.rgb = line
        sh.shadow.inherit = False
        return sh

    def place(sh, lines, *, anchor=MSO_ANCHOR.TOP, ml=0.1, mt=0.06, mr=0.1, mb=0.06):
        """Write paragraphs INTO a shape's own text frame, so the text is part of
        the shape (not a separate textbox floating on top). Each line is
        (text, size_pt, color[, bold, align, space_after_pt])."""
        tf = sh.text_frame
        tf.word_wrap = True
        tf.vertical_anchor = anchor
        tf.margin_left = Inches(ml); tf.margin_right = Inches(mr)
        tf.margin_top = Inches(mt); tf.margin_bottom = Inches(mb)
        for i, ln in enumerate(lines):
            txt, size, color = ln[0], ln[1], ln[2]
            bold = ln[3] if len(ln) > 3 else False
            align = ln[4] if len(ln) > 4 else PP_ALIGN.LEFT
            sa = ln[5] if len(ln) > 5 else 2
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.alignment = align
            p.space_after = Pt(sa)
            r = p.add_run(); r.text = txt
            r.font.size = Pt(_fs(size)); r.font.bold = bold; r.font.color.rgb = color
        return sh

    def bullets(s, left, top, width, height, lines, size):
        """A text box with one paragraph per (text, color, bold) line."""
        box = s.shapes.add_textbox(left, top, width, height)
        tf = box.text_frame
        tf.word_wrap = True
        tf.margin_left = tf.margin_right = Emu(0)
        tf.margin_top = tf.margin_bottom = Emu(0)
        for i, (txt, color, bold) in enumerate(lines):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.space_after = Pt(2)
            r = p.add_run(); r.text = txt
            r.font.size = Pt(_fs(size)); r.font.bold = bold; r.font.color.rgb = color
        return box

    def style_cell(cell, text, size, color, *, bold=False, align=PP_ALIGN.LEFT, fill=None):
        cell.margin_left = Inches(0.06); cell.margin_right = Inches(0.04)
        cell.margin_top = Emu(0); cell.margin_bottom = Emu(0)
        cell.vertical_anchor = MSO_ANCHOR.MIDDLE
        if fill is not None:
            cell.fill.solid(); cell.fill.fore_color.rgb = fill
        else:
            cell.fill.background()
        cell.text = text or " "
        p = cell.text_frame.paragraphs[0]
        p.alignment = align
        if p.runs:
            r = p.runs[0]
            r.font.size = Pt(_fs(size)); r.font.bold = bold; r.font.color.rgb = color

    # ----- app-styled primitives (rounded cards, chips, progress bars) -----------
    def rrect(s, left, top, width, height, fill, *, line=None, radius=0.08):
        sh = s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, left, top, width, height)
        try:
            sh.adjustments[0] = radius
        except Exception:
            pass
        sh.fill.solid(); sh.fill.fore_color.rgb = fill
        if line is None:
            sh.line.fill.background()
        else:
            sh.line.color.rgb = line; sh.line.width = Pt(1)
        sh.shadow.inherit = False
        return sh

    def card(s, left, top, width, height, title=None):
        sh = rrect(s, left, top, width, height, B["white"], line=B["line"], radius=0.05)
        if title:
            # Title lives in the card's own text frame (top-anchored), not as an
            # overlay; body content is added by the caller as child shapes.
            place(sh, [(title, 12, B["navy"], True)], anchor=MSO_ANCHOR.TOP, ml=0.18, mt=0.12, mr=0.18)
        return sh

    def chip(s, left, top, text, fill, *, color=None, size=10):
        w = Inches(0.26 + 0.082 * pptxtpl.font_scale() * len(text))
        sh = rrect(s, left, top, w, Inches(0.3), fill, radius=0.5)
        tf = sh.text_frame
        tf.word_wrap = False
        tf.margin_left = tf.margin_right = Inches(0.07)
        tf.margin_top = tf.margin_bottom = Emu(0)
        p = tf.paragraphs[0]; p.alignment = PP_ALIGN.CENTER
        r = p.add_run(); r.text = text
        r.font.size = Pt(_fs(size)); r.font.bold = True
        r.font.color.rgb = color if color is not None else B["white"]
        return Emu(int(left) + int(w))

    def chips_row(s, left, top, items, *, gap=0.1):
        x = int(left)
        for text, fill in items:
            x = int(chip(s, Emu(x), top, text, fill))
            x += int(Inches(gap))

    def pbar(s, left, top, width, pct, color):
        rrect(s, left, top, width, Inches(0.12), rgb("#E2E8F0"), radius=0.5)
        p = max(0, min(100, int(pct or 0)))
        if p > 0:
            rrect(s, left, top, Emu(int(int(width) * p / 100)), Inches(0.12), color, radius=0.5)

    gen = data["generated_at"]
    gen_str = fmt_datetime(gen, lang) if isinstance(gen, datetime) else str(gen)
    # La version passee se dit a part, datee comme on l'ecrit, et non plus collee
    # a l'heure de generation en ISO.
    version = _version_line(data, lang)
    sm = data["summary"]
    squads = [r for blk in data["tribes"] for r in blk["squads"]]
    margin = Inches(0.5)

    # ---------------- Summary one-pager (report kind) -----------------------------
    # Le tableau des squads ne cache plus rien: au-dela de ce qu'une slide tient,
    # il continue sur la suivante. « +3 autres squads » faisait disparaitre une
    # squad a risque derriere des squads vertes.
    ROWS_FIRST, ROWS_NEXT = 14, 20

    def summary_header(s, cont: bool):
        band = rect(s, Inches(0), Inches(0), prs.slide_width, Inches(1.12), B["navy"])
        title = f'{data["app_name"]} | {rt(lang, "dashboard_doc" if data.get("doc") == "dashboard" else "report")}'
        if cont:
            title += f' ({_pt(lang, "continued")})'
        # Title + subtitle are the band's own text; the right-corner meta stays a
        # corner label (left title and right meta can't share one text frame).
        place(band, [
            (title, 26, B["white"], True, PP_ALIGN.LEFT, 5),
            (f'{data["scope_name"]}, {rt(lang, "year")} {data["year"]}', 13, rgb("#C7D2FE"), False, PP_ALIGN.LEFT, 0),
        ], anchor=MSO_ANCHOR.TOP, ml=0.55, mt=0.18, mr=4.2)
        meta = rt(lang, "generated_full", d=gen_str)
        if not data.get("as_of"):
            meta += "\n" + rt(lang, "window_full", n=data["since_days"])
        textbox(s, Inches(9.3), Inches(0.3), Inches(3.5), Inches(0.6), meta, 11,
                color=rgb("#C7D2FE"), align=PP_ALIGN.RIGHT)

    TABLE_COLS = ("name", "leader", "status", "progress", "blocked", "at_risk", "last")

    def squad_table(s, rows, top, columns=None, left=None, width=None):
        """Le tableau des squads, aux colonnes choisies (toutes par defaut), sur
        toute la largeur utile ou dans le cadre donne (EMU)."""
        heads = {"name": rt(lang, "h_squad"), "leader": rt(lang, "h_leader"), "status": rt(lang, "h_status"),
                 "progress": rt(lang, "h_progress"), "blocked": rt(lang, "h_blocked"),
                 "at_risk": rt(lang, "h_atrisk"), "last": _pt(lang, "h_last")}
        fr = {"name": 0.27, "leader": 0.20, "status": 0.12, "progress": 0.10, "blocked": 0.09,
              "at_risk": 0.09, "last": 0.13}
        keys = [k for k in (columns or TABLE_COLS) if k in heads] or ["name"]
        # Une version passee n'a pas de « derniere saisie » a montrer: l'age porte
        # par les donnees est celui d'aujourd'hui, pas celui de la version.
        if data.get("as_of"):
            fr = {"name": 0.30, "leader": 0.235, "status": 0.13, "progress": 0.115, "blocked": 0.11,
                  "at_risk": 0.11}
            keys = [k for k in keys if k != "last"] or ["name"]
        full = list(fr) == keys
        wfrac = [fr[k] for k in keys]
        if not full:
            tot = sum(wfrac)
            wfrac = [f / tot for f in wfrac]
        headers = [heads[k] for k in keys]
        x0 = margin if left is None else left
        table_w = int(prs.slide_width - margin * 2) if width is None else int(width)
        widths = [Emu(int(table_w * f)) for f in wfrac]
        nrows = len(rows) + 1
        tbl = s.shapes.add_table(max(nrows, 2), len(headers), x0, top, Emu(table_w),
                                 Inches(0.34) + Inches(0.255) * (nrows - 1)).table
        for ci, w in enumerate(widths):
            tbl.columns[ci].width = w
        for ci, k in enumerate(keys):
            align = PP_ALIGN.LEFT if k in ("name", "leader") else PP_ALIGN.CENTER
            style_cell(tbl.cell(0, ci), heads[k], 10, B["white"], bold=True, align=align, fill=B["navy"])
        for ri, r in enumerate(rows, start=1):
            zebra = B["zebra"] if ri % 2 == 0 else B["white"]
            last, stale = _last_update(r, gen, lang)
            # Une squad qui n'a jamais rien saisi n'est pas « En cours » en vert:
            # rien ne le mesure. (Une version passee garde le statut de sa date.)
            if r.get("age_days") is None and not data.get("as_of"):
                st_txt, st_col = _pt(lang, "not_reported"), rgb(_RAG_BRAND["grey"])
            else:
                st_txt, st_col = _status_label(r["status"], lang), rgb(_RAG_BRAND[r["status_rag"]])
            cells = {
                "name": (_cut(r["name"], 34), B["ink"], True, PP_ALIGN.LEFT),
                "leader": (_cut(r["leader"] or "-", 26), B["muted"], False, PP_ALIGN.LEFT),
                "status": (st_txt, st_col, True, PP_ALIGN.CENTER),
                "progress": (_pct(r["annual_pct"], lang), B["ink"], False, PP_ALIGN.CENTER),
                "blocked": (str(r["blocked"] or "-"), B["red"] if r["blocked"] else B["muted"], r["blocked"] > 0, PP_ALIGN.CENTER),
                "at_risk": (str(r["at_risk"] or "-"), B["orange"] if r["at_risk"] else B["muted"], r["at_risk"] > 0, PP_ALIGN.CENTER),
                # Une saisie perimee se voit sur sa ligne, pas seulement dans le
                # total de la tuile du dessus.
                "last": (last, B["orange"] if stale else B["muted"], stale, PP_ALIGN.CENTER),
            }
            for ci, k in enumerate(keys):
                val, color, bold, align = cells[k]
                style_cell(tbl.cell(ri, ci), val, 9.5, color, bold=bold, align=align, fill=zebra)

    KPI_ITEMS = ("squads", "progress", "blocked", "at_risk", "stale")

    def kpi_tiles(s, left, top, total_w, kh, items=None):
        """Les compteurs de la synthese, en cartes egales sur la largeur donnee (EMU)."""
        allk = {
            "squads": (rt(lang, "k_squads"), str(sm["squads_total"]), B["navy"]),
            "progress": (rt(lang, "k_progress"), _pct(sm["avg_progress"], lang), B["accent"]),
            "blocked": (rt(lang, "k_blocked"), str(sm["blocked"]), B["red"] if sm["blocked"] else B["ink"]),
            "at_risk": (rt(lang, "k_atrisk"), str(sm["at_risk"]), B["orange"] if sm["at_risk"] else B["ink"]),
            "stale": (rt(lang, "k_stale"), str(sm["stale"]), B["orange"] if sm["stale"] else B["ink"]),
        }
        kpis = [allk[k] for k in (items if items is not None else KPI_ITEMS) if k in allk]
        if not kpis:
            return
        gap = Inches(0.14)
        n = len(kpis)
        card_w = Emu(int((total_w - gap * (n - 1)) / n))
        for i, (label, val, color) in enumerate(kpis):
            x = Emu(int(left) + i * (int(card_w) + int(gap)))
            kp = rect(s, x, top, card_w, kh, B["card"], line=B["line"])
            # Value + label are the card's own text, vertically centered.
            place(kp, [(val, 26, color, True, PP_ALIGN.CENTER, 4),
                       (label, 10, B["muted"], False, PP_ALIGN.CENTER, 0)],
                  anchor=MSO_ANCHOR.MIDDLE, ml=0.05, mr=0.05)

    def summary_slide(sec=None):
        rows_all = select_squads(squads, sec)
        first = int(sparam(sec, "rows_first", ROWS_FIRST) or ROWS_FIRST)
        nxt = int(sparam(sec, "rows_next", ROWS_NEXT) or ROWS_NEXT)
        cols = bparam(sec, "table", "columns", None)
        head_on = block_on(sec, "header")
        s = new_slide()
        if head_on:
            summary_header(s, False)
        if block_on(sec, "kpis"):
            kpi_tiles(s, margin, Inches(1.34), prs.slide_width - margin * 2, Inches(1.05),
                      bparam(sec, "kpis", "items", None))
        top = 2.62
        if version and block_on(sec, "version"):
            # Un document date qui ne se dit pas date a l'air du rapport du jour.
            textbox(s, margin, Inches(2.44), prs.slide_width - margin * 2, Inches(0.2),
                    _cut(version, 150), 10, bold=True, color=B["orange"])
            top = 2.72
        if not block_on(sec, "table"):
            return
        squad_table(s, rows_all[:first], Inches(top), cols)
        rest = rows_all[first:]
        while rest:
            s = new_slide()
            if head_on:
                summary_header(s, True)
            squad_table(s, rest[:nxt], Inches(1.34), cols)
            rest = rest[nxt:]

    def squad_table_in(s, X, Y, W, H, params=None):
        """Le tableau des squads dans un cadre (pouces): autant de lignes qu'il en tient."""
        params = params or {}
        rows = select_squads(squads, {"params": params})
        fit = max(1, int((H - 0.34) / 0.255))
        squad_table(s, rows[:fit], Inches(Y), params.get("columns"), Inches(X), Inches(W))

    # ---------------- Points d'attention (rapport hebdo) ---------------------------
    # Le deck hebdo annoncait une fenetre de sept jours et montrait la meme chose
    # que le tableau de bord. Ce que le HTML dit en plus (les squads a regarder,
    # les absences qui arrivent) a ici sa
    # slide, juste apres la synthese.
    def attention_rows(which):
        """(titre, lignes, texte si vide) d'une colonne des points d'attention."""
        out = []
        if which == "attention":
            for r in data.get("attention") or []:
                bits = []
                if r.get("blocked"):
                    bits.append(_pt(lang, "blocked", n=r["blocked"]))
                if r.get("is_stale"):
                    last, _st = _last_update(r, gen, lang)
                    bits.append(f'{_pt(lang, "last_on", d=last)} ({_pt(lang, "stale_since", n=r["age_days"])})'
                                if r.get("age_days") is not None else _pt(lang, "last_never"))
                out.append((r["name"], ", ".join(bits),
                            B["red"] if r.get("blocked") else B["orange"]))
            return rt(lang, "attention"), out, _pt(lang, "nothing")
        for lv in data.get("leaves_upcoming") or []:
            extra = f' ({rt(lang, "leaves_pending")})' if lv.get("status") == "pending" else ""
            out.append((lv["name"], f'{lv["start"]} - {lv["end"]}, {lv["days"]:g} {rt(lang, "days_short")}{extra}',
                        B["ink"]))
        return rt(lang, "leaves_upcoming"), out, _pt(lang, "no_leave")

    def attention_column(s, which, x, y=1.34, cw=None, h=5.8, *, start=0, paged=False, titled=True,
                         flows_on=False):
        """Une colonne des points d'attention, dans ce cadre (pouces), a partir de
        la ligne ``start``. Rend le nombre de lignes posees. ``paged``: la suite
        part sur la slide suivante, la colonne le dit au lieu de « +N »."""
        title, rows, empty = attention_rows(which)
        if start:
            title += f' ({_pt(lang, "continued")})'
        if not titled:
            title = " "        # la meme hauteur de titre: les lignes restent alignees
        all_rows, rows = rows, rows[start:]
        sh = rrect(s, Inches(x), Inches(y), Inches(cw), Inches(h), B["white"], line=B["line"], radius=0.03)
        paras = [(title, 13, B["navy"], True, PP_ALIGN.LEFT, 8)]
        # La place se compte en lignes, et chaque texte passe a la ligne
        # (deux au plus): coupee sur une seule, « dernière saisie le ... »
        # perdait justement « (périmée depuis 13 j) ».
        cpl = int((cw - 0.4) / (0.0068 * _fs(10.5)))
        line = _fs(10.5) * 1.2 / 72.0
        budget = (h - 0.16 - 0.1 - _fs(13) * 1.2 / 72.0 - 8 / 72.0) - line  # garde la ligne « +N »
        used, shown = 0.0, 0
        for name, info, color in rows:
            nl, il = min(2, wrap_lines(name, cpl)), (min(2, wrap_lines(info, cpl)) if info else 0)
            need = (nl + il) * line + 6 / 72.0
            if used + need > budget:
                break
            paras.append((_wrap_fit(name, cpl, nl), 10.5, color, True, PP_ALIGN.LEFT, 0))
            if info:
                paras.append((_wrap_fit(info, cpl, il), 10, B["muted"], False, PP_ALIGN.LEFT, 6))
            used += need
            shown += 1
        if len(rows) > shown and not flows_on:   # la colonne voisine continue: rien a dire
            more = (_pt(lang, "more_next", n=len(rows) - shown) if paged
                    else _pt(lang, "more", n=len(rows) - shown))
            paras.append((more, 10, B["muted"], False, PP_ALIGN.LEFT, 0))
        if not all_rows:
            paras.append((empty, 10.5, B["muted"], False, PP_ALIGN.LEFT, 0))
        place(sh, paras, anchor=MSO_ANCHOR.TOP, ml=0.2, mt=0.16, mr=0.2)
        return max(shown, 1) if rows else 0

    def attention_slide(sec=None):
        s = new_slide()
        if block_on(sec, "header"):
            summary_header(s, False)
        cols = [w for w in ("attention",) if block_on(sec, w)]
        # Les absences n'ont une colonne que si le module est actif: sinon
        # « Aucune absence prevue » affirmait ce que personne ne saisit.
        if data.get("leaves_enabled", True) and block_on(sec, "leaves"):
            cols.append("leaves")
        nc = len(cols)
        if not nc:
            return
        # Rien ne se tait: une colonne qui deborde continue sur une slide
        # « (suite) », qui ne reprend que les colonnes qui ont encore a dire.
        total = {w: len(attention_rows(w)[1]) for w in cols}
        done = {w: 0 for w in cols}
        first = True
        while first or any(done[w] < total[w] for w in cols):
            if not first:
                s = new_slide()
                if block_on(sec, "header"):
                    summary_header(s, True)
            left = [w for w in cols if done[w] < total[w]]
            # Une page de suite garde trois colonnes: la liste qui continue en
            # occupe plusieurs, l'une apres l'autre, au lieu d'une seule colonne
            # au milieu d'une slide vide.
            if first:
                slots = [(w, True) for w in cols]
            else:
                share = [3 // len(left) + (1 if i < 3 % len(left) else 0) for i in range(len(left))]
                slots = [(w, k == 0) for w, n in zip(left, share) for k in range(n)]
            cw = (13.333 - 1.0 - (len(slots) - 1) * 0.2) / len(slots)
            for i, (which, titled) in enumerate(slots):
                if not titled and done[which] >= total[which]:
                    continue
                last = i + 1 == len(slots) or slots[i + 1][0] != which
                done[which] += attention_column(s, which, 0.5 + i * (cw + 0.2), 1.34, cw, 5.8,
                                                start=done[which], paged=True, titled=titled,
                                                flows_on=not last)
            first = False

    # ---------------- Une slide par squad: la frise de l'annee --------------------
    #
    # Trois etages, et un seul sens de lecture: les trimestres et les mois en
    # tete, les engagements poses sur leur mois, puis les boites de jalons, reliees
    # a leur date par un trait qui ne remonte jamais plus haut que les
    # engagements. C'est ce qui garantit qu'aucun trait ne traverse un titre.
    # La coche de statut d'un jalon: a 0,10 pouce elle faisait deux millimetres et
    # ne se voyait pas une fois la slide projetee.
    TICK = 0.15

    # La coche d'un jalon dit les trois etats demandes par le dessin et pas
    # seulement par la couleur: **fait** = pastille pleine et cochee, **en
    # cours** = anneau avec un point au centre, **pas commence** = anneau vide.
    # Deux anneaux identiques ne distinguaient pas ce qui avance de ce qui
    # dort, et une couleur seule ne se lit pas une fois la slide projetee.
    CHECK = [(0.10, 0.50), (0.38, 0.80), (0.90, 0.18), (1.00, 0.30),
             (0.38, 1.00), (0.00, 0.62)]

    def _tick(s, x, y, status):
        ink = rgb(_RAG_BRAND[_status_rag(status)])
        ring = s.shapes.add_shape(MSO_SHAPE.OVAL, Inches(x), Inches(y),
                                  Inches(TICK), Inches(TICK))
        ring.line.color.rgb = ink; ring.line.width = Pt(1.5)
        ring.shadow.inherit = False
        if status != "done":
            ring.fill.background()
            if status and status != "not_started":   # en cours, a risque, bloque (pas demarre : anneau vide)
                d = TICK * 0.40
                dot = s.shapes.add_shape(MSO_SHAPE.OVAL,
                                         Inches(x + (TICK - d) / 2),
                                         Inches(y + (TICK - d) / 2),
                                         Inches(d), Inches(d))
                dot.fill.solid(); dot.fill.fore_color.rgb = ink
                dot.line.fill.background(); dot.shadow.inherit = False
            return
        ring.fill.solid(); ring.fill.fore_color.rgb = ink
        s_ = TICK * 0.62
        ox, oy = x + TICK * 0.19, y + TICK * 0.16
        pts = [(ox + px * s_, oy + py * s_) for px, py in CHECK]
        builder = s.shapes.build_freeform(Inches(pts[0][0]), Inches(pts[0][1]))
        builder.add_line_segments([(Inches(px), Inches(py)) for px, py in pts[1:]],
                                  close=True)
        mark = builder.convert_to_shape()
        mark.fill.solid(); mark.fill.fore_color.rgb = B["white"]
        mark.line.fill.background(); mark.shadow.inherit = False

    def fit(text: str, chars: int) -> str:
        """Coupe a la largeur disponible. PowerPoint ne sait pas mettre de points
        de suspension: sans coupe il passe a la ligne et sort de la forme."""
        text = text or ""
        return text if len(text) <= chars else text[:max(1, chars - 1)].rstrip() + "\u2026"

    def polygon(s, points, fill, *, line=None, width=None):
        """Un polygone ferme, dessine point par point.

        PowerPoint n'a pas de forme qui ressemble au nuage de l'application: la
        forme « nuage » du logiciel a ses propres bosses, et l'icone du document
        n'etait donc pas celle qu'on voit a l'ecran. Un polygone, lui, se dessine
        exactement comme on l'ecrit, et les deux supports peuvent lire la meme
        description.
        """
        builder = s.shapes.build_freeform(Inches(points[0][0]), Inches(points[0][1]))
        builder.add_line_segments([(Inches(px), Inches(py)) for px, py in points[1:]],
                                  close=True)
        sh = builder.convert_to_shape()
        if fill is None:
            sh.fill.background()
        else:
            sh.fill.solid(); sh.fill.fore_color.rgb = fill
        if line is None:
            sh.line.fill.background()
        else:
            sh.line.color.rgb = line
            if width is not None:
                sh.line.width = width
        sh.shadow.inherit = False
        return sh

    def mood_cloud(s, x, y, w, mood):
        """Le nuage du moral, le meme dessin que dans l'application.

        Contour, yeux et bouche viennent de la description partagee avec le HTML
        (repere de 64 x 46): un emoji dependrait de la police installee sur le
        poste qui ouvre le fichier, et la forme « nuage » de PowerPoint donnait
        une autre silhouette que celle de l'ecran, donc une autre icone.
        """
        pal = MOOD_CLOUD[mood]
        ink, fill = rgb(pal["ink"]), rgb(pal["fill"])
        bw, bh = MOOD_CLOUD_BOX
        h = w * bh / bw
        sx, sy = w / bw, h / bh

        def at(px, py):
            return (x + px * sx, y + py * sy)

        polygon(s, [at(px, py) for px, py in mood_cloud_outline()], fill,
                line=ink, width=Pt(1.6))

        for (ex, ey), r in MOOD_CLOUD_EYES:
            o = s.shapes.add_shape(MSO_SHAPE.OVAL, Inches(x + (ex - r) * sx),
                                   Inches(y + (ey - r) * sy),
                                   Inches(2 * r * sx), Inches(2 * r * sy))
            o.fill.solid(); o.fill.fore_color.rgb = ink
            o.line.fill.background(); o.shadow.inherit = False

        # La bouche est un trait epais: la slide ne connait que des segments, donc
        # on la dessine comme une bande, la courbe et son decalage vers le haut.
        curve = mood_cloud_mouth_points(mood)
        if not curve:
            return
        th = MOOD_CLOUD_STROKE
        band = ([at(px, py + th / 2) for px, py in curve]
                + [at(px, py - th / 2) for px, py in reversed(curve)])
        polygon(s, band, ink)

    def squad_header(s, r, X=0.4, Y=0.14, W=10.72, H=0.74, sec=None):
        """Le bandeau d'une squad: son nom, son responsable, son avancement, sa saisie."""
        hdr = rrect(s, Inches(X), Inches(Y), Inches(W), Inches(H), B["navy"], radius=0.08)
        # Le nom tient sur une ligne: le corps descend d'un cran pour un nom long,
        # puis le nom se coupe. Sur deux lignes, il sortait par le haut du bandeau
        # et poussait la ligne du responsable sous la frise.
        HDR_W = W - 0.56
        name = r["name"] or ""
        for name_fs in (20, 16, 14):
            name_cpl = int(HDR_W / (0.0085 * _fs(name_fs)))
            if len(name) <= name_cpl:
                break
        name = _cut(name, name_cpl)
        # La date de la derniere saisie est dans l'en-tete: une slide d'une seule
        # squad n'avait aucune date, et une squad perimee s'y lisait comme a jour.
        last, stale = _last_update(r, gen, lang)
        when = (_pt(lang, "last_never") if r.get("age_days") is None
                else _pt(lang, "last_on", d=last))
        if stale and r.get("age_days") is not None:
            when += f' ({_pt(lang, "stale_since", n=r["age_days"])})'
        if data.get("as_of"):
            when, stale = "", False
        leader = (f'{rt(lang, "h_leader")}{_sep(lang)}{r["leader"]}' if r.get("leader")
                  else _pt(lang, "no_leader"))
        show = {k: bparam(sec, "header", k, True)
                for k in ("show_leader", "show_progress", "show_last_update", "show_people")}
        if all(show.values()):
            info = (f'{leader}, {rt(lang, "year")} {data["year"]}, '
                    f'{rt(lang, "h_progress_long")} {_pct(r["annual_pct"], lang)}' + (", " if when else ""))
        else:
            if not show["show_last_update"]:
                when, stale = "", False
            bits = ([leader] if show["show_leader"] else []) + [f'{rt(lang, "year")} {data["year"]}']
            if show["show_progress"]:
                bits.append(f'{rt(lang, "h_progress_long")} {_pct(r["annual_pct"], lang)}')
            info = ", ".join(bits) + (", " if when else "")
        people = _people_line(r, lang) if show["show_people"] else ""
        info_cpl = int(HDR_W / (0.0075 * _fs(12)))
        people = _cut(people, max(0, info_cpl - len(info) - len(when) - 2)) if people else ""
        place(hdr, [(name, name_fs, B["white"], True, PP_ALIGN.LEFT, 3)],
              anchor=MSO_ANCHOR.MIDDLE, ml=0.28, mr=0.28)
        p2 = hdr.text_frame.add_paragraph()
        p2.alignment = PP_ALIGN.LEFT
        for txt, color, bold in ((info, rgb("#CDD8F5"), False),
                                 (when, rgb("#FDBA74") if stale else rgb("#CDD8F5"), stale),
                                 (people, rgb("#CDD8F5"), False)):
            if not txt:
                continue
            run = p2.add_run(); run.text = txt
            run.font.size = Pt(_fs(12)); run.font.bold = bold; run.font.color.rgb = color

    def squad_mood(s, r, X=11.20, Y=0.14, sec=None):
        """La carte du moral (1,73 x 0,74 pouce), sa date juste au-dessus."""
        # Le moral: trois niveaux, et la date qui les date. Un moral de mars
        # projete en septembre ment plus surement qu'une case vide.
        mood = r.get("mood")
        # Pas de nuage quand rien n'est declare: un nuage gris se lirait comme un
        # quatrieme niveau, alors que « non renseigne » n'en est pas un.
        mcard = rrect(s, Inches(X), Inches(Y), Inches(1.73), Inches(0.74),
                      B["white"], line=B["line"], radius=0.08)
        # « Team » au-dessus, « Mood » en dessous, le nuage a droite: le niveau se
        # lit sur le visage et sur la couleur, et l'ecrire en toutes lettres a cote
        # revenait a le dire deux fois dans deux centimetres.
        place(mcard, [(rt(lang, "mood_l1"), 12, B["navy"], True, PP_ALIGN.LEFT, 0),
                      (rt(lang, "mood_l2"), 12, B["navy"], True, PP_ALIGN.LEFT, 0)],
              anchor=MSO_ANCHOR.MIDDLE, ml=0.14, mr=0.75, mt=0.04, mb=0.04)
        if mood in MOOD_CLOUD:
            if (X, Y) == (11.20, 0.14):
                mood_cloud(s, 12.18, 0.22, 0.56, mood)
            else:
                mood_cloud(s, X + 0.98, Y + 0.08, 0.56, mood)
        else:
            textbox(s, Inches(X + 0.75), Inches(Y + 0.25), Inches(0.90), Inches(0.24),
                    mood_label(mood, lang), 9, color=B["muted"], align=PP_ALIGN.CENTER)
        # La date se range au-dessus de la carte, seule dans le coin de la slide, et
        # non dans l'encadre du visage. Elle date le moral, elle ne le dit pas: a
        # l'interieur, elle prenait le meme rang que le niveau, qui est la seule
        # chose a lire de loin.
        if r.get("mood_at"):
            textbox(s, Inches(X - 0.30), Inches(max(0.0, Y - 0.14)), Inches(2.03), Inches(0.13),
                    rt(lang, "mood_at", d=fmt_date(r["mood_at"], lang)), 8, color=B["muted"],
                    align=PP_ALIGN.RIGHT)

    def squad_timeline(s, r, TX=0.4, TY=0.96, TW=12.53, TH=5.08, sec=None):
        """La carte de la frise de l'annee d'une squad, dans ce cadre (pouces)."""
        det = r.get("detail") or {}
        std = (TX, TY, TW, TH) == (0.4, 0.96, 12.53, 5.08)

        LBL_X, LBL_W = (0.50, 1.58) if std else (TX + 0.10, 1.58)   # les libelles, a gauche de l'axe
        AX0, AX1 = (2.20, 12.80) if std else (TX + 1.80, TX + TW - 0.13)   # l'axe des douze mois
        MW = (AX1 - AX0) / 12.0            # largeur nominale d'un mois
        QW = MW * 3                        # un trimestre vaut trois mois
        # L'axe est decoupe **par trimestre**, dans les deux bandes a la fois: un
        # trimestre et ses trois mois forment un bloc, et la meme gouttiere separe deux
        # blocs en haut comme en bas. La bande des mois etait d'un seul tenant sous des
        # cartes de trimestre separees: rien ne disait ou Q1 s'arretait, et mars avait
        # l'air de deborder du trimestre qui le contient.
        Q_GAP = 0.09                       # la gouttiere entre deux blocs
        QIW = QW - Q_GAP                   # largeur utile d'un bloc de trimestre
        MIW = QIW / 3.0                    # largeur d'un mois dans son bloc

        def qx(q: int) -> float:
            """Le bord gauche du bloc du trimestre q (0 a 3)."""
            return AX0 + q * QW + Q_GAP / 2

        def mx0(m: int) -> float:
            """Le bord gauche du mois m (0 a 11), dans le bloc de son trimestre."""
            return qx(m // 3) + (m % 3) * MIW
        # La carte d'un trimestre porte une ligne de titre puis sa barre d'avancement:
        # sa hauteur se **deduit du corps du texte**, elle n'est plus un nombre pose a
        # la main. La barre etait a 0,25 pouce du haut, ce qui la mettait juste sous une
        # ligne de 13 points; le corps ayant grandi, la ligne descend plus bas et
        # « Q4  50 % » se retrouvait ecrit par-dessus sa propre barre.
        Q_FS = 13                          # le corps du titre d'un trimestre
        Q_PAD = 0.04                       # la marge interieure de la carte
        Q_LINE = _fs(Q_FS) * 1.2 / 72.0    # la hauteur d'une ligne, au corps reel
        Q_BAR_H = 0.12                     # l'epaisseur de la barre
        Q_BAR_Y = Q_PAD + Q_LINE + 0.02    # la barre, juste sous le titre
        QY = 1.38 if std else TY + 0.42            # la rangee des trimestres
        QH = Q_BAR_Y + Q_BAR_H + Q_PAD
        BAND_Y, BAND_H = QY + QH + 0.04, 0.26        # la bande des mois, juste dessous
        SEP_Y = BAND_Y + BAND_H
        GUTTER = 0.26                      # entre la bande des mois et les boites
        BOX_BOTTOM = 5.82 if std else TY + TH - 0.22   # le bas des boites
        BOX_GAP = 0.12                     # entre deux boites
        BOX_MIN_W = 1.25                   # la largeur sous laquelle un titre de
                                           #   jalon casse ses mots en deux
        TICK = 0.15                        # la coche de statut d'un jalon: a 0,10 pouce
                                           #   elle faisait deux millimetres et ne se
                                           #   voyait pas une fois la slide projetee


        # ----- la carte de la frise -----
        card(s, Inches(TX), Inches(TY), Inches(TW), Inches(TH),
             rt(lang, "h_timeline", year=data["year"]))

        # Un trimestre, son avancement, sa barre. Rien d'autre: le commentaire du
        # trimestre s'inserait entre l'en-tete et la bande des mois, ou il coupait
        # la lecture de l'axe juste la ou elle commence. Il reste dans l'ecran et
        # dans le rapport HTML, qui n'ont pas de hauteur a tenir.
        from pptx.enum.dml import MSO_LINE_DASH_STYLE
        from pptx.enum.shapes import MSO_CONNECTOR
        from pptx.oxml.ns import qn

        months = _MONTHS[_lang(lang)]
        if not bparam(sec, "timeline", "show_done", True):
            det = {**det, "quarters": [{**qd, "items": [it for it in qd.get("items") or []
                                                        if it.get("status") != "done"]}
                                       for qd in det.get("quarters") or []]}
        nat = bparam(sec, "timeline", "natures", "any")
        if nat != "any":
            det = {**det, "quarters": [{**qd, "items": keep_natures(qd.get("items") or [], nat)}
                                       for qd in det.get("quarters") or []]}
        groups = timeline_groups(det)
        qprog = bparam(sec, "timeline", "show_quarter_progress", True)
        notes_on = bparam(sec, "timeline", "show_notes", True)

        def marker_label(x, y, w, h, runs, fs, *, align=PP_ALIGN.LEFT,
                         anchor=MSO_ANCHOR.TOP):
            """Un libelle, sous son etoile ou a cote de sa coche."""
            box = s.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
            tf = box.text_frame
            tf.word_wrap = True
            tf.margin_left = tf.margin_right = Emu(0)
            tf.margin_top = tf.margin_bottom = Emu(0)
            tf.vertical_anchor = anchor
            para = tf.paragraphs[0]
            para.alignment = align
            for text, color, bold in runs:
                run = para.add_run()
                run.text = text
                run.font.size = Pt(_fs(fs)); run.font.bold = bold; run.font.color.rgb = color
            return box


        def status_tick(x, y, status):
            _tick(s, x, y, status)

        quarters = {qd["q"]: qd for qd in det.get("quarters") or []}
        for i, q in enumerate((1, 2, 3, 4)):
            qd = quarters.get(q) or {"pct": 0}
            pct = max(0, min(100, int(qd.get("pct") or 0)))
            # La carte d'un trimestre couvre **exactement ses trois mois**: elle
            # commence au bord gauche du premier et finit au bord droit du
            # troisieme, si bien que la coupure entre deux cartes tombe sur la
            # coupure entre deux mois. Elle etait plus courte d'une gouttiere prise
            # entierement a droite: Q1 s'arretait avant la fin de mars, et sa bande
            # ne se superposait a celle des mois nulle part. Le trait de la carte
            # suffit a separer deux trimestres, comme il separe deux mois dans la
            # bande du dessous.
            x = qx(i)
            qc = rrect(s, Inches(x), Inches(QY), Inches(QIW), Inches(QH),
                       rgb("#E8F0FE"), line=B["line"], radius=0.08)
            planned = bool(qd.get("items"))
            # « rien de prevu » seulement si le trimestre est vraiment vide: une
            # boite posee a la date d'un engagement de ce trimestre peut porter des
            # jalons comptes dans un autre, et la mention la contredisait.
            occupied = any(g["month"] // 3 == i for g in groups)
            empty_lbl = ("-" if occupied else
                         rt(lang, "q_na") if qd.get("na") else rt(lang, "q_nothing"))
            place(qc, [(f'Q{q}    {_pct(pct, lang)}' if planned and qprog else f'Q{q}' if planned
                        else f'Q{q}    {empty_lbl}',
                        Q_FS, B["navy"] if planned else B["muted"], True, PP_ALIGN.LEFT, 0)],
                  anchor=MSO_ANCHOR.TOP, ml=0.08, mt=Q_PAD, mr=0.08)
            if planned and qprog:  # nothing planned: no empty bar that reads as 0 % delivered
                pbar(s, Inches(x + 0.08), Inches(QY + Q_BAR_Y), Inches(QIW - 0.16), pct, B["accent"])

        # Les mois, qui donnent la resolution de l'axe, juste sous les trimestres:
        # un trimestre et ses trois mois se lisent ensemble, et rien ne doit
        # s'inserer entre les deux. Un mois sur deux est legerement plus fonce,
        # pour que l'oeil compte les colonnes sans avoir a lire les noms.
        for i in range(4):
            rect(s, Inches(qx(i)), Inches(BAND_Y), Inches(QIW), Inches(BAND_H), rgb("#EEF2F7"))
        for i, m in enumerate(months):
            # Le mois du milieu de chaque bloc est legerement plus fonce: l'oeil
            # compte les trois colonnes d'un trimestre sans avoir a lire les noms.
            if i % 3 == 1:
                rect(s, Inches(mx0(i)), Inches(BAND_Y), Inches(MIW), Inches(BAND_H),
                     rgb("#E3E9F2"))
            textbox(s, Inches(mx0(i)), Inches(BAND_Y + 0.035), Inches(MIW), Inches(0.20),
                    m, 11, color=B["ink"], align=PP_ALIGN.CENTER)
        rect(s, Inches(LBL_X), Inches(SEP_Y), Inches(AX1 - LBL_X), Inches(0.012), B["line"])

        # ----- les engagements, chacun dans sa case de mois --------------------
        #
        # Un engagement tient dans la largeur d'un mois, pas plus: son titre passe
        # a la ligne. Etale a cote de son etoile, il courait sur trois ou quatre
        # mois et on ne savait plus a quelle colonne il repondait. Deux engagements
        # du meme mois se suivent dans la meme colonne, l'un sous l'autre.
        # La case d'un engagement laisse un couloir libre a ses deux bords: c'est
        # par la que passent les traits des boites, en ligne droite, sans jamais
        # toucher un titre.
        # Dans un cadre etroit (une mise en page libre du Studio), une case de mois
        # ne tient plus un mot: les titres d'engagement prennent alors la largeur
        # de leur trimestre, ranges par mois, et les boites disent leur mois au lieu
        # d'y etre reliees par un trait qui traverserait ces titres.
        narrow = (not std) and MIW < 0.75
        CELL_W = (QIW - 0.14) if narrow else MIW - 0.14
        # Une ligne de texte fait 1,2 fois le corps, soit fs/72*1,2 pouce. Sous-
        # estimee, elle laissait le titre d'un engagement mordre sur la gouttiere.

        otd_bottom = SEP_Y + 0.04

        # ----- les boites de jalons -------------------------------------------
        #
        # Une boite par initiative et par trimestre, titree par son tag, ses
        # jalons l'un sous l'autre. Les boites sont
        # rangees **dans l'ordre des dates**, cote a cote sur une seule rangee:
        # leurs traits ne peuvent donc pas se croiser, et aucun ne remonte plus
        # haut que la gouttiere.
        BOX_TOP = otd_bottom + GUTTER

        def longest_word(g) -> int:
            """Le mot le plus long d'une boite, titre compris.

            Quand une colonne est plus etroite que ce mot, PowerPoint le coupe en
            deux (« environnement / s historiques »), ce qui se lit mal et se voit
            de loin. On prefere descendre d'un demi-point de corps.
            """
            words = (g["title"] or "").split()
            for it in g["items"]:
                words += it["title"].split()
            return max((len(w) for w in words), default=1)

        def lay_boxes(fs: float, count: int, *, whole_words: bool = True, tight: bool = False,
                      pick=None):
            """Range les boites dans leur trimestre et rend leur geometrie.

            Une boite **ne sort jamais du trimestre de sa date**: elle peut
            commencer un mois plus tot pour tenir dans les trois colonnes, mais
            elle n'en deborde pas. Une boite a cheval sur deux trimestres se lisait
            sous le mauvais, et une boite de decembre n'avait nulle part ou
            s'etendre.

            Dans un trimestre, les boites **s'empilent d'abord sur une seule
            colonne**, et on n'en ouvre une deuxieme, puis une troisieme, que
            lorsque la pile ne tient plus dans la hauteur. La frise a de la hauteur
            et peu de largeur: une boite large porte un texte plus gros et ne coupe
            pas ses mots, la ou deux boites cote a cote dans un trimestre font six
            centimetres chacune et cassent un titre tous les dix caracteres.

            Seule la premiere de chaque pile recoit son trait: un trait vers une
            boite du bas traverserait celle du haut. Les suivantes portent leur
            mois devant leur titre, ce qui dit la meme chose sans rien croiser.
            """
            shown = groups[:count] if pick is None else pick
            title_h = _fs(fs + 1) * 0.0170
            line_h = _fs(fs) * 0.0170
            by_quarter: dict[int, list] = {}
            for g in shown:
                by_quarter.setdefault(g["month"] // 3, []).append(g)

            def lay_quarter(quarter, boxes, lanes, tight=False):
                """Les boites d'un trimestre sur ce nombre de colonnes, ou None."""
                width = (QIW - (lanes - 1) * BOX_GAP) / lanes
                cpl = max(8, int((width - TICK - 0.20) / (0.0071 * _fs(fs))))
                tcpl = max(8, int((width - 0.14) / ((0.0071 if std else 0.0080) * _fs(fs + 1))))
                # Une ligne de moins de 14 caracteres (16 serree) coupait les
                # jalons a quatre lettres (« Durciss… ») ou empilait un mot par
                # ligne: mieux vaut une colonne de moins, ou la boite comptee dans
                # la note « non affiches ».
                if cpl < (16 if tight else 14):
                    return None
                bottoms = [BOX_TOP] * lanes
                out = []
                for rank, g in enumerate(boxes):
                    lane = rank % lanes
                    first = rank < lanes and not narrow   # la tete de pile porte le trait
                    title = g["title"] or ""
                    if not first:
                        when = months[g["month"]] if g.get("dated") else f'Q{(g["month"] - 1) // 3 + 1}'
                        title = f'{when}{_sep(lang)}{title}' if title else when
                    h = 0.08
                    # Serre: une ligne par titre et par jalon, coupee avec « … ».
                    # C'est le dernier recours avant de retirer une boite.
                    tlines = (1 if tight else wrap_lines(title, tcpl)) if title else 0
                    if title:
                        h += tlines * title_h + 0.04
                    rows = []
                    for it in g["items"]:
                        label = ((_GEAR if it.get("nature") == "tech" else "") + it["title"]
                                 + (f' ({it["stage"]})' if it.get("stage") else "")
                                 + (_LATE_MARK[_lang(lang)] if _is_late(it) else ""))
                        n = 1 if tight else wrap_lines(label, cpl)
                        rows.append((it, label, n))
                        h += n * line_h + (0.03 if tight else 0.05)
                    y = bottoms[lane]
                    if y + h > BOX_BOTTOM:
                        return None
                    if whole_words and not tight and cpl < longest_word(g):
                        return None
                    bottoms[lane] = y + h + BOX_GAP
                    out.append({**g, "title": title, "linked": first,
                                "x": qx(quarter) + lane * (width + BOX_GAP),
                                "y": y, "w": width, "h": h, "rows": rows, "fs": fs,
                                "line_h": line_h, "title_h": title_h, "cpl": cpl,
                                "tcpl": tcpl, "tlines": tlines, "tight": tight})
                return out

            laid = []
            for quarter, boxes in by_quarter.items():
                placed = None
                # Un trimestre ne se serre que s'il le faut: les autres gardent
                # leurs titres entiers sur plusieurs lignes.
                for q_tight in ((False, True) if tight else (False,)):
                    for lanes in range(1, min(3, len(boxes)) + 1):
                        placed = lay_quarter(quarter, boxes, lanes, q_tight)
                        if placed is not None:
                            break
                    if placed is not None:
                        break
                if placed is None:
                    return None
                laid.extend(placed)
            return laid

        # Du plus lisible au plus dense: on reduit le texte avant de renoncer a une
        # boite. Ce qui ne tient toujours pas est compte en clair plutot que tu.
        # Avec la slide de detail, ce qui ne tient pas y part en entier: la frise
        # garde un corps lisible (8, soit un peu plus de 9 points une fois mis a
        # l'echelle) et ne passe jamais en mode serre, une ligne coupee par jalon.
        detail_on = bool(sparam(sec, "detail_slides", True))
        modes = (((True, False), (False, False)) if detail_on
                 else ((True, False), (False, False), (False, True)))
        laid = None
        if detail_on and groups:
            # Chaque trimestre garde ce qu'il peut tenir: retirer les dernieres
            # boites de l'annee videait le second semestre pour un premier
            # trimestre charge. Le plus grand corps qui montre le plus de boites.
            by_q: dict[int, list] = {}
            for g in groups:
                by_q.setdefault(g["month"] // 3, []).append(g)
            best = None
            for whole_words in (True, False):
                for fs in (11.5, 11, 10.5, 10, 9.5, 9, 8.5, 8):
                    pick = []
                    for boxes in by_q.values():
                        for k in range(len(boxes), 0, -1):
                            if lay_boxes(fs, 0, whole_words=whole_words, pick=boxes[:k]) is not None:
                                pick += boxes[:k]
                                break
                    if best is None or len(pick) > len(best[1]):
                        best = (fs, pick, whole_words)
                    if len(pick) == len(groups):
                        break
                if len(best[1]) == len(groups):
                    break
            fs, pick, whole_words = best
            laid = lay_boxes(fs, 0, whole_words=whole_words, pick=pick) if pick else []
        for count in range(len(groups), 0, -1):
            if detail_on:
                break
            for whole_words, tight in modes:
                # Le plus grand corps qui tienne quand la slide est aeree, et on
                # descend jusqu'au plus petit qui se lise encore plutot que de
                # renoncer a une boite: un jalon ecrit petit se lit encore, un
                # jalon absent ne dit plus rien. L'echelle est donnee avant
                # FONT_SCALE, qui la releve d'un cran et demi.
                # Serre, un grand corps couperait chaque titre apres dix lettres:
                # on reste au plus petit corps lisible, qui en garde le plus.
                sizes = (8, 7.5, 7) if tight else (11.5, 11, 10.5, 10, 9.5, 9, 8.5, 8, 7.5, 7)
                if detail_on:
                    sizes = tuple(f for f in sizes if f >= 8)
                for fs in sizes:
                    laid = lay_boxes(fs, count, whole_words=whole_words, tight=tight)
                    if laid is not None:
                        break
                if laid is not None:
                    break
            if laid is not None:
                break
        laid = laid or []
        shown_ids = {id(g) for g in (pick if detail_on and groups else groups[:len(laid)])}
        dropped = [g for g in groups if id(g) not in shown_ids]
        overflow["groups"] = list(dropped) if detail_on else []

        # Les traits d'abord, les boites par-dessus: un trait s'arrete ainsi net au
        # bord de la boite, sans depasser a l'interieur.
        def segment(x1, y1, x2, y2, *, arrow=False):
            if abs(x1 - x2) < 0.004 and abs(y1 - y2) < 0.004:
                return
            link = s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1),
                                          Inches(x2), Inches(y2))
            # Le meme ton et le meme pointille que la boite: le trait fait partie
            # du meme dessin, il ne doit pas se voir davantage qu'elle. Et sans
            # ombre: PowerPoint en pose une par defaut, qui doublait le trait d'un
            # halo gris et le rendait plus lourd que l'encadre.
            link.line.color.rgb = B["line"]
            link.line.width = Pt(0.75)
            link.line.dash_style = MSO_LINE_DASH_STYLE.DASH
            link.shadow.inherit = False
            if arrow:
                # python-pptx n'expose pas les pointes de fleche, d'ou l'element
                # pose a la main, en dernier comme le schema l'impose.
                el = link.line._get_or_add_ln()
                el.append(el.makeelement(qn("a:tailEnd"),
                                         {"type": "triangle", "w": "sm", "len": "sm"}))

        # Le trait remonte **jusqu'au mois**, tout droit, par le couloir libre qui
        # longe le bord de la case: il ne croise donc aucun titre d'engagement.
        # Quand une boite a du se decaler d'une colonne, le coude tient dans les
        # quelques millimetres juste au-dessus d'elle.
        for g in laid:
            if not g["linked"]:
                continue
            # Le trait reste sur le mois de la date; la boite, elle, peut avoir
            # recule d'un mois pour tenir dans son trimestre. Le coude tient alors
            # dans les quelques millimetres juste au-dessus d'elle.
            mx = mx0(g["month"]) + 0.03
            bx = min(max(mx, g["x"] + 0.06), g["x"] + g["w"] - 0.06)
            segment(mx, SEP_Y, mx, BOX_TOP - 0.07)
            segment(mx, BOX_TOP - 0.07, bx, BOX_TOP - 0.07)
            segment(bx, BOX_TOP - 0.07, bx, BOX_TOP, arrow=True)
            dot = s.shapes.add_shape(MSO_SHAPE.OVAL, Inches(mx - 0.035), Inches(SEP_Y - 0.035),
                                     Inches(0.07), Inches(0.07))
            dot.fill.solid(); dot.fill.fore_color.rgb = B["line"]
            dot.line.fill.background(); dot.shadow.inherit = False

        for g in laid:
            late = g.get("status") == "late"
            box = rrect(s, Inches(g["x"]), Inches(g["y"]), Inches(g["w"]), Inches(g["h"]),
                        B["white"], line=B["red"] if late else B["line"], radius=0.05)
            if late:  # late: a solid red frame, readable in a printed deck too
                box.line.width = Pt(1.5)
            else:
                box.line.dash_style = MSO_LINE_DASH_STYLE.DASH
            cy = g["y"] + 0.04
            if g["title"]:
                ink = B["red"] if late else B["navy"]
                lines = g["tlines"] or 1
                marker_label(g["x"] + 0.07, cy, g["w"] - 0.14, lines * g["title_h"],
                             [(_wrap_fit(g["title"], g["tcpl"], lines), ink, True)],
                             g["fs"] + 1,
                             anchor=MSO_ANCHOR.TOP)
                cy += lines * g["title_h"] + 0.04
            for it, label, n in g["rows"]:
                stage = it.get("stage")
                if g["tight"] and stage and len(it["title"]) + len(stage) + 3 > g["cpl"]:
                    # Une ligne serree: la phase part avant le titre. « Mise… (GA) »
                    # ne disait plus quel jalon; « Mise en production » le dit.
                    stage = None
                h = n * g["line_h"]
                # La coche est a droite: la colonne de gauche est celle des titres,
                # et un oeil qui descend une liste lit des titres alignes, pas des
                # titres decales de la largeur d'une pastille.
                status_tick(g["x"] + g["w"] - 0.07 - TICK, cy + h / 2 - TICK / 2,
                            it["status"])
                marks = _mark_len(it, _lang(lang))
                runs = [(_wrap_fit(it["title"], g["cpl"], n, reserve=(len(stage) + 3 if stage else 0) + marks),
                         B["ink"], False)]
                if it.get("nature") == "tech":
                    runs.insert(0, (_GEAR, rgb(_GEAR_RGB), False))
                if stage:
                    runs.append((f' ({stage})', B["muted"], False))
                if _is_late(it):
                    runs.append((_LATE_MARK[_lang(lang)], rgb(_RAG_BRAND["red"]), False))
                marker_label(g["x"] + 0.07, cy, g["w"] - 0.19 - TICK, h,
                             runs, g["fs"], anchor=MSO_ANCHOR.TOP)
                cy += h + (0.03 if g["tight"] else 0.05)

        # Ce qui n'a pas trouve de place est dit, pas tu: une boite absente d'un
        # export se lit comme des jalons qui n'existent pas.
        notes = []
        if dropped:
            # Not shown for lack of room: said as such, not mixed with the undated.
            # With the detail slide, the note says where they went.
            head = (_pt(lang, "tl_dropped_next", n=len(dropped)) if detail_on
                    else rt(lang, "tl_dropped", n=len(dropped)))
            notes.append(f'{head}{_sep(lang)}'
                         + ", ".join(g["title"] or rt(lang, "h_jalons") for g in dropped))
        if not groups:
            # Au milieu de la frise vide, et non sur le bord arrondi de la carte.
            textbox(s, Inches(LBL_X), Inches((SEP_Y + BOX_BOTTOM) / 2 - 0.15), Inches(AX1 - LBL_X),
                    Inches(0.3), rt(lang, "tl_empty"), 12, color=B["muted"], align=PP_ALIGN.CENTER)

        for k, note in enumerate(notes[:2] if notes_on else []):
            textbox(s, Inches(LBL_X), Inches(BOX_BOTTOM + 0.01 + k * 0.2), Inches(AX1 - LBL_X),
                    Inches(0.2), _cut(note, 150), 10, color=B["muted"])


    # ----- bas de slide: messages cles, indicateurs et budget -----
    #
    # Les cartes valent une ligne de titre et trois lignes de texte, et c'est la
    # hauteur qu'on leur donne. Elles etaient plus courtes que leur contenu: la
    # derniere ligne du budget, « Prevision », sortait par le bas et se lisait a
    # moitie. La hauteur vient de la frise, qui en a de reste.
    def list_card(s, x, y2, w, h, title, lines, empty, extra=None, fs=10):
        sh = rrect(s, x, y2, w, h, B["white"], line=B["line"], radius=0.05)
        paras = [(title, 12, B["navy"], True, PP_ALIGN.LEFT, 2)]
        if lines:
            paras += [(txt, fs, color, bold, PP_ALIGN.LEFT, 0) for (txt, color, bold) in lines]
        else:
            paras.append((empty, 10, B["muted"], False, PP_ALIGN.LEFT, 0))
        place(sh, paras, anchor=MSO_ANCHOR.TOP, ml=0.16, mt=0.06, mr=0.16, mb=0.04)
        if extra:
            # Le reste se compte a cote du titre, ou il ne prend pas de ligne.
            r_ = sh.text_frame.paragraphs[0].add_run()
            r_.text = f'   {extra}'
            r_.font.size = Pt(_fs(10)); r_.font.color.rgb = B["muted"]

    def squad_key_messages(s, r, X, Y=6.10, W=8.02, H=0.96, sec=None):
        """Jusqu'a quatre messages (le maximum qu'une squad peut saisir), un par
        ligne. Au-dela de deux, la police descend pour que les quatre tiennent dans
        la carte, qui garde sa hauteur: une ligne de plus passait sur la legende de
        la frise au lieu de rester dans son encadre."""
        det = r.get("detail") or {}
        kms = det.get("key_messages") or []
        # The most serious first (risk, alert, success).
        kms = sorted(kms, key=lambda x: {"risk": 0, "alert": 1}.get(x.get("kind"), 2))
        limit = min(KM_MAX, int(bparam(sec, "key_messages", "max", KM_MAX) or KM_MAX))
        shown = kms[:limit]
        km_fs = 10 if len(shown) <= 2 else 8
        detail_on = bool(sparam(sec, "detail_slides", True))
        more = (_pt(lang, "km_more_next" if detail_on else "km_more", n=len(kms) - limit)
                if len(kms) > limit else None)
        km_rag = {"success": "green", "alert": "amber", "risk": "red"}
        # Un message, une ligne; un message seul peut en prendre deux.
        cpl = int((W - 0.34) / ((0.0078 if km_fs >= 10 else 0.0066) * _fs(km_fs)))
        per = cpl * 2 if len(shown) == 1 else cpl
        full = [f'{rt(lang, "km_" + m["kind"])}{_sep(lang)}{m["text"]}' for m in shown]
        lines = [(_cut(txt, per), rgb(_RAG_BRAND[km_rag.get(m["kind"], "grey")]), False)
                 for txt, m in zip(full, shown)]
        # Des messages en trop: la slide de detail les reprend tous, en entier. Un
        # message seulement coupe n'en ouvre pas une a lui seul (un deck hebdo en
        # aurait une par squad), mais y figure en entier quand elle existe.
        overflow["kms"] = kms if detail_on and len(kms) > limit else []
        overflow["km_cut"] = detail_on and any(_cut(txt, per) != txt for txt in full)
        list_card(s, Inches(X), Inches(Y), Inches(W), Inches(H),
                  rt(lang, "h_key_messages"), lines, rt(lang, "no_key_message"),
                  extra=more, fs=km_fs)

    def squad_kpis(s, r, X, Y=6.10, W=3.23, H=0.96, sec=None):
        """Les indicateurs de la squad: deux, le reste compte. Le gras est plus large:
        mesure sur sa largeur. La valeur n'est jamais coupee, le nom l'est."""
        kpis = (r.get("detail") or {}).get("kpis") or []
        k_cpl = int((W - 0.34) / (0.0068 * _fs(10)))
        kpi_rag = {"on_target": "green", "under_pressure": "amber", "missed": "red"}
        from .report import _kpi_value

        def kline(k):
            val = _kpi_value(k, lang)
            sep = _sep(lang)
            name = _cut(k["name"], max(4, k_cpl - len(val) - len(sep)))
            return (f"{name}{sep}{val}", rgb(_RAG_BRAND[kpi_rag.get(k["trend"], "grey")]), True)
        k_lines = [kline(k) for k in kpis[:2]]
        list_card(s, Inches(X), Inches(Y), Inches(W), Inches(H), rt(lang, "h_kpis"), k_lines, "",
                  extra=(f"+{len(kpis) - 2}" if len(kpis) > 2 else None))

    def squad_budget(s, r, X=8.61, Y=6.10, W=4.32, H=0.96, sec=None):
        """Le budget: le total dans le titre, le consomme, la prevision, le commentaire."""
        det = r.get("detail") or {}
        bsh = rrect(s, Inches(X), Inches(Y), Inches(W), Inches(H),
                    B["white"], line=B["line"], radius=0.05)
        bud = det.get("budget")
        btf = bsh.text_frame
        f = lambda v: fmt_money(v, lang)

        def bline(label, val, *, muted=False, italic=False):
            p = btf.add_paragraph(); p.space_after = Pt(0)
            if label:
                r1 = p.add_run(); r1.text = f'{label}{_sep(lang)}'
                r1.font.size = Pt(_fs(10)); r1.font.color.rgb = B["muted"]
            r2 = p.add_run(); r2.text = val
            r2.font.size = Pt(_fs(10)); r2.font.bold = not muted
            r2.font.italic = italic
            r2.font.color.rgb = B["muted"] if muted else B["ink"]

        # Le total monte dans le titre: la ligne liberee porte le commentaire,
        # qui n'etait jamais rendu (« Arbitrage Q3 en attente »).
        has_amounts = bud is not None and bud.get("total") is not None
        title = rt(lang, "h_budget") + (f'{_sep(lang)}{f(bud["total"])}' if has_amounts else "")
        place(bsh, [(title, 12, B["navy"], True, PP_ALIGN.LEFT, 2)],
              anchor=MSO_ANCHOR.TOP, ml=0.16, mt=0.06, mr=0.16, mb=0.04)
        if bud is None:
            # Absent parce que la squad ne suit pas de budget, ou parce que ce
            # document n'en montre pas (envoi a une liste): « non renseigne »
            # laissait croire a un oubli de la squad.
            bline(None, _pt(lang, "budget_off" if det.get("budget_enabled") is False else "budget_none"),
                  muted=True)
        elif not has_amounts:
            bline(None, _pt(lang, "budget_empty"), muted=True)
        else:
            bline(rt(lang, "b_spent"), f(bud["spent"]) +
                  (f' ({_pct(bud["spent_pct"], lang)})' if bud.get("spent_pct") is not None else ""))
            bline(rt(lang, "b_forecast"), f(bud["forecast"]) +
                  (f' ({_pct(bud["forecast_pct"], lang)})' if bud.get("forecast_pct") is not None else ""))
            if bud.get("comment"):
                bline(None, _cut(bud["comment"], int((W - 0.34) / (0.0078 * _fs(10)))),
                      muted=True, italic=True)
            # Pas de pastille sans montant a comparer: « Sur les rails » en vert
            # au-dessus de trois tirets affirmait ce que rien ne mesurait.
            if bud.get("spent") is not None or bud.get("forecast") is not None:
                st_color = {"on_track": "green", "at_risk": "amber", "over": "red"}[bud["status"]]
                st_lbl = rt(lang, {"on_track": "b_on_track", "at_risk": "b_at_risk",
                                   "over": "b_over"}[bud["status"]])
                cw = Inches(0.26 + 0.082 * pptxtpl.font_scale() * len(st_lbl))
                chip(s, Emu(int(Inches(X)) + int(Inches(W)) - int(cw) - int(Inches(0.14))),
                     Inches(6.16) if Y == 6.10 else Inches(Y + 0.06), st_lbl, rgb(_RAG_BRAND[st_color]))

    def squad_bottom(s, r, sec=None):
        """La rangee du bas: messages cles, indicateurs (s'il y en a) et budget, dans
        cet ordre; une carte retiree par le modele laisse sa largeur aux autres."""
        det = r.get("detail") or {}
        on = [b for b in ("key_messages", "kpis", "budget") if block_on(sec, b)]
        if "kpis" in on and not det.get("kpis"):
            on.remove("kpis")
        if not on:
            return
        if on == ["key_messages", "kpis", "budget"]:
            km_w = 4.6
            kx, kw = 0.4 + km_w + 0.19, 8.02 - km_w - 0.19
            squad_kpis(s, r, kx, 6.10, kw, 0.96, sec)
            squad_key_messages(s, r, 0.4, 6.10, km_w, 0.96, sec)
            squad_budget(s, r, 8.61, 6.10, 4.32, 0.96, sec)
            return
        if on == ["key_messages", "budget"]:
            squad_key_messages(s, r, 0.4, 6.10, 8.02, 0.96, sec)
            squad_budget(s, r, 8.61, 6.10, 4.32, 0.96, sec)
            return
        fixed = {"kpis": 3.23, "budget": 4.32}
        gap, total = 0.19, 12.53
        flex = on[0] if on[0] == "key_messages" else (on[0] if len(on) == 1 else None)
        if flex is None:
            flex = "kpis" if "kpis" in on else on[0]
        widths = {b: fixed.get(b, 0.0) for b in on}
        widths[flex] = total - gap * (len(on) - 1) - sum(w for b, w in widths.items() if b != flex)
        x = 0.4
        draw = {"key_messages": squad_key_messages, "kpis": squad_kpis, "budget": squad_budget}
        for b in on:
            draw[b](s, r, x, 6.10, widths[b], 0.96, sec)
            x += widths[b] + gap

    def squad_legend_row(s, legend=True, stamp_on=True):
        """La legende: les deux phases, et la date."""
        # Elle se lit une fois et sert pour toute la frise, donc elle tient sur une
        # ligne discrete plutot que de repeter dans chaque boite ce qu'une couleur
        # et deux lettres suffisent a dire. Le corps 7 etait illisible et la largeur
        # estimee d'un caractere trop courte: le libelle revenait a la ligne et sa
        # deuxieme ligne tombait hors de la slide. On estime large, et on interdit le
        # retour a la ligne plutot que d'esperer que la police du modele soit etroite.
        LEG_Y = 7.14                   # sous les cartes, avec une marge au bord bas
        stage_legs = [f'{c.upper()} {rt(lang, "stage_" + c)}' for c in ("ea", "ga")]
        # Chaque slide porte sa date (et sa version quand elle rejoue le passe):
        # une slide sortie du deck et collee ailleurs doit encore dire de quand
        # elle date.
        stamp = _pt(lang, "gen_on", d=gen_str)
        if data.get("as_of"):
            stamp = (f'{_pt(lang, "as_of", d=fmt_date(data["as_of"], lang))}, '
                     f'{stamp[0].lower()}{stamp[1:]}')

        def leg_row(cw):
            """La largeur de la rangee entiere a cette largeur de caractere."""
            return (sum(0.22 + cw * len(t) for t in stage_legs)
                    + 0.3 + 0.075 * _fs(9) / 10 * len(stamp))

        # La rangee tient sur une ligne et ne sort pas de la slide: son corps suit le
        # facteur commun tant qu'elle rentre, et redescend sinon.
        LEG_W = prs.slide_width / 914400.0 - 0.8
        for LEG_FS in (10, 9.5, 9, 8.5, 8, 7.5, 7):
            LEG_CW = 0.088 * _fs(LEG_FS) / 10   # largeur d'un caractere a ce corps, majoree
            if leg_row(LEG_CW) <= LEG_W:
                break
        lx = 0.4
        if legend:
            # EA et GA sont dans les boites: deux lettres qui ne veulent rien dire pour
            # qui decouvre le document, et tout pour qui sait, d'ou la legende.
            for leg in stage_legs:
                textbox(s, Inches(lx), Inches(LEG_Y), Inches(LEG_CW * len(leg) + 0.06),
                        Inches(0.19), leg, LEG_FS, color=B["muted"], wrap=False)
                lx += 0.22 + LEG_CW * len(leg)
        if stamp_on:
            textbox(s, Inches(lx), Inches(LEG_Y), Inches(12.93 - lx), Inches(0.19), stamp, 9,
                    bold=bool(data.get("as_of")), color=B["orange"] if data.get("as_of") else B["muted"],
                    align=PP_ALIGN.RIGHT, wrap=False)

    def squad_status_legend(s, right=12.75, ty=1.08):
        """Les etats d'un jalon, dessines comme dans les boites (coche, point, anneau)
        et le cadre rouge d'un engagement en retard, sur la ligne du titre de la
        frise: des carres de couleur n'expliquaient ni la coche, ni le point, ni le
        cadre plein."""
        tick_legs = [("done", _status_label("done", lang)), ("not_started", _status_label("not_started", lang)),
                     ("on_track", _status_label("on_track", lang)),
                     ("at_risk", _status_label("at_risk", lang)), ("blocked", _status_label("blocked", lang))]
        late_leg = _pt(lang, "late_frame")
        TL_CW = 0.088 * _fs(9) / 10
        width = sum(TICK + 0.10 + TL_CW * len(t) + 0.22 for _, t in tick_legs) + 0.36 + TL_CW * len(late_leg)
        tx = right - width
        for st, leg in tick_legs:
            _tick(s, tx, ty + 0.02, st)
            textbox(s, Inches(tx + TICK + 0.08), Inches(ty), Inches(TL_CW * len(leg) + 0.06),
                    Inches(0.19), leg, 9, color=B["muted"], wrap=False)
            tx += TICK + 0.10 + TL_CW * len(leg) + 0.22
        fr_ = rrect(s, Inches(tx), Inches(ty + 0.01), Inches(0.26), Inches(0.16), B["white"],
                    line=B["red"], radius=0.1)
        fr_.line.width = Pt(1.5)
        textbox(s, Inches(tx + 0.32), Inches(ty), Inches(TL_CW * len(late_leg) + 0.06),
                Inches(0.19), late_leg, 9, color=B["muted"], wrap=False)

    def squad_slide(r, sec=None):
        """Une slide par squad: l'en-tete et le moral, la frise de l'annee, la rangee
        des messages, indicateurs et budget, et la legende. Chaque partie est un bloc
        que le modele peut retirer; la frise prend alors la place liberee."""
        overflow["groups"], overflow["kms"], overflow["km_cut"] = [], [], False
        s = new_slide()
        rect(s, Inches(0), Inches(0), prs.slide_width, prs.slide_height,
             rgb(pptxtpl.color("background", "#F5F7FA")))
        hdr_on, mood_on = block_on(sec, "header"), block_on(sec, "mood")
        bottom_on = any(block_on(sec, b) for b in ("key_messages", "kpis", "budget"))
        TY, TH = 0.96, 5.08
        if not hdr_on and not mood_on:
            TY, TH = 0.14, TH + 0.82
        if not bottom_on:
            TH += 1.02
        # ----- entete: la squad, son responsable, et le moral a droite -----
        # Tout le haut de la slide remonte: la marge au-dessus de l'entete etait
        # plus large que tout le reste, et la legende, faute de place, finissait
        # collee au bord bas de la slide.
        if hdr_on:
            squad_header(s, r, 0.4, 0.14, 10.72 if mood_on else 12.53, 0.74, sec)
        # Le moral: trois niveaux, et la date qui les date.
        if mood_on:
            squad_mood(s, r, 11.20, 0.14, sec)
        tl_on = block_on(sec, "timeline")
        if tl_on:
            squad_timeline(s, r, 0.4, TY, 12.53, TH, sec)
        squad_bottom(s, r, sec)
        legend_on, stamp_on = block_on(sec, "legend"), block_on(sec, "stamp")
        if legend_on or stamp_on:
            squad_legend_row(s, legend_on, stamp_on)
        if tl_on and block_on(sec, "status_legend"):
            if (TY, TH) == (0.96, 5.08):
                squad_status_legend(s)
            else:
                squad_status_legend(s, 0.4 + 12.53 - 0.18, TY + 0.12)
        if sparam(sec, "detail_slides", True) and (overflow["groups"] or overflow["kms"]):
            if not overflow["kms"] and overflow.get("km_cut"):
                overflow["kms"] = ((r.get("detail") or {}).get("key_messages") or [])
                overflow["kms"] = sorted(overflow["kms"], key=lambda x: {"risk": 0, "alert": 1}.get(x.get("kind"), 2))
            squad_detail_slides(r)

    # Ce que la slide d'une squad n'a pas pu montrer: les boites de jalons sans
    # place sur la frise, et les messages en trop ou coupes. Une squad peut saisir
    # autant qu'elle veut; la slide garde son dessin et un corps lisible, et le
    # reste part ici, en tableau, sur autant de slides qu'il faut.
    overflow = {"groups": [], "kms": [], "km_cut": False}

    def squad_detail_slides(r):
        months = _MONTHS[_lang(lang)]
        W = 12.53
        cols = (1.2, 3.7, 6.13, 1.5)       # quand, engagement, jalon, statut
        LINE = _fs(10) * 0.0170
        CW = 0.0071 * _fs(10)              # largeur d'un caractere a ce corps
        TOP, BOTTOM = 1.12, 7.15

        def lines_in(text, width):
            return wrap_lines(text or " ", max(8, int((width - 0.12) / CW)))

        # Les lignes du tableau: (genre, cellules, hauteur). Un titre de partie
        # occupe toute la largeur; un message aussi, apres sa colonne de type.
        rows = []
        if overflow["groups"]:
            rows.append(("part", [_pt(lang, "detail_milestones")], LINE + 0.12))
            rows.append(("head", [_pt(lang, k) for k in ("h_when", "h_commitment", "h_milestone", "h_status")],
                         LINE + 0.1))
            for g in overflow["groups"]:
                when = months[g["month"]] if g.get("dated") else f'Q{g["items"][0]["quarter"]}'
                for i, it in enumerate(g["items"]):
                    label = it["title"] + (f' ({it["stage"]})' if it.get("stage") else "")
                    # La date et l'engagement sur la premiere ligne du groupe seulement:
                    # repetes, ils noyaient les jalons.
                    head = (when, g["title"] or rt(lang, "h_jalons")) if i == 0 else ("", "")
                    cells = [*head, label, _status_label(it["status"], lang)]
                    n = max(lines_in(c, w) for c, w in zip(cells, cols))
                    rows.append(("milestone", cells + [it["status"], g.get("status") == "late",
                                                       (when, g["title"] or rt(lang, "h_jalons"))],
                                 n * LINE + 0.1))
        if overflow["kms"]:
            rows.append(("part", [_pt(lang, "detail_messages")], LINE + 0.12))
            for m in overflow["kms"]:
                n = lines_in(m["text"], W - cols[0])
                rows.append(("message", [rt(lang, "km_" + m["kind"]), m["text"], m["kind"]], n * LINE + 0.1))

        # Decoupees en pages: une partie ne commence pas en bas d'une slide, et une
        # page de suite reprend l'en-tete de ce qu'elle continue, avec l'engagement
        # du premier jalon: seul en haut de page, il ne dirait plus a quoi il sert.
        head_row = next((row for row in rows if row[0] == "head"), None)
        msg_cont = ("part", [f'{_pt(lang, "detail_messages")} ({_pt(lang, "continued")})'], LINE + 0.12)
        pages, cur, h = [], [], 0.0
        for i, row in enumerate(rows):
            need = row[2] + (rows[i + 1][2] if row[0] in ("part", "head") and i + 1 < len(rows) else 0)
            if cur and h + need > BOTTOM - TOP:
                pages.append(cur); cur, h = [], 0.0
                if row[0] == "milestone":
                    cur.append(head_row); h += head_row[2]
                    row = (row[0], [*row[1][-1], *row[1][2:]], row[2])
                elif row[0] == "message":
                    cur.append(msg_cont); h += msg_cont[2]
            cur.append(row); h += row[2]
        if cur:
            pages.append(cur)

        km_rag = {"success": "green", "alert": "amber", "risk": "red"}
        st_rag = {"done": "green", "at_risk": "amber", "blocked": "red"}
        for k, page in enumerate(pages):
            s = new_slide()
            band = rect(s, Inches(0), Inches(0), prs.slide_width, Inches(0.86), B["navy"])
            title = _pt(lang, "detail_title", squad=r.get("name") or "")
            if k:
                title += f' ({_pt(lang, "continued")})'
            place(band, [(title, 22, B["white"], True, PP_ALIGN.LEFT, 0)],
                  anchor=MSO_ANCHOR.MIDDLE, ml=0.4, mt=0.06, mr=0.4)
            tbl = s.shapes.add_table(len(page), len(cols), Inches(0.4), Inches(TOP), Inches(W),
                                     Inches(sum(row[2] for row in page))).table
            for ci, w in enumerate(cols):
                tbl.columns[ci].width = Inches(w)
            for ri, (kind, cells, rh) in enumerate(page):
                tbl.rows[ri].height = Inches(rh)
                zebra = B["zebra"] if ri % 2 else B["white"]
                if kind == "part":
                    tbl.cell(ri, 0).merge(tbl.cell(ri, len(cols) - 1))
                    style_cell(tbl.cell(ri, 0), cells[0], 12, B["white"], bold=True, fill=B["navy"])
                elif kind == "head":
                    for ci, txt in enumerate(cells):
                        style_cell(tbl.cell(ri, ci), txt, 10, B["navy"], bold=True, fill=B["card"])
                elif kind == "milestone":
                    when, commit, label, status, code, late, _full = cells
                    style_cell(tbl.cell(ri, 0), when, 10, B["muted"], fill=zebra)
                    style_cell(tbl.cell(ri, 1), commit, 10, B["red"] if late else B["navy"], bold=True, fill=zebra)
                    style_cell(tbl.cell(ri, 2), label, 10, B["ink"], fill=zebra)
                    style_cell(tbl.cell(ri, 3), status, 10,
                               rgb(_RAG_BRAND[st_rag[code]]) if code in st_rag else B["ink"], fill=zebra)
                else:
                    label, text, code = cells
                    style_cell(tbl.cell(ri, 0), label, 10, rgb(_RAG_BRAND[km_rag.get(code, "grey")]),
                               bold=True, fill=zebra)
                    tbl.cell(ri, 1).merge(tbl.cell(ri, len(cols) - 1))
                    style_cell(tbl.cell(ri, 1), text, 10, B["ink"], fill=zebra)
                for ci in range(len(cols)):
                    c = tbl.cell(ri, ci)
                    c.margin_top = c.margin_bottom = Inches(0.04)
                    c.text_frame.word_wrap = True

    # --- Les sections. Une squad, une slide, la meme dans les deux cas: un export
    # d'une seule squad n'est que ce deck sans sa page de synthese.
    def summary_section(sec):
        if data.get("squad_scoped") and sparam(sec, "skip_when_single_squad", True):
            return
        summary_slide(sec)

    def squads_section(sec, variant=None):
        rows = select_squads(squads, sec)
        for r in rows[:_MAX_DETAIL_SLIDES]:
            if r.get("detail"):
                squad_slide(r, (variant(r) if variant else None) or sec)
        # Never silently drop squads the user explicitly selected: if the runaway
        # guard is ever hit, say how many were omitted instead of losing them, on
        # a notice slide that closes the deck (see finish).
        pending["omitted"] += max(0, len(rows) - _MAX_DETAIL_SLIDES)

    pending = {"omitted": 0}

    def finish():
        omitted = pending["omitted"]
        if omitted > 0:
            s = new_slide()
            rect(s, Inches(0), Inches(0), prs.slide_width, Inches(0.92), B["navy"])
            textbox(s, margin, Inches(3.2), prs.slide_width - margin * 2, Inches(1),
                    rt(lang, "more_squads", n=omitted), 24, bold=True,
                    color=B["navy"], align=PP_ALIGN.CENTER)

    # Les points d'attention ferment le deck hebdo, apres les squads: la synthese
    # et les slides de squad gardent leur place, et la derniere slide est celle
    # qu'on laisse a l'ecran pour la discussion.
    def attention_section(sec):
        if data.get("squad_scoped") and sparam(sec, "skip_when_single_squad", True):
            return
        if data.get("as_of") and sparam(sec, "skip_when_dated", True):
            return
        attention_slide(sec)

    return {"summary": summary_section, "squad": squads_section, "attention": attention_section,
            "finish": finish,
            "parts": {"squad_header": squad_header, "squad_mood": squad_mood,
                      "squad_timeline": squad_timeline, "squad_key_messages": squad_key_messages,
                      "squad_kpis": squad_kpis, "squad_budget": squad_budget,
                      "kpi_tiles": kpi_tiles, "squad_table": squad_table_in,
                      "attention_list": attention_column,
                      "squads": squads, "rgb": rgb, "B": B}}


# « +N » en fin de carte de roadmap: ce qui n'a pas tenu, dit en toutes lettres.
_RM_MORE = {"fr": "+{n} autres", "en": "+{n} more"}
# docs/42: a technical jalon carries a gear before its title; a jalon waiting on
# a jalon that does not hold says it after its stage, in red. The detail (which
# jalon, when) is in the dependencies deck: a roadmap cell has no room for it.
_GEAR = "\u2699 "
_GEAR_RGB = "667085"
_LATE_MARK = {"fr": " (dép. en retard)", "en": " (dep. late)"}


def _is_late(it: dict) -> bool:
    return any(w.get("late") for w in it.get("waits") or [])


def _mark_len(it: dict, lang: str) -> int:
    """Characters the nature and lateness marks add to a jalon line."""
    return (len(_GEAR) if it.get("nature") == "tech" else 0) + (len(_LATE_MARK[lang]) if _is_late(it) else 0)


def keep_natures(items: list[dict], natures: str) -> list[dict]:
    """The jalons a Studio setting "Jalons montrés" lets through (any, func, tech).
    A jalon still to qualify shows only under "any"."""
    if natures in ("func", "tech"):
        return [it for it in items if it.get("nature") == natures]
    return items
_RM_MORE_ONE = {"fr": "+1 autre", "en": "+1 more"}

# Roadmap deck palette (mirrors the reference "Global Roadmap" deck).
_RM = {
    "dark": "#304957",   # quarter headers + swimlane labels
    "sub": "#97A3AA",    # month sub-headers
    "card": "#F2F2F2",   # milestone cards
    "card_ink": "#002060",
    "muted": "#6B7280",
    "white": "#FFFFFF",
}




def render_roadmap_pptx(data: dict) -> bytes:
    """Roadmap swimlane deck (mirrors the reference layout): quarters in columns
    with month sub-headers, squads as swimlane rows, and one milestone card per
    (squad, quarter) with status-coloured bullets."""
    prs = pptxtpl.new_deck()
    roadmap_deck(prs, data)["roadmap"](None)
    return pptxtpl.save_deck(prs)


# Les couleurs de la roadmap que le theme du Studio remplace quand il en fixe.
RM_MAP = {"dark": "primary", "muted": "muted"}


def roadmap_deck(prs, data: dict) -> dict:
    """The roadmap section drawer bound to one deck, and the swimlanes as a part a
    free layout can place in any frame."""
    Presentation, Inches, Pt, Emu, RGBColor, PP_ALIGN, MSO_ANCHOR, MSO_SHAPE = _pptx_toolkit()

    def rgb(hexstr: str) -> RGBColor:
        return RGBColor.from_string(hexstr.lstrip("#").upper())

    C = {k: rgb(v) for k, v in pptxtpl.palette(_RM, RM_MAP).items()}
    _RAG_BRAND = pptxtpl.palette(globals()["_RAG_BRAND"], RAG_MAP)
    STAGE = {k: rgb(v) for k, v in STAGE_COLOR.items()}  # EA=gold, GA=green
    lang = _lang(data.get("lang", "fr"))
    year = data["year"]
    gen = data["generated_at"]
    gen_str = fmt_datetime(gen, lang) if isinstance(gen, datetime) else str(gen)
    if data.get("as_of"):
        _v = _pt(lang, "as_of", d=fmt_date(data["as_of"], lang))
        gen_str += ", " + _v[:1].lower() + _v[1:]
    months = _MONTHS[lang]

    SLIDE_W, SLIDE_H = 13.333, 7.5

    # Column geometry (4 quarters), after a column of squad names written
    # horizontally: couches a 270 degres dans la hauteur de leur bande, les noms se
    # lisaient « GCP /… » ou « Azur e » et ne disaient plus quelle ligne etait
    # quelle squad.
    MARGIN, GAP = 0.5, 0.08
    NAME_X, NAME_W = 0.2, 1.42
    GRID_X = NAME_X + NAME_W + 0.08
    COL_W = (SLIDE_W - GRID_X - 0.3 - GAP * 3) / 4
    def col_x(i): return GRID_X + i * (COL_W + GAP)
    Y_Q, H_Q = 0.92, 0.34          # quarter header
    Y_M, H_M = 1.30, 0.28          # month sub-headers
    # Pas de fleche de temps sous les mois: les quatre trimestres et leurs mois
    # disent deja le sens de lecture, et la bande rendait un demi-pouce de hauteur
    # a une decoration. Recupere, ce demi-pouce va aux cartes de jalons, qui sont
    # ce que la slide doit faire tenir.
    Y_TOP, Y_BOTTOM = 1.72, 7.18   # swimlane content band

    squads = [r for blk in data["tribes"] for r in blk["squads"]]

    def shape(s, kind, x, y, w, h, fill, *, line=None, rot=0, round_adj=None):
        sh = s.shapes.add_shape(kind, Inches(x), Inches(y), Inches(w), Inches(h))
        sh.fill.solid(); sh.fill.fore_color.rgb = fill
        if line is None:
            sh.line.fill.background()
        else:
            sh.line.color.rgb = line; sh.line.width = Pt(0.75)
        sh.shadow.inherit = False
        if rot:
            sh.rotation = rot
        if round_adj is not None:
            try:
                sh.adjustments[0] = round_adj
            except Exception:
                pass
        return sh

    def set_text(holder, text, size, color, *, bold=False, align=PP_ALIGN.CENTER,
                 anchor=MSO_ANCHOR.MIDDLE):
        tf = holder.text_frame
        tf.word_wrap = True
        tf.margin_left = tf.margin_right = Inches(0.04)
        tf.margin_top = tf.margin_bottom = Emu(0)
        tf.vertical_anchor = anchor
        p = tf.paragraphs[0]; p.alignment = align
        r = p.add_run(); r.text = text
        r.font.size = Pt(_fs(size)); r.font.bold = bold; r.font.color.rgb = color

    def textbox(s, x, y, w, h, runs, size, *, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP):
        box = s.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
        tf = box.text_frame
        tf.word_wrap = True
        tf.margin_left = tf.margin_right = Emu(0); tf.margin_top = tf.margin_bottom = Emu(0)
        tf.vertical_anchor = anchor
        p = tf.paragraphs[0]; p.alignment = align
        for txt, color, bold in runs:
            r = p.add_run(); r.text = txt
            r.font.size = Pt(_fs(size)); r.font.bold = bold; r.font.color.rgb = color
        return box

    def draw_header(s, title_on=True, legend_on=True, cont=False):
        title = f'{rt(lang, "roadmap_report")} | {data["scope_name"]}'
        if cont:
            title += f' ({_pt(lang, "continued")})'
        if title_on:
            textbox(s, MARGIN, 0.22, 8.6, 0.5, [(title, C["dark"], True)],
                    22 if len(title) <= 55 else 18 if len(title) <= 70 else 15)
            textbox(s, MARGIN, 0.66, 8.6, 0.25,
                    [(f'{rt(lang, "year")} {year}, {rt(lang, "generated_full", d=gen_str)}', C["muted"], False)], 10.5)
        if legend_on:
            legend = [("EA  ", STAGE["EA"], True), (rt(lang, "stage_ea") + "      ", C["dark"], False),
                      ("GA  ", STAGE["GA"], True), (rt(lang, "stage_ga"), C["dark"], False)]
            textbox(s, SLIDE_W - 5.9, 0.34, 5.4, 0.3, legend, 10, align=PP_ALIGN.RIGHT)
        draw_quarters(s)

    def draw_quarters(s):
        for i, q in enumerate((1, 2, 3, 4)):
            x = col_x(i)
            set_text(shape(s, MSO_SHAPE.RECTANGLE, x, Y_Q, COL_W, H_Q, C["dark"]),
                     f'Q{q} {year}', 15, C["white"], bold=True)
            mw = (COL_W - 2 * 0.05) / 3
            for mi in range(3):
                mx = x + mi * (mw + 0.05)
                set_text(shape(s, MSO_SHAPE.RECTANGLE, mx, Y_M, mw, H_M, C["sub"]),
                         months[i * 3 + mi], 10, C["white"])

    def draw_card(s, x, y, w, h, items, fs, line_h, themes="auto"):
        card = shape(s, MSO_SHAPE.ROUNDED_RECTANGLE, x, y, w, h, C["card"], round_adj=0.06)
        tf = card.text_frame
        tf.word_wrap = True
        tf.margin_left = Inches(0.07); tf.margin_right = Inches(0.04)
        tf.margin_top = Inches(0.04); tf.margin_bottom = Inches(0.03)
        tf.vertical_anchor = MSO_ANCHOR.TOP
        if not items:
            return
        # Flatten into ordered paragraphs: a bold theme header then its milestones.
        # Le plus grave d'abord: quand la place manque, c'est la fin de la liste
        # qui passe dans « +N », et ce doit etre ce qui avance bien.
        sev = {"blocked": 0, "at_risk": 1, "on_track": 2, "done": 3}
        items = sorted(items, key=lambda it: sev.get(it.get("status"), 2))
        specs: list[tuple[str, object]] = []
        item_fs = max(7, fs - 1.5)  # milestone lines a touch smaller than the theme header
        max_lines = max(1, int((h - 0.08) / line_h))
        # A thin lane (many squads on the one slide) keeps its lines for the
        # milestones themselves: with theme headers it showed "Theme +4..." and
        # not a single title.
        with_themes = {"always": True, "never": False}.get(themes, max_lines >= 4)
        for theme, group in group_by_initiative(items):
            if theme and with_themes:
                specs.append(("theme", theme))
            for it in group:
                specs.append(("item", it))
        shown = specs[:max_lines]
        # De la hauteur de reste (une squad seule, peu de jalons): un jalon peut
        # tenir sur plusieurs lignes (quatre au plus) au lieu d'etre coupe au tiers
        # de la carte.
        item_lines = min(4, max_lines // max(1, len(specs))) if len(specs) <= max_lines else 1
        for li, (kind, val) in enumerate(shown):
            p = tf.paragraphs[0] if li == 0 else tf.add_paragraph()
            p.alignment = PP_ALIGN.LEFT  # themes + milestones are left-aligned, never centred
            p.space_after = Pt(0.5)
            if kind == "theme":
                r = p.add_run(); r.text = val
                r.font.size = Pt(_fs(fs)); r.font.bold = True; r.font.color.rgb = C["card_ink"]
                continue
            it = val
            # Un jalon, une ligne: un titre qui passait a la ligne poussait « +N »
            # hors de la carte, sur la bande de la squad suivante.
            item_cpl = int((w - 0.14) / (0.0062 * _fs(item_fs))) - 2
            if len(specs) > max_lines and (max_lines + 1) * line_h > h - 0.06:
                item_cpl -= 11
            stage_len = (len(it["stage"]) + 3 if it.get("stage") else 0) + _mark_len(it, lang)
            if item_lines >= 2:
                it = {**it, "title": _wrap_fit(it["title"], max(8, item_cpl), item_lines, reserve=stage_len)}
            else:
                it = {**it, "title": _cut(it["title"], max(8, item_cpl - stage_len))}
            # La pastille de statut, a la couleur du statut: la roadmap n'en
            # montrait aucune et ne disait pas ce qui etait bloque.
            rd = p.add_run(); rd.text = "● "
            rd.font.size = Pt(_fs(item_fs)); rd.font.color.rgb = rgb(_RAG_BRAND[_status_rag(it.get("status"))])
            if it.get("nature") == "tech":
                rg = p.add_run(); rg.text = _GEAR
                rg.font.size = Pt(_fs(item_fs)); rg.font.color.rgb = rgb(_GEAR_RGB)
            r1 = p.add_run(); r1.text = it["title"]
            r1.font.size = Pt(_fs(item_fs)); r1.font.color.rgb = C["card_ink"]
            stage = it.get("stage")
            if stage:
                ro = p.add_run(); ro.text = " ("
                ro.font.size = Pt(_fs(item_fs)); ro.font.color.rgb = C["card_ink"]
                rs = p.add_run(); rs.text = stage
                rs.font.size = Pt(_fs(item_fs)); rs.font.bold = True
                rs.font.color.rgb = STAGE.get(stage, C["card_ink"])
                rc = p.add_run(); rc.text = ")"
                rc.font.size = Pt(_fs(item_fs)); rc.font.color.rgb = C["card_ink"]
            if _is_late(it):
                rl = p.add_run(); rl.text = _LATE_MARK[lang]
                rl.font.size = Pt(_fs(item_fs)); rl.font.color.rgb = rgb(_RAG_BRAND["red"])
        if len(specs) > max_lines:
            # Une carte d'une seule ligne n'a pas la place d'une deuxieme: le
            # compte se met au bout de la ligne, au lieu de deborder sur la bande
            # de la squad suivante.
            one_line = (max_lines + 1) * line_h > h - 0.06
            if one_line:
                p = tf.paragraphs[-1]
                sp_ = p.add_run(); sp_.text = "   "
                sp_.font.size = Pt(_fs(item_fs))
            else:
                p = tf.add_paragraph()
                p.alignment = PP_ALIGN.LEFT
            extra = len(specs) - max_lines
            r = p.add_run(); r.text = _RM_MORE_ONE[lang] if extra == 1 else _RM_MORE[lang].format(n=extra)
            r.font.size = Pt(_fs(max(7, item_fs - 0.5))); r.font.color.rgb = C["muted"]

    def name_fit(name, band_h):
        """Le plus grand corps ou le nom tient entier, sur les lignes que la
        bande autorise; au plus petit, le nom se coupe avec « … »."""
        top_fs = 11 if band_h >= 0.7 else 10 if band_h >= 0.45 else 9 if band_h >= 0.34 else 8
        for fs in sorted({top_fs, max(8, top_fs - 1), 8}, reverse=True):
            lines = max(1, int((band_h - 0.1) / (_fs(fs) * 0.0165)))
            cpl = int((NAME_W - 0.12) / (0.0072 * _fs(fs)))
            if wrap_lines(name, cpl) <= lines:
                return name, fs
        # Coupe au milieu, la fin gardee: « Squad supplementaire 12 » et « 13 »
        # restaient trois fois le meme « Squad supplementai… ».
        return _cut_middle(name, cpl * lines), fs

    # ----- au-dela d'une slide lisible: les squads sur plusieurs slides ---------
    #
    # La slide unique serrait toutes les squads dans la hauteur: au-dela d'une
    # dizaine, chaque carte ne montrait plus qu'un jalon en corps 8 et « +7
    # autres ». Quand c'est le cas, la roadmap passe en pages: un corps fixe et
    # lisible, chaque squad a la hauteur que ses jalons demandent (un jalon sur
    # deux lignes au plus), autant de squads par slide qu'il en tient, et une
    # squad trop chargee pour une slide entiere continue sur une bande « (suite) »
    # qui rappelle ses themes.
    FLOW_FS = 10
    FLOW_ITEM_FS = FLOW_FS - 1.5
    # Hauteur d'une ligne a interligne simple (1,2 fois le corps), plus l'espace
    # apres paragraphe: les titres de theme et les jalons n'ont pas le meme corps.
    THEME_LINE = _fs(FLOW_FS) * 1.25 / 72
    ITEM_LINE = _fs(FLOW_ITEM_FS) * 1.3 / 72
    PARA_GAP = 1.0 / 72
    ITEM_MAX_LINES = 3                    # au-dela, le titre se coupe avec « … »
    FLOW_PAD = 0.12                       # marges haute et basse d'une carte
    LANE_GAP = 0.08
    SEV = {"blocked": 0, "at_risk": 1, "on_track": 2, "done": 3}

    def uniform_ok(lanes, themes):
        """La slide unique d'origine montre-t-elle tout, a un corps lisible?"""
        n = max(1, len(lanes))
        band_h = (Y_BOTTOM - Y_TOP) / n
        card_fs = (13 if band_h >= 1.05 else 12 if band_h >= 0.85 else 11 if band_h >= 0.68
                   else 10 if band_h >= 0.52 else 9 if band_h >= 0.40 else 8)
        if card_fs < 10:
            return False
        max_lines = max(1, int((band_h - 0.16) / (_fs(card_fs) * 0.020)))
        with_themes = {"always": True, "never": False}.get(themes, max_lines >= 4)
        for sq in lanes:
            for qd in (sq.get("detail") or {}).get("quarters", []):
                items = qd.get("items") or []
                groups = group_by_initiative(items)
                count = len(items) + (sum(1 for t, _ in groups if t) if with_themes else 0)
                if count > max_lines:
                    return False
        return True

    def card_specs(items, themes):
        """Les paragraphes d'une carte: (genre, valeur, hauteur en pouces). Les
        largeurs de caractere sont majorees: une estimation trop courte ferait
        deborder la carte, une trop longue ne laisse qu'un peu de blanc."""
        icpl = int((COL_W - 0.14) / (0.0068 * _fs(FLOW_ITEM_FS))) - 2
        tcpl = int((COL_W - 0.14) / (0.0068 * _fs(FLOW_FS)))
        out = []
        items = sorted(items, key=lambda it: SEV.get(it.get("status"), 2))
        for theme, group in group_by_initiative(items):
            head = None
            if theme and themes != "never":
                head = ("theme", theme, min(2, wrap_lines(theme, tcpl)) * THEME_LINE + PARA_GAP)
            body = []
            for it in group:
                stage = (len(it["stage"]) + 3 if it.get("stage") else 0) + _mark_len(it, lang)
                n = min(ITEM_MAX_LINES, wrap_lines("  " + it["title"] + " " * stage, icpl))
                body.append(("item", it, n * ITEM_LINE + PARA_GAP))
            out.append((head, body))
        return out, icpl

    def chunk_card(groups, cap):
        """Les groupes d'une carte decoupes en pages de ``cap`` lignes au plus;
        un theme coupe est rappele en tete de la page suivante."""
        pages, cur, used = [], [], 0
        for head, body in groups:
            hl = head[2] if head else 0
            if cur and used + hl + (body[0][2] if body else 0) > cap:
                pages.append(cur); cur, used = [], 0
            if head:
                cur.append(head); used += hl
            for spec in body:
                if cur and used + spec[2] > cap:
                    pages.append(cur); cur, used = [], 0
                    if head:
                        cur.append(head); used += hl
                cur.append(spec); used += spec[2]
        if cur:
            pages.append(cur)
        return pages

    def flow_lanes(lanes, themes):
        """Chaque squad, decoupee en bandes qui tiennent dans une slide, avec la
        hauteur de chacune."""
        cap = Y_BOTTOM - Y_TOP - LANE_GAP - FLOW_PAD
        out = []
        for sq in lanes:
            qmap = {qd["q"]: qd.get("items") or [] for qd in (sq.get("detail") or {}).get("quarters", [])}
            per_q, icpl = {}, 0
            for q in (1, 2, 3, 4):
                groups, icpl = card_specs(qmap.get(q, []), themes)
                per_q[q] = chunk_card(groups, cap)
            n = max([1] + [len(v) for v in per_q.values()])
            for k in range(n):
                cards = {q: (per_q[q][k] if k < len(per_q[q]) else []) for q in (1, 2, 3, 4)}
                tall = max([0.0] + [sum(sp[2] for sp in c) for c in cards.values()])
                name = sq["name"] or ""
                if k:
                    name += f' ({_pt(lang, "continued")})'
                h = max(0.62, FLOW_PAD + tall) + LANE_GAP
                out.append({"name": name, "cards": cards, "h": h, "icpl": icpl})
        return out

    def draw_flow_card(s, x, y, w, h, specs, icpl):
        card = shape(s, MSO_SHAPE.ROUNDED_RECTANGLE, x, y, w, h, C["card"], round_adj=0.06)
        tf = card.text_frame
        tf.word_wrap = True
        tf.margin_left = Inches(0.07); tf.margin_right = Inches(0.04)
        tf.margin_top = Inches(0.05); tf.margin_bottom = Inches(0.03)
        tf.vertical_anchor = MSO_ANCHOR.TOP
        for li, (kind, val, nl) in enumerate(specs):
            p = tf.paragraphs[0] if li == 0 else tf.add_paragraph()
            p.alignment = PP_ALIGN.LEFT
            p.space_after = Pt(0.5)
            if kind == "theme":
                r = p.add_run(); r.text = val
                r.font.size = Pt(_fs(FLOW_FS)); r.font.bold = True; r.font.color.rgb = C["card_ink"]
                continue
            it = val
            stage = it.get("stage")
            # PowerPoint revient a la ligne de lui-meme; seul un titre plus long que
            # ITEM_MAX_LINES lignes est coupe, et avec « … ».
            title = _cut(it["title"], max(8, icpl * ITEM_MAX_LINES - (len(stage) + 3 if stage else 0)
                                          - _mark_len(it, lang)))
            rd = p.add_run(); rd.text = "● "
            rd.font.size = Pt(_fs(FLOW_ITEM_FS))
            rd.font.color.rgb = rgb(_RAG_BRAND[_status_rag(it.get("status"))])
            if it.get("nature") == "tech":
                rg = p.add_run(); rg.text = _GEAR
                rg.font.size = Pt(_fs(FLOW_ITEM_FS)); rg.font.color.rgb = rgb(_GEAR_RGB)
            r1 = p.add_run(); r1.text = title
            r1.font.size = Pt(_fs(FLOW_ITEM_FS)); r1.font.color.rgb = C["card_ink"]
            if stage:
                for txt, color, bold in ((" (", C["card_ink"], False), (stage, STAGE.get(stage, C["card_ink"]), True),
                                         (")", C["card_ink"], False)):
                    rr = p.add_run(); rr.text = txt
                    rr.font.size = Pt(_fs(FLOW_ITEM_FS)); rr.font.bold = bold; rr.font.color.rgb = color
            if _is_late(it):
                rl = p.add_run(); rl.text = _LATE_MARK[lang]
                rl.font.size = Pt(_fs(FLOW_ITEM_FS)); rl.font.color.rgb = rgb(_RAG_BRAND["red"])

    def flow_section(sec, lanes, themes):
        """La roadmap en pages: les bandes rangees dans l'ordre, une slide apres
        l'autre, chacune avec son en-tete et ses trimestres."""
        bands = flow_lanes(lanes, themes)
        room = Y_BOTTOM - Y_TOP
        count, used = (1 if bands else 0), 0.0
        for b in bands:
            if used and used + b["h"] > room:
                count += 1; used = 0.0
            used += b["h"]
        flow_pages(sec, balance(bands, max(1, count)) or [[]])

    def balance(bands, k):
        """Les bandes en ``k`` slides, dans l'ordre, la plus haute aussi basse que
        possible: sans cela la derniere slide portait une squad isolee."""
        n = len(bands)
        if n == 0:
            return []
        pre = [0.0]
        for b in bands:
            pre.append(pre[-1] + b["h"])
        INF = float("inf")
        # best[j][i]: la plus haute slide quand les i premieres bandes tiennent en j.
        best = [[INF] * (n + 1) for _ in range(k + 1)]
        cut = [[0] * (n + 1) for _ in range(k + 1)]
        best[0][0] = 0.0
        for j in range(1, k + 1):
            for i in range(1, n + 1):
                for m in range(j - 1, i):
                    v = max(best[j - 1][m], pre[i] - pre[m])
                    if v < best[j][i]:
                        best[j][i], cut[j][i] = v, m
        out, i = [], n
        for j in range(k, 0, -1):
            m = cut[j][i]
            out.append(bands[m:i]); i = m
        return [p for p in reversed(out) if p]

    def flow_pages(sec, pages):
        for k, page in enumerate(pages):
            s = pptxtpl.add_slide(prs)
            draw_header(s, block_on(sec, "header"), block_on(sec, "legend"), cont=k > 0)
            y = Y_TOP
            for b in page:
                bh = b["h"] - LANE_GAP
                lbl = shape(s, MSO_SHAPE.ROUNDED_RECTANGLE, NAME_X, y + LANE_GAP / 2, NAME_W, bh,
                            C["dark"], round_adj=0.08 if bh < 1.2 else 0.04)
                name, label_fs = name_fit(b["name"], bh + 0.08)
                set_text(lbl, name, label_fs, C["white"], bold=True, align=PP_ALIGN.LEFT)
                for i, q in enumerate((1, 2, 3, 4)):
                    draw_flow_card(s, col_x(i), y + LANE_GAP / 2, COL_W, bh, b["cards"][q], b["icpl"])
                y += b["h"]

    def draw_swimlanes(s, lanes, themes="auto"):
        # Everything fits on ONE slide: band height + fonts scale with the count,
        # but with a readable floor (small decks get a comfortably large font).
        n = max(1, len(lanes))
        band_h = (Y_BOTTOM - Y_TOP) / n
        card_fs = (13 if band_h >= 1.05 else 12 if band_h >= 0.85 else 11 if band_h >= 0.68
                   else 10 if band_h >= 0.52 else 9 if band_h >= 0.40 else 8)
        line_h = _fs(card_fs) * 0.020
        # Le nom de la squad est couche dans la hauteur de sa bande: sa taille est
        # dictee par cette hauteur, pas par le confort de lecture. L'agrandir avec
        # le reste ne donnerait rien a lire de plus, seulement un nom replie en
        # morceaux dans une etiquette restee aussi courte. Il est donc exprime
        # apres FONT_SCALE et le traverse sans changer.
        # Le nom, horizontal, dans une colonne a gauche des trimestres: sur deux
        # lignes quand la bande le permet, sur une sinon, coupe avec « … ».
        for ri, sq in enumerate(lanes):
            by = Y_TOP + ri * band_h
            lbl = shape(s, MSO_SHAPE.ROUNDED_RECTANGLE, NAME_X, by + 0.04, NAME_W, band_h - 0.08,
                        C["dark"], round_adj=0.08)
            name, label_fs = name_fit(sq["name"] or "", band_h)
            set_text(lbl, name, label_fs, C["white"], bold=True, align=PP_ALIGN.LEFT)
            qmap = {qd["q"]: qd["items"] for qd in (sq.get("detail") or {}).get("quarters", [])}
            for i, q in enumerate((1, 2, 3, 4)):
                draw_card(s, col_x(i), by + 0.04, COL_W, band_h - 0.08, qmap.get(q, []), card_fs, line_h,
                          themes)

    def lanes_for(sec):
        lanes = select_squads(squads, sec)
        if not sparam(sec, "show_done", True):
            lanes = [{**r, "detail": {**(r.get("detail") or {}), "quarters": [
                {**qd, "items": [it for it in qd.get("items") or [] if it.get("status") != "done"]}
                for qd in (r.get("detail") or {}).get("quarters") or []]}} for r in lanes]
        nat = sparam(sec, "natures", "any")
        if nat != "any":
            lanes = [{**r, "detail": {**(r.get("detail") or {}), "quarters": [
                {**qd, "items": keep_natures(qd.get("items") or [], nat)}
                for qd in (r.get("detail") or {}).get("quarters") or []]}} for r in lanes]
        return lanes

    def roadmap_section(sec):
        lanes, themes = lanes_for(sec), sparam(sec, "show_themes", "auto")
        # Une slide tant qu'elle montre tout a un corps lisible; des pages sinon.
        if uniform_ok(lanes, themes):
            s = pptxtpl.add_slide(prs)
            draw_header(s, block_on(sec, "header"), block_on(sec, "legend"))
            draw_swimlanes(s, lanes, themes)
        else:
            flow_section(sec, lanes, themes)

    def roadmap_in(s, X, Y, W, H, params=None):
        """The quarters and the swimlanes in a frame (inches), for a free layout."""
        nonlocal NAME_X, GRID_X, COL_W, Y_Q, Y_M, Y_TOP, Y_BOTTOM
        saved = (NAME_X, GRID_X, COL_W, Y_Q, Y_M, Y_TOP, Y_BOTTOM)
        NAME_X = X
        GRID_X = X + NAME_W + 0.08
        COL_W = (X + W - GRID_X - GAP * 3) / 4
        Y_Q, Y_M, Y_TOP, Y_BOTTOM = Y, Y + 0.38, Y + 0.80, Y + H
        try:
            draw_quarters(s)
            draw_swimlanes(s, lanes_for({"params": params or {}}), (params or {}).get("show_themes", "auto"))
        finally:
            NAME_X, GRID_X, COL_W, Y_Q, Y_M, Y_TOP, Y_BOTTOM = saved

    return {"roadmap": roadmap_section, "parts": {"roadmap": roadmap_in}}


_INIT_PT = {
    "fr": {"sub": "Année {year}, généré le {d}", "h_desc": "Description", "suite": " (suite)"},
    "en": {"sub": "Year {year}, generated on {d}", "h_desc": "Description", "suite": " (cont.)"},
}


def render_initiatives_pptx(data: dict, *, lang: str = "fr") -> bytes:
    """Render the initiatives list as branded table slides (docs/41): tag, title,
    and the chosen columns among description, squads, jalons and progress.
    Nothing is dropped: past a slide's worth, the table continues."""
    prs = pptxtpl.new_deck()
    initiatives_deck(prs, data, lang=lang)["initiatives"](None)
    return pptxtpl.save_deck(prs)


INIT_COLS = ("description", "squads", "jalons", "natures", "progress")
_INIT_FRAC = {"tag": 0.14, "title": 0.30, "description": 0.30, "squads": 0.18,
              "jalons": 0.08, "natures": 0.12, "progress": 0.10}


def initiatives_deck(prs, data: dict, *, lang: str = "fr") -> dict:
    """The initiatives section drawer bound to one deck."""
    from datetime import timezone
    Presentation, Inches, Pt, Emu, RGBColor, PP_ALIGN, MSO_ANCHOR, MSO_SHAPE = _pptx_toolkit()

    def rgb(h):
        return RGBColor.from_string(h.lstrip("#").upper())

    B = {k: rgb(v) for k, v in pptxtpl.palette(_BRAND, pptxtpl.BRAND_MAP).items()}
    lang = _lang(lang)
    T = _INIT_T[lang]
    P = _INIT_PT[lang]
    margin = Inches(0.5)
    gen = fmt_datetime(datetime.now(timezone.utc), lang)
    items = sorted(data["items"], key=lambda it: (it.get("tag") or "").lower())

    def cell(c, text, size, color, *, bold=False, align=PP_ALIGN.LEFT, fill=None):
        c.margin_left = Inches(0.06); c.margin_right = Inches(0.04); c.margin_top = Emu(0); c.margin_bottom = Emu(0)
        c.vertical_anchor = MSO_ANCHOR.MIDDLE
        if fill is not None:
            c.fill.solid(); c.fill.fore_color.rgb = fill
        else:
            c.fill.background()
        c.text = text or " "
        pp = c.text_frame.paragraphs[0]; pp.alignment = align
        if pp.runs:
            rr = pp.runs[0]; rr.font.size = Pt(_fs(size)); rr.font.bold = bold; rr.font.color.rgb = color

    def layout(cols):
        keys = ["tag", "title"] + [c for c in INIT_COLS if c in cols]
        frac = [_INIT_FRAC[k] for k in keys]
        return keys, [f / sum(frac) for f in frac]

    def text_of(it, k):
        if k == "squads":
            return ", ".join(it.get("squads") or []) or "-"
        if k == "jalons":
            return str(it.get("jalons", 0))
        if k == "natures":
            return natures_text(it, lang)
        if k == "progress":
            return _pct(it.get("progress", 0), lang)
        return it.get(k) or "-"

    def band(s, cont):
        head = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), prs.slide_width, Inches(1.05))
        head.fill.solid(); head.fill.fore_color.rgb = B["navy"]; head.line.fill.background(); head.shadow.inherit = False
        tf = head.text_frame; tf.margin_left = Inches(0.5); tf.vertical_anchor = MSO_ANCHOR.MIDDLE
        p = tf.paragraphs[0]; p.alignment = PP_ALIGN.LEFT   # a gauche, comme les autres decks
        r = p.add_run(); r.text = f'{T["title"]} | {data["scope_name"]}' + (P["suite"] if cont else "")
        r.font.size = Pt(_fs(22)); r.font.bold = True; r.font.color.rgb = B["white"]
        p2 = tf.add_paragraph(); p2.alignment = PP_ALIGN.LEFT
        r2 = p2.add_run(); r2.text = P["sub"].format(year=data["year"], d=gen)
        r2.font.size = Pt(_fs(11)); r2.font.color.rgb = rgb("#C7D2FE")

    def cell_cpl(k, keys, wfrac):
        """Caracteres par ligne d'une colonne, majores (gras pour le tag)."""
        w = (prs.slide_width - margin * 2) / 914400.0 * wfrac[keys.index(k)] - 0.12
        return max(4, int(w / ((0.0075 if k == "tag" else 0.0068) * _fs(10))))

    def row_h(it, keys, wfrac):
        """La hauteur d'une ligne: une ou deux lignes de texte selon le plus long."""
        n = max(min(2, wrap_lines(text_of(it, k), cell_cpl(k, keys, wfrac))) for k in keys)
        return 0.32 if n == 1 else 0.50

    def table(s, rows, cols):
        keys, wfrac = layout(cols)
        hmap = {"tag": T["h_tag"], "title": T["h_init"], "description": P["h_desc"],
                "squads": T["h_squad"], "jalons": T["h_jalons"], "natures": T["h_natures"],
                "progress": T["h_progress"]}
        nrows = max(2, len(rows) + 1)
        table_w = int(prs.slide_width - margin * 2)
        heights = [row_h(it, keys, wfrac) for it in rows] or [0.32]
        tbl = s.shapes.add_table(nrows, len(keys), margin, Inches(1.3), Emu(table_w),
                                 Inches(0.34 + sum(heights))).table
        for ci, f in enumerate(wfrac):
            tbl.columns[ci].width = Emu(int(table_w * f))
        for ri, rh in enumerate(heights, start=1):
            tbl.rows[ri].height = Inches(rh)
        for ci, k in enumerate(keys):
            cell(tbl.cell(0, ci), hmap[k], 11, B["white"], bold=True, fill=B["navy"])
        if not rows:
            cell(tbl.cell(1, 0), T["none"], 10, B["muted"])
            for ci in range(1, len(keys)):
                cell(tbl.cell(1, ci), " ", 10, B["muted"])
        for ri, it in enumerate(rows, start=1):
            zebra = B["zebra"] if ri % 2 == 0 else B["white"]
            for ci, k in enumerate(keys):
                val = _cut(text_of(it, k), 2 * cell_cpl(k, keys, wfrac))
                align = PP_ALIGN.CENTER if k in ("jalons", "natures", "progress") else PP_ALIGN.LEFT
                cell(tbl.cell(ri, ci), val, 10, B["ink"], bold=(k == "tag"), align=align, fill=zebra)

    def initiatives_section(sec):
        PER = int(sparam(sec, "rows_per_slide", 16) or 16)
        cols = tuple(sparam(sec, "columns", ["squads", "jalons", "natures", "progress"]))
        head_on = block_on(sec, "header")
        keys, wfrac = layout(cols)
        # Des pages a la hauteur des lignes (une ligne sur deux lignes de texte
        # prend plus de place), et jamais plus de PER lignes par slide.
        room = 7.5 - 1.3 - 0.34 - 0.45
        pages, cur, used = [], [], 0.0
        for it in items:
            h = row_h(it, keys, wfrac)
            if cur and (used + h > room or len(cur) >= PER):
                pages.append(cur); cur, used = [], 0.0
            cur.append(it); used += h
        pages.append(cur)
        for k, chunk in enumerate(pages):
            s = pptxtpl.add_slide(prs)
            if head_on:
                band(s, k > 0)
            table(s, chunk, cols)

    return {"initiatives": initiatives_section, "parts": {}}


def render_dependencies_pptx(data: dict) -> bytes:
    """Paginated table deck of milestone dependencies, grouped by the entity waited
    on. Rows flow across slides so no dependency is ever dropped."""
    prs = pptxtpl.new_deck()
    dependencies_deck(prs, data)["dependencies"](None)
    return pptxtpl.save_deck(prs)


def dependencies_deck(prs, data: dict) -> dict:
    """The dependencies section drawer bound to one deck."""
    Presentation, Inches, Pt, Emu, RGBColor, PP_ALIGN, MSO_ANCHOR, MSO_SHAPE = _pptx_toolkit()

    def rgb(hexstr: str) -> RGBColor:
        return RGBColor.from_string(hexstr.lstrip("#").upper())

    B = {k: rgb(v) for k, v in pptxtpl.palette(_BRAND, pptxtpl.BRAND_MAP).items()}
    _RAG_BRAND = pptxtpl.palette(globals()["_RAG_BRAND"], RAG_MAP)
    lang = _lang(data.get("lang", "fr"))
    T = _DEP_T[lang]

    SW = prs.slide_width
    margin = int(Inches(0.5))
    content_w = int(SW) - 2 * margin
    fracs = [0.405, 0.225, 0.075, 0.18, 0.115]
    aligns = [PP_ALIGN.LEFT, PP_ALIGN.LEFT, PP_ALIGN.CENTER, PP_ALIGN.LEFT, PP_ALIGN.CENTER]
    colw = [int(content_w * f) for f in fracs]
    colx, acc = [], margin
    for w in colw:
        colx.append(acc); acc += w
    # Un groupe d'une ligne ne paie plus un en-tete de colonnes: celui-ci est
    # pose une fois en haut de chaque slide, et le titre de groupe est plus mince.
    ROW_H, HDR_H, GRP_H = int(Inches(0.30)), int(Inches(0.32)), int(Inches(0.36))
    TOP0, BOTTOM = int(Inches(1.25)), int(Inches(7.22))
    PL = {"fr": ("{n} dépendance", "{n} dépendances", "{n} jalon", "{n} jalons"),
          "en": ("{n} dependency", "{n} dependencies", "{n} milestone", "{n} milestones")}[lang]

    def total_lbl(n):
        return (PL[0] if n == 1 else PL[1]).format(n=n)

    def count_lbl(n):
        return (PL[2] if n == 1 else PL[3]).format(n=n)

    # Le plus grave d'abord, dans chaque groupe et entre les groupes: une
    # dependance bloquee ne doit pas attendre la sixieme slide.
    SEV = {"blocked": 0, "at_risk": 1, "on_track": 2, "done": 3}
    all_groups = []
    for g in data["groups"]:
        its = sorted(g["items"], key=lambda it: (not it.get("late"), SEV.get(it.get("status"), 2),
                                                  it.get("year") or 0, it.get("quarter") or 0))
        all_groups.append({**g, "items": its})
    # A jalon waited on that does not hold comes first (docs/42), then severity.
    all_groups.sort(key=lambda g: (not g.get("late"),
                                   min((SEV.get(it.get("status"), 2) for it in g["items"]), default=3)))

    gen = data["generated_at"]
    gen_str = fmt_datetime(gen, lang) if isinstance(gen, datetime) else str(gen)
    if data.get("as_of"):
        _v = _pt(lang, "as_of", d=fmt_date(data["as_of"], lang))
        gen_str += ", " + _v[:1].lower() + _v[1:]

    def new_slide():
        return pptxtpl.add_slide(prs)

    def textbox(s, left, top, width, height, text, size, *, bold=False, color=None,
                align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.MIDDLE):
        box = s.shapes.add_textbox(Emu(int(left)), Emu(int(top)), Emu(int(width)), Emu(int(height)))
        tf = box.text_frame
        tf.word_wrap = True
        tf.vertical_anchor = anchor
        tf.margin_left = Inches(0.05); tf.margin_right = Inches(0.05)
        tf.margin_top = Emu(0); tf.margin_bottom = Emu(0)
        p = tf.paragraphs[0]; p.alignment = align
        r = p.add_run(); r.text = text
        r.font.size = Pt(_fs(size)); r.font.bold = bold
        r.font.color.rgb = color if color is not None else B["ink"]
        return box

    def rect(s, left, top, width, height, fill):
        sh = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Emu(int(left)), Emu(int(top)), Emu(int(width)), Emu(int(height)))
        sh.fill.solid(); sh.fill.fore_color.rgb = fill
        sh.line.fill.background(); sh.shadow.inherit = False
        return sh

    def band(s, cont):
        if not state["head"]:
            return
        rect(s, 0, 0, SW, Inches(1.05), B["navy"])
        textbox(s, margin, Inches(0.14), Inches(9.2), Inches(0.5),
                T["title"] + (T["suite"] if cont else ""), 22, bold=True, color=B["white"], anchor=MSO_ANCHOR.TOP)
        textbox(s, margin, Inches(0.64), Inches(9.2), Inches(0.3),
                f'{data["scope_name"]}, {rt(lang, "year")} {data["year"]}, '
                f'{total_lbl(data["total"])}'
                # Un deck filtre doit le dire, sinon son compte se lit comme le
                # total et « aucune dependance » repond a une autre question.
                + (f', {T["cross_only"]}' if data.get("mode") == "cross_tribe" else ""),
                12, color=rgb("#C7D2FE"), anchor=MSO_ANCHOR.TOP)
        textbox(s, int(SW) - int(Inches(4.3)), Inches(0.32), Inches(3.8), Inches(0.4),
                rt(lang, "generated_full", d=gen_str), 10, color=rgb("#C7D2FE"), align=PP_ALIGN.RIGHT)

    def col_headers(s, y):
        rect(s, margin, y, content_w, HDR_H, B["navy"])
        for i, key in enumerate(("c_jalon", "c_squad", "c_trim", "c_owner", "c_status")):
            textbox(s, colx[i], y, colw[i], HDR_H, T[key], 9.5, bold=True, color=B["white"], align=aligns[i])
        return y + HDR_H

    def group_header(s, y, g, cont):
        rect(s, margin, y, content_w, GRP_H, rgb("#EEF2FF"))
        tlbl = {"tribe": T["t_tribe"], "squad": T["t_squad"], "text": T["t_text"],
                "jalon": T["t_jalon"]}.get(g["target_type"], "")
        if g["target_type"] == "jalon":
            tlbl = (f'{tlbl}, {nature_label(g.get("target_nature"), lang)}, '
                    f'{quarter_short(g.get("target_year"), g.get("target_quarter"), g.get("target_month"), lang)}, '
                    f'{_status_label(g.get("target_status"), lang)}')
        if g["target_type"] in ("squad", "jalon") and g.get("target_tribe"):
            tlbl = f'{tlbl}, {g["target_tribe"]}'
        txt = f'▶  {g["target_label"]}   ({tlbl})' + (T["suite"] if cont else "")
        textbox(s, colx[0], y, content_w - int(Inches(2.4)), GRP_H, _cut(txt, 110), 12, bold=True, color=B["navy"])
        textbox(s, margin + content_w - int(Inches(2.4)), y, Inches(2.3), GRP_H,
                count_lbl(len(g["items"])), 10, color=B["muted"], align=PP_ALIGN.RIGHT)
        return y + GRP_H

    def trunc(x, n):
        x = x or ""
        return x if len(x) <= n else x[:n - 1] + "…"

    def data_row(s, y, it, zebra):
        if zebra:
            rect(s, margin, y, content_w, ROW_H, rgb("#F8FAFC"))
        late_txt = f' ({T["late"].lower()})' if it.get("late") else ""
        vals = [trunc(it["jalon"], 62 - len(late_txt)),
                trunc(f'{it["squad_name"]} ({it["tribe_name"]})', 34),
                f'Q{it["quarter"]} {str(it["year"])[2:]}',
                trunc(it["owner"] or "-", 24),
                _status_label(it["status"], lang)]
        colors = [B["ink"], B["muted"], B["ink"], B["ink"], rgb(_RAG_BRAND[_status_rag(it["status"])])]
        bolds = [True, False, False, False, True]
        for i, v in enumerate(vals):
            box = textbox(s, colx[i], y, colw[i], ROW_H, v, 9, bold=bolds[i], color=colors[i], align=aligns[i])
            if i == 0 and late_txt:
                r = box.text_frame.paragraphs[0].add_run(); r.text = late_txt
                r.font.size = Pt(_fs(8.5)); r.font.bold = False
                r.font.color.rgb = rgb(_RAG_BRAND["red"])
        return y + ROW_H

    state = {"s": None, "y": 0, "head": True}

    def open_slide(cont):
        s = new_slide(); band(s, cont)
        state["s"] = s; state["y"] = col_headers(s, TOP0)

    def dependencies_section(sec):
        state["head"] = block_on(sec, "header")
        groups = all_groups
        if sparam(sec, "hide_done", False):
            groups = [{**g, "items": [it for it in g["items"] if it.get("status") != "done"]} for g in groups]
            groups = [g for g in groups if g["items"]]
        if data["total"] == 0 or not groups:
            s = new_slide(); band(s, False)
            textbox(s, margin, Inches(3.2), content_w, Inches(0.6), T["none"], 18, bold=True,
                    color=B["muted"], align=PP_ALIGN.CENTER)
            return
        open_slide(False)
        for g in groups:
            if state["y"] + GRP_H + ROW_H > BOTTOM:
                open_slide(True)
            state["y"] = group_header(state["s"], state["y"], g, False)
            for idx, it in enumerate(g["items"]):
                if state["y"] + ROW_H > BOTTOM:
                    open_slide(True)
                    state["y"] = group_header(state["s"], state["y"], g, True)
                state["y"] = data_row(state["s"], state["y"], it, idx % 2 == 1)
        if sparam(sec, "show_chains", True):
            chains_section(sec)

    # ---- docs/42: the chains, one slide (or more) per initiative ------------------
    # The quarters of the document's year in columns, one row per link: the jalon
    # waited on in the column of its date, the jalon waiting on it in the column of
    # its own, and an arrow from the first to the second. A prerequisite planned in
    # time points forward (left to right); one planned later points backward, and
    # a link that does not hold (later, at risk, blocked) is drawn red and thicker.
    # Two jalons of the same quarter share its column, half each. A jalon of
    # another year sits in the first or last column and says its year.
    from pptx.enum.shapes import MSO_CONNECTOR
    from pptx.oxml.ns import qn as _qn
    CH_X0 = margin
    CH_COLW = content_w / 4
    CH_Q_Y, CH_Q_H = Inches(1.22), Inches(0.32)
    CH_Y0, CH_ROW_H, CH_GAP = Inches(1.68), Inches(0.54), Inches(0.1)
    CH_BOTTOM = Inches(6.95)
    CH_PER = int((CH_BOTTOM - CH_Y0 + CH_GAP) // (CH_ROW_H + CH_GAP))
    CH_PAD = Inches(0.08)

    def ch_col(j):
        """Column of a jalon on the year's quarters (an earlier year: Q1, a later: Q4)."""
        if j["year"] < data["year"]:
            return 0
        if j["year"] > data["year"]:
            return 3
        return max(0, min(3, (j["quarter"] or 1) - 1))

    def ch_box(s, x, w, y, j):
        sh = s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Emu(int(x)), Emu(int(y)),
                                Emu(int(w)), Emu(int(CH_ROW_H)))
        sh.adjustments[0] = 0.12
        sh.fill.solid(); sh.fill.fore_color.rgb = rgb("#F2F4F7")
        sh.line.color.rgb = rgb("#D0D5DD"); sh.line.width = Pt(0.75); sh.shadow.inherit = False
        tf = sh.text_frame; tf.word_wrap = True; tf.vertical_anchor = MSO_ANCHOR.MIDDLE
        tf.margin_left = Inches(0.07); tf.margin_right = Inches(0.05); tf.margin_top = Emu(0); tf.margin_bottom = Emu(0)
        width_in = (w - Inches(0.14)) / 914400.0
        cpl9 = max(10, int(width_in / (0.0068 * _fs(9))))
        cpl8 = max(10, int(width_in / (0.0066 * _fs(8))))
        p = tf.paragraphs[0]; p.alignment = PP_ALIGN.LEFT
        tech = j.get("nature") == "tech"
        if tech:
            rg = p.add_run(); rg.text = _GEAR
            rg.font.size = Pt(_fs(9)); rg.font.color.rgb = rgb(_GEAR_RGB)
        r = p.add_run(); r.text = _cut(j["title"], cpl9 - (len(_GEAR) if tech else 0))
        r.font.size = Pt(_fs(9)); r.font.bold = True; r.font.color.rgb = B["ink"]
        status = _status_label(j["status"], lang)
        p2 = tf.add_paragraph(); p2.alignment = PP_ALIGN.LEFT
        r2 = p2.add_run()
        r2.text = _cut(f'{j["squad"]}, {quarter_short(j["year"], j["quarter"], j.get("month"), lang)}',
                       max(6, cpl8 - len(status) - 2)) + ", "
        r2.font.size = Pt(_fs(8)); r2.font.color.rgb = B["muted"]
        r3 = p2.add_run(); r3.text = status
        r3.font.size = Pt(_fs(8)); r3.font.bold = True
        r3.font.color.rgb = rgb(_RAG_BRAND[_status_rag(j["status"])])

    def ch_arrow(s, x1, x2, y, late):
        cn = s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Emu(int(x1)), Emu(int(y)), Emu(int(x2)), Emu(int(y)))
        cn.line.color.rgb = rgb(_RAG_BRAND["red"]) if late else rgb("#667085")
        cn.line.width = Pt(2.25 if late else 1.25)
        cn.shadow.inherit = False
        ln = cn.line._get_or_add_ln()
        tail = ln.makeelement(_qn("a:tailEnd"), {"type": "triangle", "w": "med", "len": "med"})
        ln.append(tail)

    def chains_section(sec):
        chains = data.get("chains") or []
        for c in chains:
            pages = [c["links"][i:i + CH_PER] for i in range(0, len(c["links"]), CH_PER)]
            for k, links in enumerate(pages):
                s = new_slide()
                if state["head"]:
                    rect(s, 0, 0, SW, Inches(1.05), B["navy"])
                    textbox(s, margin, Inches(0.14), Inches(11.5), Inches(0.5),
                            f'{T["chains"]} | {c["tag"]}' + (T["suite"] if k else ""), 22, bold=True,
                            color=B["white"], anchor=MSO_ANCHOR.TOP)
                    textbox(s, margin, Inches(0.64), Inches(11.5), Inches(0.3),
                            _cut(f'{c["title"]}, {c["tribe_name"]}, {rt(lang, "year")} {data["year"]}', 120), 12,
                            color=rgb("#C7D2FE"), anchor=MSO_ANCHOR.TOP)
                for qi in range(4):
                    x = CH_X0 + qi * CH_COLW
                    rect(s, x + Inches(0.04), CH_Q_Y, CH_COLW - Inches(0.08), CH_Q_H, B["navy"])
                    textbox(s, x, CH_Q_Y, CH_COLW, CH_Q_H, f'Q{qi + 1} {data["year"]}', 10, bold=True,
                            color=B["white"], align=PP_ALIGN.CENTER)
                    if qi:  # the quarter boundaries: a thin structural line
                        ln = s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Emu(int(x)), Emu(int(CH_Y0)),
                                                    Emu(int(x)), Emu(int(CH_BOTTOM)))
                        ln.line.color.rgb = rgb("#E4E7EC"); ln.line.width = Pt(0.75); ln.shadow.inherit = False
                for ri, l in enumerate(links):
                    y = CH_Y0 + ri * (CH_ROW_H + CH_GAP)
                    cf, ct = ch_col(l["from"]), ch_col(l["to"])
                    if cf == ct:
                        half = (CH_COLW - 3 * CH_PAD) / 2
                        fx = CH_X0 + cf * CH_COLW + CH_PAD
                        tx = fx + half + CH_PAD
                        fw = tw = half
                    else:
                        fw = tw = CH_COLW - 2 * CH_PAD
                        fx = CH_X0 + cf * CH_COLW + CH_PAD
                        tx = CH_X0 + ct * CH_COLW + CH_PAD
                    mid = y + CH_ROW_H / 2
                    # The arrow first: the boxes it touches are drawn over its ends.
                    if fx < tx:
                        ch_arrow(s, fx + fw, tx, mid, l["late"])
                    else:
                        ch_arrow(s, fx, tx + tw, mid, l["late"])
                    ch_box(s, fx, fw, y, l["from"])
                    ch_box(s, tx, tw, y, l["to"])
                legend = T["ch_legend"]
                if any(l["late"] for l in links):
                    legend += f'  {T["late"]} : {T["late_hint"]}.'
                textbox(s, margin, Inches(7.05), content_w, Inches(0.3), legend, 9, color=B["muted"])

    return {"dependencies": dependencies_section, "parts": {}}
