"""Projection and planar geometry helpers.

All area and grid calculations use WGS 84 / UTM zone 43N (EPSG:32643), the
standard metric projection covering Bengaluru (central meridian 75° E). The
forward and inverse transforms use Krüger's series (Karney 2011 form), which is
accurate to well under a millimetre inside the zone. Tests compare the output
with pyproj when it is installed.
"""
from __future__ import annotations

import math
from typing import Iterable, Sequence

A = 6378137.0
F = 1 / 298.257223563
K0 = 0.9996
LON0 = math.radians(75.0)
FALSE_E = 500000.0

_n = F / (2 - F)
_A = A / (1 + _n) * (1 + _n**2 / 4 + _n**4 / 64)
_alpha = (_n / 2 - 2 * _n**2 / 3 + 5 * _n**3 / 16,
          13 * _n**2 / 48 - 3 * _n**3 / 5,
          61 * _n**3 / 240)
_beta = (_n / 2 - 2 * _n**2 / 3 + 37 * _n**3 / 96,
         _n**2 / 48 + _n**3 / 15,
         17 * _n**3 / 480)
_delta = (2 * _n - 2 * _n**2 / 3 - 2 * _n**3,
          7 * _n**2 / 3 - 8 * _n**3 / 5,
          56 * _n**3 / 15)
_e = math.sqrt(F * (2 - F))


def to_utm(lat: float, lon: float) -> tuple[float, float]:
    """Return (easting, northing) in metres for EPSG:32643."""
    phi, lam = math.radians(lat), math.radians(lon) - LON0
    t = math.sinh(math.atanh(math.sin(phi)) - _e * math.atanh(_e * math.sin(phi)))
    xi_p = math.atan2(t, math.cos(lam))
    eta_p = math.atanh(math.sin(lam) / math.sqrt(1 + t * t))
    xi, eta = xi_p, eta_p
    for j, a in enumerate(_alpha, 1):
        xi += a * math.sin(2 * j * xi_p) * math.cosh(2 * j * eta_p)
        eta += a * math.cos(2 * j * xi_p) * math.sinh(2 * j * eta_p)
    return FALSE_E + K0 * _A * eta, K0 * _A * xi


def from_utm(x: float, y: float) -> tuple[float, float]:
    """Return (lat, lon) in degrees for EPSG:32643 metres."""
    xi = y / (K0 * _A)
    eta = (x - FALSE_E) / (K0 * _A)
    xi_p, eta_p = xi, eta
    for j, b in enumerate(_beta, 1):
        xi_p -= b * math.sin(2 * j * xi) * math.cosh(2 * j * eta)
        eta_p -= b * math.cos(2 * j * xi) * math.sinh(2 * j * eta)
    chi = math.asin(math.sin(xi_p) / math.cosh(eta_p))
    phi = chi + sum(d * math.sin(2 * j * chi) for j, d in enumerate(_delta, 1))
    lam = math.atan2(math.sinh(eta_p), math.cos(xi_p))
    return math.degrees(phi), math.degrees(lam + LON0)


def haversine(lat1, lon1, lat2, lon2):
    a = (math.sin(math.radians(lat2 - lat1) / 2) ** 2 + math.cos(math.radians(lat1))
         * math.cos(math.radians(lat2)) * math.sin(math.radians(lon2 - lon1) / 2) ** 2)
    return 12742000 * math.asin(min(1, math.sqrt(a)))


# --- planar polygons (lists of (x, y) in metres) ---------------------------------

def ring_area(ring: Sequence[tuple[float, float]]) -> float:
    if len(ring) < 3:
        return 0.0
    s = 0.0
    for (x1, y1), (x2, y2) in zip(ring, list(ring[1:]) + [ring[0]]):
        s += x1 * y2 - x2 * y1
    return abs(s) / 2


def clip_convex(subject: Sequence[tuple[float, float]], clip: Sequence[tuple[float, float]]):
    """Sutherland-Hodgman: clip any simple polygon by a convex polygon (CCW)."""
    out = list(subject)
    if out and out[0] == out[-1]:
        out = out[:-1]
    n = len(clip)
    for i in range(n):
        ax, ay = clip[i]
        bx, by = clip[(i + 1) % n]
        inp, out = out, []
        if not inp:
            break
        inside = lambda p: (bx - ax) * (p[1] - ay) - (by - ay) * (p[0] - ax) >= 0  # noqa: E731
        prev = inp[-1]
        for cur in inp:
            if inside(cur):
                if not inside(prev):
                    out.append(_intersect(prev, cur, (ax, ay), (bx, by)))
                out.append(cur)
            elif inside(prev):
                out.append(_intersect(prev, cur, (ax, ay), (bx, by)))
            prev = cur
    return out


