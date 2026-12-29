"""Local geometry in decimal degrees. Bearings are true, distances are NM."""

import math
import re

from .procedures import geometry, parse_airtop_coordinate


def coordinate(point):
    if isinstance(point, str):
        point = parse_airtop_coordinate(point)
    lat, lon = point["lat"], point["lon"]
    if not -90 <= lat <= 90 or not -180 <= lon <= 180:
        raise ValueError("Coordinate outside latitude/longitude bounds")
    return {"lat": lat, "lon": lon}


def destination(origin, bearing_deg, distance_nm):
    p = coordinate(origin)
    if not math.isfinite(distance_nm) or distance_nm < 0:
        raise ValueError("Expected a nonnegative distance")
    lat, lon, az = map(math.radians, (p["lat"], p["lon"], bearing_deg))
    d = distance_nm * 1852 / 6371008.8
    y = math.asin(math.sin(lat) * math.cos(d) + math.cos(lat) * math.sin(d) * math.cos(az))
    x = lon + math.atan2(
        math.sin(az) * math.sin(d) * math.cos(lat), math.cos(d) - math.sin(lat) * math.sin(y)
    )
    return coordinate(dict(lat=math.degrees(y), lon=(math.degrees(x) + 180) % 360 - 180))


def arc(center, radius_nm, start_deg, sweep_deg, *, step_deg=2):
    """Signed sweep: positive clockwise. A full circle omits the repeated endpoint."""
    if not (0 < step_deg <= 90 and 0 < abs(sweep_deg) <= 360 and radius_nm > 0):
        raise ValueError("Invalid arc")
    n = math.ceil(abs(sweep_deg) / step_deg)
    if n > 100000:
        raise ValueError("Too many arc samples")
    return [
        destination(center, start_deg + sweep_deg * i / n, radius_nm)
        for i in range(n + (abs(sweep_deg) < 360))
    ]


def turn_points(start, end, *, inbound_deg, turn, count):
    """Interior points on a local circular arc tangent to an explicit inbound bearing."""
    a, b = coordinate(start), coordinate(end)
    distance, bearing = geometry(a, b)
    if turn not in ("Right", "Left") or not 1 <= count <= 1000 or distance < 1e-6:
        raise ValueError("Check turn side, point count and chord")
    sign = 1 if turn == "Right" else -1
    angle = (sign * (bearing - inbound_deg)) % 360
    if not 0.01 < angle < 179.99:
        raise ValueError("No usable tangent arc on this side; supply chart geometry")
    radius = distance / (2 * math.sin(math.radians(angle)))
    return [
        destination(
            a,
            inbound_deg + sign * angle * i / (count + 1),
            2 * radius * math.sin(math.radians(angle * i / (count + 1))),
        )
        for i in range(1, count + 1)
    ]


def rectangle(points, *, margin_nm):
    pts = [coordinate(p) for p in points]
    if not pts or not margin_nm > 0:
        raise ValueError("Provide vertices and a positive margin")
    xs, ys = [p["lon"] for p in pts], [p["lat"] for p in pts]
    dy = math.degrees(margin_nm * 1852 / 6371008.8)
    lo, hi = min(ys) - dy, max(ys) + dy
    if max(abs(lo), abs(hi)) >= 90:
        raise ValueError("Polar rectangle requires explicit bounds")
    dx = dy / math.cos(math.radians(max(abs(lo), abs(hi))))
    left, right = min(xs) - dx, max(xs) + dx
    if right - left >= 180:
        raise ValueError("Split polygons at the dateline")
    return [coordinate(dict(lat=y, lon=x)) for x, y in [(left, lo), (right, lo), (right, hi), (left, hi)]]


def block(id, polygon_id, low_m, high_m, *, lateral_nm=None, vertical_ft=None):
    if low_m >= high_m:
        raise ValueError("Empty altitude interval")
    b = dict(id=id, polygon_id=polygon_id, min_altitude_m=low_m, max_altitude_m=high_m)
    if lateral_nm is not None:
        b["min_lateral_nm"] = lateral_nm
    if vertical_ft is not None:
        b["min_vertical_ft"] = vertical_ft
    return b


