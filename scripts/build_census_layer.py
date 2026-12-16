"""Build urbanlens/public/census2011_wards.json.gz from the 2011 Census BBMP ward layer.

Source: https://github.com/suvajit/opendata/tree/master/BBMP/data (CC BY-SA 3.0),
Census of India 2011 Primary Census Abstract merged with the 198 BBMP ward polygons.

Usage:
    python scripts/build_census_layer.py path/to/BBMPwards.geojson

Geometry is simplified with Douglas-Peucker at ~10 m in a metric projection so the
bundle stays small. Attribute values are copied unchanged.
"""
import gzip
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from urbanlens.geo import to_utm, from_utm  # noqa: E402


def simplify(ring, tolerance=10.0):
    pts = [to_utm(lat, lon) for lon, lat in ring]
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        a, b = stack.pop()
        (ax, ay), (bx, by) = pts[a], pts[b]
        dx, dy = bx - ax, by - ay
        norm = (dx * dx + dy * dy) ** 0.5 or 1e-9
        far, idx = 0.0, None
        for i in range(a + 1, b):
            px, py = pts[i]
            d = abs(dy * (px - ax) - dx * (py - ay)) / norm
            if d > far:
                far, idx = d, i
        if idx is not None and far > tolerance:
            keep[idx] = True
            stack += [(a, idx), (idx, b)]
    out = [[round(lon, 6), round(lat, 6)] for (lon, lat), k in zip(ring, keep) if k]
    return out if len(out) >= 4 else [[round(x, 6), round(y, 6)] for x, y in ring]


def main(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    rows = []
    for f in data["features"]:
        p, g = f["properties"], f["geometry"]
        polys = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
        polys = [[simplify(r) for r in poly] for poly in polys]
        xs = [x for poly in polys for x, _ in poly[0]]
        ys = [y for poly in polys for _, y in poly[0]]
        rows.append(dict(
            ward_no=int(p["WARD_NO"]), name=p["WARD_NAME"], population=int(p["POP_TOTAL"]),
            households=int(p["TOT_HH"]), workers=int(p["POP_WORK"]), literate=int(p["POP_LIT"]),
            area_km2=float(p["AREA_SQ_KM"]), bbox=[min(xs), min(ys), max(xs), max(ys)], polygons=polys))
    rows.sort(key=lambda r: r["ward_no"])
    out = ROOT / "urbanlens" / "public" / "census2011_wards.json.gz"
    with gzip.open(out, "wt", encoding="utf-8") as fh:
        json.dump(rows, fh, separators=(",", ":"))
    print(f"{len(rows)} wards, population {sum(r['population'] for r in rows):,} -> {out}")


if __name__ == "__main__":
    main(sys.argv[1])
