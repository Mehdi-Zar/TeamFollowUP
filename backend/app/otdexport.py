"""The OTD menu's own exports: Excel, HTML, PPTX (docs/41).

The OTD is confidential, so it appears in no other document: these files are the
only way to take the OTDs out of the application, and they hold exactly what the
OTD list showed the person who asked (``routers.otds.list_visible``).
"""
from __future__ import annotations

import html
import io
from datetime import date

L = {
    "fr": {
        "title": "OTD {year}", "squad": "Squad", "jalon": "Jalon", "initiative": "Initiative",
        "planned": "Prévu", "committed": "Date engagée", "initial": "Date initiale",
        "status": "Statut", "delivery": "Livraison", "note": "Commentaire",
        "frozen": "OTD d'avant la refonte (figé)", "rate": "Taux OTD : {pct} ({on_time} à l'heure sur {due} échus)",
        "rate_none": "Taux OTD : aucun OTD échu", "empty": "Aucun OTD.",
        "confidential": "Document confidentiel : OTD (bonus).",
        "st": {"on_track": "Dans les temps", "at_risk": "À risque", "late": "En retard",
               "delivered": "Livré", "delivered_late": "Livré en retard", "not_delivered": "Non livré",
               "cancelled": "Annulé", "unscoped": "À cadrer"},
    },
    "en": {
        "title": "OTD {year}", "squad": "Squad", "jalon": "Milestone", "initiative": "Initiative",
        "planned": "Planned", "committed": "Committed date", "initial": "Initial date",
        "status": "Status", "delivery": "Delivery", "note": "Comment",
        "frozen": "OTD from before the redesign (frozen)", "rate": "OTD rate: {pct} ({on_time} on time out of {due} due)",
        "rate_none": "OTD rate: no OTD due yet", "empty": "No OTD.",
        "confidential": "Confidential document: OTD (bonus).",
        "st": {"on_track": "On track", "at_risk": "At risk", "late": "Late",
               "delivered": "Delivered", "delivered_late": "Delivered late", "not_delivered": "Not delivered",
               "cancelled": "Cancelled", "unscoped": "To be scoped"},
    },
}


def _d(iso: str | None) -> str:
    if not iso:
        return ""
    d = date.fromisoformat(iso[:10])
    return d.strftime("%d/%m/%Y")


def _planned(row: dict) -> str:
    j = row.get("jalon")
    if not j:
        snap = row.get("frozen_snapshot") or {}
        return ", ".join(f"{x['title']} (Q{x['quarter']} {x['year']})" for x in snap.get("jalons", []))
    if j.get("month"):
        return f"{j['month']:02d}/{j['year']}"
    return f"Q{j['quarter']} {j['year']}"


def _rows(rows: list[dict], t: dict) -> list[list[str]]:
    out = []
    for r in rows:
        j = r.get("jalon") or {}
        out.append([
            r.get("squad_name") or "",
            r.get("label") or "",
            j.get("initiative_tag") or "",
            _planned(r),
            _d(r.get("committed_date")),
            _d(r.get("initial_committed_date")),
            t["st"].get(r["status"], r["status"]) + (f" ({t['frozen']})" if r.get("frozen") else ""),
            _d(r.get("declared_on")),
            r.get("declared_note") or r.get("cancel_reason") or "",
        ])
    return out


def _rate_line(rows: list[dict], t: dict) -> str:
    from .status import otd_rate
    rate = otd_rate([r["status"] for r in rows])
    if rate["pct"] is None:
        return t["rate_none"]
    return t["rate"].format(pct=f"{rate['pct']} %", on_time=rate["on_time"], due=rate["due"])