def _intersect(p, q, a, b):
    (x1, y1), (x2, y2), (x3, y3), (x4, y4) = p, q, a, b
    den = (x1 - x2) * (y3 - y4) - (y1 - y2) * (x3 - x4)
    if abs(den) < 1e-12:
        return q
    t = ((x1 - x3) * (y3 - y4) - (y1 - y3) * (x3 - x4)) / den
    return x1 + t * (x2 - x1), y1 + t * (y2 - y1)


def overlap_area(polygon_rings: Sequence[Sequence[tuple[float, float]]], convex) -> float:
    """Area of (outer ring minus holes) intersected with a convex polygon."""
    if not polygon_rings:
        return 0.0
    area = ring_area(clip_convex(polygon_rings[0], convex)) if len(polygon_rings[0]) >= 3 else 0.0
    for hole in polygon_rings[1:]:
        if len(hole) >= 3:
            area -= ring_area(clip_convex(hole, convex))
    return max(0.0, area)


def circle(x: float, y: float, r: float, sides: int = 48):
    return [(x + r * math.cos(2 * math.pi * i / sides), y + r * math.sin(2 * math.pi * i / sides))
            for i in range(sides)]


def square(x0: float, y0: float, size: float):
    return [(x0, y0), (x0 + size, y0), (x0 + size, y0 + size), (x0, y0 + size)]


def point_in_ring(x: float, y: float, ring) -> bool:
    inside = False
    px, py = ring[-1]
    for cx, cy in ring:
        if (cy > y) != (py > y) and x < (px - cx) * (y - cy) / (py - cy) + cx:
            inside = not inside
        px, py = cx, cy
    return inside


def point_in_polygon(x, y, rings) -> bool:
    return point_in_ring(x, y, rings[0]) and not any(point_in_ring(x, y, h) for h in rings[1:])


def segment_distance(px, py, line: Sequence[tuple[float, float]]) -> float:
    best = float("inf")
    for (ax, ay), (bx, by) in zip(line, line[1:]):
        dx, dy = bx - ax, by - ay
        den = dx * dx + dy * dy
        t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / den)) if den else 0.0
        best = min(best, math.hypot(px - ax - t * dx, py - ay - t * dy))
    return best


class PointIndex:
    """Uniform-grid spatial index over projected points (metres)."""

    def __init__(self, rows: Iterable[dict], cell: float = 500.0):
        self.cell = cell
        self.buckets: dict[tuple[int, int], list[dict]] = {}
        self.size = 0
        for row in rows:
            x, y = row["_xy"] if "_xy" in row else to_utm(row["lat"], row["lon"])
            row["_xy"] = (x, y)
            self.buckets.setdefault((int(x // cell), int(y // cell)), []).append(row)
            self.size += 1

    def within(self, x: float, y: float, radius: float):
        c = self.cell
        r = int(radius // c) + 1
        cx, cy = int(x // c), int(y // c)
        r2 = radius * radius
        for i in range(cx - r, cx + r + 1):
            for j in range(cy - r, cy + r + 1):
                for row in self.buckets.get((i, j), ()):
                    rx, ry = row["_xy"]
                    d2 = (rx - x) ** 2 + (ry - y) ** 2
                    if d2 <= r2:
                        yield row, math.sqrt(d2)

    def nearest(self, x: float, y: float, limit: float = 8000.0):
        """Nearest point and its distance, searched in expanding rings up to limit."""
        c = self.cell
        cx, cy = int(x // c), int(y // c)
        best, best_d = None, float("inf")
        ring = 0
        while ring * c <= limit + c:
            for i in range(cx - ring, cx + ring + 1):
                for j in range(cy - ring, cy + ring + 1):
                    if max(abs(i - cx), abs(j - cy)) != ring:
                        continue
                    for row in self.buckets.get((i, j), ()):
                        rx, ry = row["_xy"]
                        d = math.hypot(rx - x, ry - y)
                        if d < best_d:
                            best, best_d = row, d
            # once something is found, one more ring guarantees correctness
            if best is not None and best_d <= ring * c:
                break
            ring += 1
        if best is None or best_d > limit:
            return None, None
        return best, best_d
