"""Printable area evidence, buyer checks and complete facility directory."""

from collections import defaultdict
from io import BytesIO
from pathlib import Path
import re
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (CondPageBreak, Flowable, LongTable, PageBreak, Paragraph,
                                SimpleDocTemplate, Spacer, TableStyle)

from .analysis import now
from .public_data import OSM

INK = colors.HexColor("#19333c")
GREEN = colors.HexColor("#0a6752")
MUTED = colors.HexColor("#516761")
LINE = colors.HexColor("#dce8e2")
PALE = colors.HexColor("#edf5f0")
pdfmetrics.registerFont(TTFont("Kannada", str(Path(__file__).with_name("fonts") / "NotoSansKannada.ttf")))

def markup(text):
    escaped = escape(str(text))
    return re.sub(r"[\u0c80-\u0cff]+",lambda match:f'<font name="Kannada">{match[0]}</font>',escaped)


STYLES = {
    "body": ParagraphStyle("body", fontName="Helvetica", fontSize=9.4, leading=14, textColor=INK, spaceAfter=7),
    "small": ParagraphStyle("small", fontName="Helvetica", fontSize=8, leading=11, textColor=MUTED, spaceAfter=6),
    "cell": ParagraphStyle("cell", fontName="Helvetica", fontSize=8.3, leading=11, textColor=INK),
    "head": ParagraphStyle("head", fontName="Helvetica-Bold", fontSize=8.2, leading=11, textColor=colors.white),
    "title": ParagraphStyle("title", fontName="Helvetica-Bold", fontSize=32, leading=35, textColor=INK, spaceAfter=9),
    "h1": ParagraphStyle("h1", fontName="Helvetica-Bold", fontSize=17, leading=21, textColor=GREEN, spaceAfter=8, spaceBefore=10, keepWithNext=True),
    "h2": ParagraphStyle("h2", fontName="Helvetica-Bold", fontSize=10, leading=13, textColor=INK, spaceAfter=4, spaceBefore=10, keepWithNext=True),
}

def p(text, style="body"):
    return Paragraph(markup(text), STYLES[style])

def link(title, url, style="small"):
    return Paragraph(f'<link href="{escape(url)}" color="#0a6752">{markup(title)}</link>', STYLES[style])

def table(headers, rows, widths):
    cells = [[p(h, "head") for h in headers]]
    for row in rows:
        cells.append([value if isinstance(value, Paragraph) else p(value, "cell") for value in row])
    result = LongTable(cells, colWidths=widths, repeatRows=1, hAlign="LEFT")
    result.setStyle(TableStyle([
        ("BACKGROUND", (0,0), (-1,0), GREEN),
        ("ROWBACKGROUNDS", (0,1), (-1,-1), [PALE, colors.white]),
        ("VALIGN", (0,0), (-1,-1), "TOP"),
        ("LEFTPADDING", (0,0), (-1,-1), 8),
        ("RIGHTPADDING", (0,0), (-1,-1), 8),
        ("TOPPADDING", (0,0), (-1,-1), 6),
        ("BOTTOMPADDING", (0,0), (-1,-1), 6),
        ("LINEBELOW", (0,-1), (-1,-1), .4, LINE),
    ]))
    return result

def metres(value):
    if value is None:
        return "Unavailable"
    return f"{value:,} m"

def place_url(lat, lon):
    return f"https://www.openstreetmap.org/?mlat={lat}&mlon={lon}#map=18/{lat}/{lon}"

class StudyDiagram(Flowable):
    """Schematic map drawn from the same coordinate layers as the dashboard."""
    def __init__(self, data):
        super().__init__()
        self.data = data
        self.width, self.height = 491, 184

    def draw(self):
        c = self.canv
        d = self.data
        a = d["area"]
        c.setFillColor(PALE)
        c.roundRect(0,0,self.width,self.height,7,stroke=0,fill=1)
        cx, cy = 205, 91
        def xy(lat,lon):
            return (cx+(lon-a["lon"])*3650,cy+(lat-a["lat"])*3750)
        c.setStrokeColor(LINE)
        for x in range(18,366,18):
            c.line(x,12,x,172)
        for y in range(12,173,18):
            c.line(17,y,370,y)
        c.setDash(4,3)
        c.setStrokeColor(GREEN)
        c.circle(cx,cy,50)
        c.setDash()
        c.saveState()
        clip=c.beginPath()
        clip.rect(17,12,353,160)
        c.clipPath(clip,stroke=0,fill=0)
        for drain in d["civic"]["drains"]:
            c.setStrokeColor(colors.HexColor("#3b87a7"))
            path = c.beginPath()
            for idx,(lon,lat) in enumerate(drain["line"]):
                point = xy(lat,lon)
                path.moveTo(*point) if idx==0 else path.lineTo(*point)
            c.drawPath(path)
        for point in d["points"]:
            c.setFillColor(GREEN)
            c.circle(*xy(point["lat"],point["lon"]),1.6,stroke=0,fill=1)
        for point in d["civic"]["flood"]:
            c.setFillColor(colors.HexColor("#ae572e"))
            c.circle(*xy(point["lat"],point["lon"]),3.2,stroke=0,fill=1)
        c.setFillColor(INK)
        c.circle(cx,cy,3.2,stroke=0,fill=1)
        c.restoreState()
        c.setFillColor(INK)
        c.setFont("Helvetica-Bold",8)
        c.drawString(386,154,"NORTH ↑")
        c.setFont("Helvetica",8)
        for y, label in [(122,"Study point + radius"),(107,"Named facilities"),(92,"Published flood points"),(77,"Mapped storm drains")]:
            c.drawString(381,y,label)

