"""PDF and CSV reports for the intelligence modules (ReportLab)."""
from __future__ import annotations

import csv
from datetime import datetime, timezone
from io import BytesIO, StringIO
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

GREEN = colors.HexColor("#0a684f")
SS = getSampleStyleSheet()
H1 = ParagraphStyle("h1", parent=SS["Title"], fontSize=18, textColor=colors.HexColor("#152d35"), alignment=0)
H2 = ParagraphStyle("h2", parent=SS["Heading2"], fontSize=12.5, textColor=GREEN, spaceBefore=10)
BODY = ParagraphStyle("b", parent=SS["BodyText"], fontSize=9, leading=12.5)
SMALL = ParagraphStyle("s", parent=BODY, fontSize=7.6, leading=10, textColor=colors.HexColor("#536a67"))
CELL = ParagraphStyle("c", parent=BODY, fontSize=8, leading=10)


def P(text, style=BODY):
    return Paragraph(escape(str(text)), style)


def table(rows, widths=None, header=True):
    data = [[P(c, CELL) if not isinstance(c, Paragraph) else c for c in r] for r in rows]
    t = Table(data, colWidths=widths, repeatRows=1 if header else 0)
    st = [("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#cfdcd5")), ("VALIGN", (0, 0), (-1, -1), "TOP"),
          ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]
    if header:
        st += [("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e7f2ec"))]
    t.setStyle(TableStyle(st))
    return t


def fmt(v, suffix=""):
    return "—" if v is None else f"{v}{suffix}"