def sector(id, *, include, exclude=(), capacity, controller_id):
    if isinstance(include, str) or isinstance(exclude, str):
        raise ValueError("Pass lists of block IDs")
    entries = [dict(id=k, operation=op) for op, ids in (("Out", exclude), ("In", include)) for k in ids]
    if not any(v["operation"] == "In" for v in entries) or len({v["id"] for v in entries}) != len(entries):
        raise ValueError("Supply distinct blocks with at least one In")
    return dict(id=id, controller_id=controller_id, capacity=capacity, blocks=entries)


def _inside(p, polygon):
    x, y = p["lon"], p["lat"]
    inside = False
    for a, b in zip(polygon, polygon[1:] + polygon[:1]):
        x1, y1, x2, y2 = a["lon"], a["lat"], b["lon"], b["lat"]
        if abs(x1 - x2) > 180:
            raise ValueError("Dateline crossings must be split")
        if (
            min(x1, x2) <= x <= max(x1, x2)
            and min(y1, y2) <= y <= max(y1, y2)
            and abs((x - x1) * (y2 - y1) - (y - y1) * (x2 - x1)) < 1e-12
        ):
            raise ValueError("Sample is on a boundary; sample each side separately")
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def vertical(point, *, polygons, blocks, sectors):
    """Sample one column in a local lon/lat model. Intervals are [low, high)."""
    p = coordinate(point)
    areas = {v["id"]: _inside(p, [coordinate(x) for x in v["points"]]) for v in polygons}
    if not blocks or len(areas) != len(polygons) or len({b["id"] for b in blocks}) != len(blocks):
        raise ValueError("Missing blocks or duplicate IDs")
    if len({s["id"] for s in sectors}) != len(sectors):
        raise ValueError("Duplicate sector")
    if any(b["min_altitude_m"] >= b["max_altitude_m"] for b in blocks):
        raise ValueError("Invalid altitude interval")
    levels = sorted({b[key] for b in blocks for key in ("min_altitude_m", "max_altitude_m")})
    ids = {b["id"] for b in blocks}
    rules = {}
    for s in sectors:
        inc, exc = ({r["id"] for r in s["blocks"] if r["operation"] == op} for op in ("In", "Out"))
        if not inc or not (inc | exc) <= ids or len(inc | exc) != len(s["blocks"]):
            raise ValueError("Invalid block list in " + s["id"])
        rules[s["id"]] = inc, exc
    result = []
    for lo, hi in zip(levels, levels[1:]):
        active = {
            b["id"]
            for b in blocks
            if areas[b["polygon_id"]] and b["min_altitude_m"] <= lo < b["max_altitude_m"]
        }
        owners = [k for k, (inc, exc) in rules.items() if inc & active and not exc & active]
        result.append(
            dict(
                low_m=lo,
                high_m=hi,
                blocks=sorted(active),
                owners=owners,
                status="hole" if not owners else "single" if len(owners) == 1 else "overlap",
            )
        )
    return result


def read_sectors(project):
    """Decode metric B5 input tables; don't guess inclusive endpoints or flight levels."""
    from .traffic import rows_by

    def records(name):
        return rows_by(project.table(name), "ID").values()

    def metres(value):
        if not re.fullmatch(r"-?\d+(?:\.\d+)?m", value):
            raise ValueError("Expected explicit metres: " + value)
        return float(value[:-1])

    polygons = [dict(id=r["ID"], points=r["LocationList"].split(",")) for r in records("Polygon")]
    blocks = [
        block(r["ID"], r["Polygon"], metres(r["MinAltitude"]), metres(r["MaxAltitude"]))
        for r in records("SectorBlock")
    ]
    sectors = []
    for row in records("ATCSector"):
        cells = row["SectorBlockList"].split(",")
        if len(cells) % 3 or any(cells[2::3]):
            raise ValueError("Only unconditional SectorBlockLists are supported")
        sectors.append(
            dict(id=row["ID"], blocks=[dict(id=k, operation=op) for k, op in zip(cells[::3], cells[1::3])])
        )
    return dict(polygons=polygons, blocks=blocks, sectors=sectors)