def frame(canvas, doc):
    w,h=A4
    canvas.setStrokeColor(LINE)
    canvas.line(52,h-43,w-52,h-43)
    canvas.line(52,42,w-52,42)
    canvas.setFillColor(GREEN)
    canvas.setFont("Helvetica-Bold",8)
    canvas.drawString(52,h-31,"URBANLENS  /  BENGALURU")
    canvas.setFillColor(MUTED)
    canvas.setFont("Helvetica",8)
    canvas.drawRightString(w-52,h-31,"HOME BUYER BRIEF")
    canvas.drawString(52,29,"Public-data study  |  Confirm parcel-level records with the issuing authority")
    canvas.drawRightString(w-52,29,str(doc.page))

def make_pdf(d):
    a = d["area"]
    civic = d["civic"]
    ward = civic["ward"]
    points = defaultdict(list)
    for row in d["points"]:
        points[row["category"]].append(row)
    ward_text = f'{ward["corporation"]} corporation, ward {ward["number"]}: {ward["name"]}' if ward else "Outside the bundled GBA ward polygons"
    floods = sum(row["metres"]<=1500 for row in civic["flood"])
    roads = d["infrastructure"]["road_km"]
    out = BytesIO()
    doc = SimpleDocTemplate(out,pagesize=A4,leftMargin=46,rightMargin=46,topMargin=58,bottomMargin=53,
                            title=f'UrbanLens Buyer Brief - {a["name"]}',author="UrbanLens")
    story = [
        p("PROPERTY LOCATION AND NEIGHBOURHOOD EVIDENCE","small"),
        p(a["name"],"title"),
        p(f'{a["lat"]:.6f}° N, {a["lon"]:.6f}° E  |  1.5 km study radius  |  Prepared {now()[:10]}'),
        p(ward_text), link("Open study point in OpenStreetMap",place_url(a["lat"],a["lon"])),
        Spacer(1,4), StudyDiagram(d), Spacer(1,8),
        p("What the public data shows","h1"),
        table(["Indicator","Finding"],[
            ("Named facilities in radius",f'{len(d["points"]):,}' if d["available"] else "No matches in the local snapshot"),
            ("Nearest metro / bus stop within 5 km",f'{metres(d["infrastructure"]["metro"])} / {metres(d["infrastructure"]["bus"])}'),
            ("Closest mapped BWSSB water line",metres(civic["water"][0]["metres"] if civic["water"] else None)),
            ("Mapped road length and density",f'{roads} km / {d["infrastructure"]["road_density"]} km per sq km' if roads is not None else "Fetch a locality snapshot to compute road metrics"),
            ("Published flood points",f'{floods} within 1.5 km; {len(civic["flood"])} within 3 km'),
            ("Closest mapped primary / secondary drain",
             f'{metres(next((r["metres"] for r in civic["drains"] if r["kind"]=="primary"),None))} / '
             f'{metres(next((r["metres"] for r in civic["drains"] if r["kind"]=="secondary"),None))}'),
        ],[233,258]),
        Spacer(1,9),
        p("Scope","h2"),
        p("Distances are straight line from the selected point. The map is schematic. Facility counts reflect named OpenStreetMap records and depend on source coverage. Flood point and drain proximity help select what to verify at the property.","small"),
        p(d["source"] + (f' | Source date {d["source_date"][:10]}' if d["source_date"] else ""),"small"),
        PageBreak(),
        p("Everyday access","h1"),
        p("Closest mapped facility by category within 1.5 km. The directory provides each named place and its recorded address or coordinates."),
        table(["Category","Closest named facility","Distance","Count"],
              [(cat,points[cat][0]["name"] if points[cat] else "No named match",
                metres(points[cat][0]["metres"]) if points[cat] else "-",
                n if n is not None else "-") for cat,n in d["counts"].items()],[128,233,70,60]),
        CondPageBreak(120),
        p("Essential services near the study point","h1"),
        p("The nearest mapped records for these categories are searched up to 5 km. Entries inside 1.5 km also appear in the directory."),
        table(["Service","Mapped place","Distance"],
              [(cat,link(row["name"],place_url(row["lat"],row["lon"]),"cell"),metres(row["metres"]))
               for cat,row in d["access"].items() if row] or [("Coverage","No matches","-")],[150,255,86]),
        p("Flood and drainage records","h1"),
        p("These are published BBMP / KSRSAC records within 3 km. A count of zero indicates no match in the included dataset. Verify drainage and flood history at the plot and on the approach road."),
    ]
    if civic["flood"]:
        story.append(table(["Location","Record category","Distance"],
            [(link(f'{r["name"]} ({r["lat"]:.5f}, {r["lon"]:.5f})',place_url(r["lat"],r["lon"]),"cell"),
              r["category"],metres(r["metres"])) for r in civic["flood"]],[235,176,80]))
    else:
        story.append(p("No published points in the search radius.","small"))
    story += [
        link("BBMP / KSRSAC flood datasets via OpenCity",civic["flood_url"]),
        link("Storm-drain map and provenance",civic["drain_url"]),
        p("Water and air observations","h1"),
        p(f'Closest mapped BWSSB line: {metres(civic["water"][0]["metres"] if civic["water"] else None)}. Verify water and sewer connections for the property, service frequency and bills.'),
        link("BWSSB water supply maps via OpenCity",civic["water_url"]),
        table(["Monitoring station","AQI reading","Observation as listed","Distance"],
              [(r["name"]+" ("+r["agency"]+")",r["aqi"],r["observed"],metres(r["metres"]))
               for r in civic["air"]],[177,66,156,92]),
        p("These are historical readings at the listed monitors. The plot may experience different conditions.","small"),
        link("Bengaluru Smart City station feed",civic["air_url"]),
        PageBreak(), p("Parcel verification checklist","h1"),
        p("Use the survey number, site number and project ID when requesting records. Mark a check after reviewing the documents for the exact property."),
    ]
    for item in d["buyer"]:
        story.extend([p("[ ]  "+item["title"],"h2"),p(item["task"]),link(item["agency"],item["url"])])
        if item["secondary"]:
            story.append(link("Additional official portal",item["secondary"]))
    story += [p("Cost worksheet","h1"),table(["Cost item","Enter amount (INR)"],
        [(label,"__________________") for label in (
            "Agreed price","Duty, registration and legal costs","Immediate works and connections",
            "Annual maintenance and utilities","Estimated first-year cash cost")],[320,171]),
        p("Local community reports","h1")]
    if d["issues"]:
        story.append(table(["Date and category","Unverified report"],
                     [(r["created"][:10]+" | "+r["category"],r["description"]) for r in d["issues"]],[166,325]))
    else:
        story.append(p("No community reports submitted to this installation.","small"))
    story += [p("Sources and coverage","h1"),link("OpenStreetMap contributors / ODbL",OSM)]
    if ward:
        story += [link("GBA ward and corporation lookup",ward["url"]),link("GBA 369-ward boundary dataset",ward["dataset"])]
    story += [p("Geometries are simplified for display and proximity screening. Confirm current legal boundaries, zoning, utility eligibility, title and project filings with the issuing agencies.","small")]
    if d["points"]:
        story += [PageBreak(),p("Named facility directory","h1"),
                  p("All named records in the selected study radius. Click a location to open its mapped pin. Address fields are reproduced where published. Coordinates are provided for each entry.")]
        for cat, group in points.items():
            story.append(p(f"{cat}  /  {len(group)}","h2"))
            rows=[]
            for row in group:
                loc=f'{row["lat"]:.5f}, {row["lon"]:.5f}'
                text=(row.get("address") or "Address unavailable") + " | " + loc
                rows.append((row["name"],link(text,place_url(row["lat"],row["lon"]),"cell"),metres(row["metres"])))
            story.append(table(["Name","Published address or mapped position","Distance"],rows,[155,266,70]))
    doc.build(story,onFirstPage=frame,onLaterPages=frame)
    return out.getvalue()