def render(fmt: str, rows: list[dict], year: int, tribe: str | None, lang: str = "fr"):
    """(bytes, media type, extension) of the export, or ValueError for a bad format."""
    t = L["en" if lang == "en" else "fr"]
    head = [t["squad"], t["jalon"], t["initiative"], t["planned"], t["committed"], t["initial"],
            t["status"], t["delivery"], t["note"]]
    body = _rows(rows, t)
    title = t["title"].format(year=year) + (f" : {tribe}" if tribe else "")
    if fmt == "xlsx":
        return _xlsx(title, head, body, _rate_line(rows, t)), \
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "xlsx"
    if fmt == "html":
        return _html(title, head, body, _rate_line(rows, t), t).encode("utf-8"), "text/html; charset=utf-8", "html"
    if fmt == "pptx":
        return _pptx(title, head, body, _rate_line(rows, t), t), \
            "application/vnd.openxmlformats-officedocument.presentationml.presentation", "pptx"
    raise ValueError(fmt)


def _xlsx(title, head, body, rate) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font

    from .sheetsafe import cell_safe
    wb = Workbook()
    ws = wb.active
    ws.title = "OTD"
    ws.append([title])
    ws["A1"].font = Font(bold=True, size=14)
    ws.append([rate])
    ws.append([])
    ws.append(head)
    for c in ws[4]:
        c.font = Font(bold=True)
    for row in body:
        ws.append([cell_safe(v) for v in row])
    for col, width in zip("ABCDEFGHI", (22, 40, 18, 14, 14, 14, 26, 14, 40)):
        ws.column_dimensions[col].width = width
    from .sheetsafe import neutralize_workbook
    neutralize_workbook(wb)   # the title row carries a typed name too
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _html(title, head, body, rate, t) -> str:
    e = html.escape
    rows = "".join("<tr>" + "".join(f"<td>{e(v)}</td>" for v in r) + "</tr>" for r in body)
    table = (f"<table><thead><tr>{''.join(f'<th>{e(h)}</th>' for h in head)}</tr></thead>"
             f"<tbody>{rows}</tbody></table>") if body else f"<p>{e(t['empty'])}</p>"
    return f"""<!doctype html><html><head><meta charset="utf-8"><title>{e(title)}</title>
<style>
body{{font-family:Segoe UI,Arial,sans-serif;color:#1d2433;margin:32px}}
h1{{font-size:22px;margin:0 0 4px}} .muted{{color:#5b6475;font-size:13px}}
table{{border-collapse:collapse;width:100%;margin-top:16px;font-size:13px;table-layout:fixed}}
th,td{{border-bottom:1px solid #d9dde5;padding:6px 8px;text-align:left;vertical-align:top;word-wrap:break-word}}
th{{background:#f2f4f8}}
</style></head><body>
<h1>{e(title)}</h1><div class="muted">{e(rate)}</div><div class="muted">{e(t['confidential'])}</div>
{table}
</body></html>"""


def _pptx(title, head, body, rate, t) -> bytes:
    from pptx import Presentation
    from pptx.util import Inches, Pt

    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    per_slide = 12
    chunks = [body[i:i + per_slide] for i in range(0, len(body), per_slide)] or [[]]
    for n, chunk in enumerate(chunks, 1):
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        box = slide.shapes.add_textbox(Inches(0.5), Inches(0.3), Inches(12.3), Inches(0.9))
        tf = box.text_frame
        tf.text = title + (f" ({n}/{len(chunks)})" if len(chunks) > 1 else "")
        tf.paragraphs[0].runs[0].font.size = Pt(24)
        tf.paragraphs[0].runs[0].font.bold = True
        p = tf.add_paragraph()
        p.text = f"{rate}. {t['confidential']}"
        p.runs[0].font.size = Pt(12)
        if not chunk:
            continue
        cols = [0, 1, 2, 3, 4, 6, 7]   # the slide keeps the columns that read at a glance
        shape = slide.shapes.add_table(len(chunk) + 1, len(cols), Inches(0.5), Inches(1.4),
                                       Inches(12.3), Inches(0.4) * (len(chunk) + 1))
        table = shape.table
        for ci, c in enumerate(cols):
            table.cell(0, ci).text = head[c]
            for ri, row in enumerate(chunk, 1):
                table.cell(ri, ci).text = row[c]
        for r in table.rows:
            for cell in r.cells:
                for para in cell.text_frame.paragraphs:
                    for run in para.runs:
                        run.font.size = Pt(11)
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()