def _doc(title, story):
    buf = BytesIO()
    stamp = datetime.now(timezone.utc).strftime("%d %b %Y %H:%M UTC")

    def footer(c, d):
        c.saveState()
        c.setFont("Helvetica", 7)
        c.setFillColor(colors.HexColor("#6b7f7b"))
        c.drawString(15 * mm, 9 * mm, f"UrbanLens · {title} · generated {stamp} · ratings 0-10 · screening evidence, verify on site")
        c.drawRightString(195 * mm, 9 * mm, f"Page {d.page}")
        c.restoreState()
    SimpleDocTemplate(buf, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=15 * mm,
                      bottomMargin=16 * mm, title=title, author="UrbanLens").build(story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()


def _assessment_sections(a, story):
    r = a["result"]
    adj = a["risk_adjusted"]
    story.append(table([["Rating", "Value"],
                        [r["label"], f"{fmt(a['score'], '/10')} · {a['band']['label']}"],
                        ["Risk-adjusted rating", fmt(adj["score"], "/10") + (f" (capped: {adj['reason']})" if adj["capped"] else "")],
                        ["Data confidence (separate indicator)", f"{fmt(a['confidence']['score'], '/10')} · {a['confidence']['level']}"],
                        ["Data coverage", f"{round(r['coverage'] * 100)}% of weighted indicators" + (" · provisional" if r["provisional"] else "")]],
                       [70 * mm, 110 * mm]))
    story.append(P("Why this score?", H2))
    story.append(P(a["explanation"]["summary"]))
    story.append(table([["Parameter", "Weight", "Score", "Contribution", "Coverage"]] +
                       [[p["name"], f"{p['weight']}% → {p['effective_weight']}%", fmt(p["score"], "/10"),
                         fmt(p["contribution"]), f"{round(p['coverage'] * 100)}%"] for p in r["parameters"]],
                       [70 * mm, 30 * mm, 25 * mm, 28 * mm, 25 * mm]))
    story.append(P("Contribution = effective weight × score; contributions sum to the overall rating. Parameters without enough data are excluded and their weight redistributed.", SMALL))
    ex = a["explanation"]
    if ex["positives"]:
        story.append(P("Positive factors", H2))
        for p in ex["positives"]:
            story.append(P(f"• {p['name']} ({p['score']}/10). {p['strongest'] or ''}"))
    if ex["negatives"]:
        story.append(P("Factors reducing the rating", H2))
        for p in ex["negatives"]:
            story.append(P(f"• {p['name']} ({p['score']}/10). {p['weakest'] or ''}"))
    if ex["insufficient"] or ex["partial"]:
        story.append(P("Insufficient or partial data", H2))
        for p in ex["insufficient"]:
            story.append(P(f"• {p['name']}: not scored. Missing: {', '.join(p['missing'])}"))
        for p in ex["partial"]:
            story.append(P(f"• {p['name']}: scored without {', '.join(p['missing'])}"))
    story.append(P("Indicator detail", H2))
    rows = [["Parameter", "Indicator", "Value", "Score"]]
    for p in r["parameters"]:
        for i in p["indicators"]:
            v = i["value"]
            rows.append([p["name"], i["label"], "unavailable" if v is None else f"{round(v, 1):g} {i['unit']}", fmt(i["score"])])
    story.append(table(rows, [45 * mm, 80 * mm, 35 * mm, 20 * mm]))
    story.append(P("Risk screening", H2))
    story.append(table([["Indicator", "Level", "Basis", "Evidence"]] +
                       [[i["name"], i["level"] or "Unavailable", i["basis_label"], i["evidence"]] for i in a["risk"]["items"]],
                       [40 * mm, 22 * mm, 33 * mm, 85 * mm]))
    story.append(P(a["risk"]["note"], SMALL))
    if ex["improvements"]:
        story.append(P("What could improve suitability (hypothetical, re-scored)", H2))
        for i in ex["improvements"]:
            story.append(P(f"• {i['name']}: {i['change'] or 'no single-site change modelled'} — {i['note']}"))
    story.append(P("Nearest facilities", H2))
    story.append(table([["Category", "Name", "Distance"]] + [[n["category"], n["name"], f"{n['metres']} m"] for n in a["nearby"][:20]],
                       [40 * mm, 110 * mm, 30 * mm]))
    story.append(P("Recommended precautions", H2))
    for p in a["precautions"]:
        story.append(P("• " + p))
    story.append(P("Data confidence and sources", H2))
    c = a["confidence"]
    story.append(table([["Dataset", "Confidence", "Recency", "Coverage here"]] +
                       [[k, fmt(v["score"], "/10"), v["components"]["recency"], v["components"]["coverage"]] for k, v in c["datasets"].items()],
                       [60 * mm, 40 * mm, 40 * mm, 40 * mm]))
    if c["outdated"]:
        story.append(P("Outdated datasets: " + "; ".join(f"{d['name']} (updated {d['updated']})" for d in c["outdated"]), SMALL))
    story.append(P(c["note"], SMALL))


def assessment_pdf(a):
    kind = "Residential" if a["kind"] == "residential" else "Commercial"
    title = f"{kind} Location Intelligence Report"
    loc = a["location"]
    story = [P(title, H1), P(f"{loc['name']} · {loc['lat']:.5f} N, {loc['lon']:.5f} E" +
                              (f" · Ward {loc['ward']['number']} {loc['ward']['name']} ({loc['ward']['corporation']})" if loc.get("ward") else "")),
             Spacer(1, 6)]
    if a["kind"] == "commercial":
        r = a["result"]
        o = r["opportunity"]
        pop_yr = (a.get("population_provenance") or {}).get("year") or 2025
        story.append(table([["Business category", r["category_name"]],
                            ["Market opportunity indicator", f"{fmt(o['score'], '/10')} · {o['label']}"],
                            ["Competition level", r["competition_level"]["note"]],
                            [f"Customer catchment ({pop_yr})", f"{fmt(a['features'].get('pop.r1000'))} residents within 1 km"]],
                           [60 * mm, 120 * mm], header=False))
        story.append(P(o["note"], SMALL))
        comp = a.get("competitors_nearby", {})
        if comp.get("competitors"):
            story.append(P("Nearest competitors", H2))
            story.append(table([["Name", "Category", "Distance"]] + [[c["name"], c["category"], f"{c['metres']} m"] for c in comp["competitors"][:15]],
                               [100 * mm, 45 * mm, 35 * mm]))
        if comp.get("complementary"):
            story.append(P("Complementary businesses within 500 m", H2))
            story.append(table([["Name", "Category", "Distance"]] + [[c["name"], c["category"], f"{c['metres']} m"] for c in comp["complementary"][:15]],
                               [100 * mm, 45 * mm, 35 * mm]))
    _assessment_sections(a, story)
    return _doc(title, story)


def comparison_pdf(cmp):
    story = [P("Location Comparison Report", H1),
             P(f"Business category: {cmp['category']}. All ratings out of 10; risk-adjusted values shown."), Spacer(1, 6)]
    locs = cmp["locations"]
    head = ["Indicator"] + [l["name"] for l in locs]
    rows = [head,
            ["Residential (risk-adjusted)"] + [fmt(l["residential"]["risk_adjusted"]["score"]) for l in locs],
            ["Commercial (risk-adjusted)"] + [fmt(l["commercial"]["risk_adjusted"]["score"]) for l in locs],
            ["Market opportunity"] + [fmt(l["commercial"]["result"]["opportunity"]["score"]) for l in locs],
            ["Data confidence"] + [fmt(l["residential"]["confidence"]["score"]) for l in locs],
            ["Overall risk"] + [l["residential"]["risk"]["overall"] or "—" for l in locs]]
    for p in locs[0]["residential"]["result"]["parameters"]:
        rows.append([p["name"]] + [fmt(next(x["score"] for x in l["residential"]["result"]["parameters"] if x["key"] == p["key"])) for l in locs])
    story.append(table(rows))
    story.append(P("Winners by comparison mode", H2))
    story.append(table([["Mode", "Highest"]] + [[w["label"], (w["winner"] or "—") + (" (tie)" if w["tie"] else "")] for w in cmp["winners"].values()]))
    return _doc("Location Comparison Report", story)


def opportunity_pdf(name, o):
    story = [P("Business Opportunity Report", H1), P(name), Spacer(1, 6),
             table([["Rank", "Business", "Suitability", "Opportunity", "Competition", "Coverage"]] +
                   [[i + 1, r["name"], fmt(r["risk_adjusted"], "/10"), fmt(r["opportunity"]["score"], "/10"),
                     r["competition"]["level"], f"{round(r['coverage'] * 100)}%"] for i, r in enumerate(o["ranked"])]),
             P(o["note"], SMALL)]
    if o["insufficient"]:
        story.append(P("Not ranked (insufficient data): " + ", ".join(r["name"] for r in o["insufficient"])))
    return _doc("Business Opportunity Report", story)


def grid_pdf(layer, best_rows, category):
    story = [P("Grid Suitability Report", H1),
             P(f"{len(layer['cells'])} cells of {layer['cell_m']} m (EPSG:32643). Layer: {layer['label']}. Category: {category}."),
             table([["Statistic", "Value"], ["Minimum", fmt(layer["stats"]["min"])], ["Maximum", fmt(layer["stats"]["max"])],
                    ["Cells with data", layer["stats"]["count"]], ["Cells without data", layer["stats"]["missing"]]]),
             P("Best-scoring cells", H2),
             table([["Cell", "Ward", "Residential", "Commercial", "Flood index", "Population"]] +
                   [[r["id"], r["ward"], fmt(r["residential_adjusted"]), fmt(r["commercial"]), fmt(r["flood"]), fmt(r["population"])]
                    for r in best_rows])]
    return _doc("Grid Suitability Report", story)


def scenario_pdf(sim):
    story = [P("Scenario Simulation Report — HYPOTHETICAL", H1),
             P(f"{sim['location']['name']} · {sim['kind']}" + (f" · {sim['category_name']}" if sim.get("category_name") else "")),
             P("These results are hypothetical. They re-run the scoring model with changed inputs and are not predictions.", SMALL),
             table([["", "Original", "Simulated", "Change"],
                    ["Rating", fmt(sim["original"]["score"]), fmt(sim["simulated"]["score"]), fmt(sim["delta"])],
                    ["Risk-adjusted", fmt(sim["original"]["risk_adjusted"]), fmt(sim["simulated"]["risk_adjusted"]), fmt(sim["delta_adjusted"])]]),
             P("Scenarios applied", H2)] + [P("• " + s) for s in sim["applied"]] + \
            [P("Parameter changes", H2),
             table([["Parameter", "Original", "Simulated", "Change"]] +
                   [[c["name"], fmt(c["original"]), fmt(c["simulated"]), fmt(c["delta"])] for c in sim["changes"]])] + \
            ([P("Notes", H2)] + [P("• " + n) for n in sim["notes"]] if sim["notes"] else [])
    return _doc("Scenario Simulation Report", story)


def rows_csv(header, rows, name):
    out = StringIO()
    w = csv.writer(out)
    w.writerow(header)
    for r in rows:
        w.writerow(["'" + c if isinstance(c, str) and c[:1] in "=+-@" else c for c in r])
    return "﻿" + out.getvalue()
