"""B5 terminal procedures. Builders return ordinary plan_native changes."""

import math
import re

from .airspace import coordinate, destination, geometry
from .approach_encoding import parse_connections, split_cells
from .modeling import location, number
from .project_lock import project_lock
from .traffic import rows_by


def identity(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_#.-]{1,100}", value):
        raise ValueError(f"Invalid identifier {value!r}")
    return value


def duration(seconds):
    if type(seconds) is not int or seconds <= 0:
        raise ValueError("Expected positive whole seconds")
    return f"{seconds // 3600:02}:{seconds // 60 % 60:02}:{seconds % 60:02}"


def positive(value):
    if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
        raise ValueError("Expected a finite positive number")
    return value


def change(kind, key, fields, **raw):
    return dict(object_type=kind, key_field="ID", object_id=identity(key), fields=fields, raw_fields=raw)


def waypoint(airport, id, point, *, comment="", wpt_type=None):
    raw = {} if wpt_type is None else {"WPTType": wpt_type}
    return change(
        "Waypoint",
        id,
        {
            "Airport": identity(airport),
            "2DLocation": location(coordinate(point)),
            "UserEditable": True,
            "Comment": comment,
        },
        **raw,
    )


def sid(airport, runway, id, legs, *, rnav, active=True):
    """One ordered list per SID. Pass explicit course_deg/theta_deg per local encoding."""
    if not legs:
        raise ValueError("SID needs legs")
    changes, ids = [], []
    for i, spec in enumerate(legs, 1):
        values = dict(spec)
        leg_id = identity(values.pop("id", f"{id}_{i:02}"))
        fix = identity(values.pop("fix"))
        path = values.pop("path")
        fly = values.pop("fly_type")
        turn = values.pop("turn", "None")
        if (
            path not in ("CF", "TF", "DF")
            or fly not in ("FlyBy", "FlyOver")
            or turn not in ("Left", "Right", "None")
        ):
            raise ValueError("Expected CF/TF/DF, FlyBy/FlyOver and explicit turn side")
        low, high = values.pop("min_m", None), values.pop("max_m", None)
        if low is not None and high is not None and low > high:
            raise ValueError("Inverted altitude limits")
        theta, course = values.pop("theta_deg", None), values.pop("course_deg", None)
        if path == "CF" and theta is None and course is None:
            raise ValueError("CF requires explicit encoded track")
        if any(x is not None and not 0 <= x <= 360 for x in (theta, course)):
            raise ValueError("Course outside [0,360]")
        speed = values.pop("max_kt", None)
        if values or leg_id in ids:
            raise ValueError(f"Duplicate leg or unknown fields: {leg_id} {values}")
        fields = dict(
            SIDLegType=path,
            Waypoint=fix,
            PointFlyType=fly,
            TurnDirection=turn,
            MinAltitude=number(low, "m"),
            MaxAltitude=number(high, "m"),
            MaxSpeed=number(positive(speed), "kt") if speed is not None else "",
            Theta=number(theta, "°"),
            Course=number(course, "°"),
            KeepHeadingWhileInRunwaySafetyZone=False,
        )
        changes.append(change("SIDLeg", leg_id, fields))
        ids.append(leg_id)
    changes.append(
        change(
            "SID",
            id,
            dict(Name=id, Airport=identity(airport), RNAV=rnav, Active=active, DepartureFix=fix),
            RunwayList=identity(runway),
            SIDLegList=",".join(ids),
        )
    )
    return changes


def routing(airport, gate, direction, external, *, id=None):
    if direction not in ("ARR", "DEP") or len({airport, gate, external}) != 3:
        raise ValueError("Use distinct endpoints and ARR or DEP")
    nodes = [identity(x) for x in (airport, gate, external)]
    if direction == "ARR":
        nodes.reverse()
    return change("Routing", id or f"{airport}_{gate}_{direction}", dict(Structure=" ".join(nodes)))


def holding(
    id,
    fix,
    *,
    course_deg,
    turn,
    min_m,
    max_m,
    magnetic_deg,
    seconds=None,
    length_nm=None,
    max_kt=None,
    atc_offset_m=None,
):
    if not 0 <= course_deg <= 360 or turn not in ("Left", "Right") or min_m > max_m:
        raise ValueError("Invalid inbound course, turn or levels")
    if (seconds is None) == (length_nm is None):
        raise ValueError("Supply one time or distance")
    if atc_offset_m is not None:
        chosen = min_m + positive(atc_offset_m)
        if chosen >= max_m:
            raise ValueError("ALT by ATC level must be below the upper bound")
        min_m = max_m = chosen
    return change(
        "Holding",
        id,
        dict(
            Active=True,
            Waypoint=identity(fix),
            LegCourse=number(course_deg, "°"),
            TurnDirection=turn,
            MagneticDeviation=magnetic_deg,
            MinAltitude=number(min_m, "m"),
            MaxAltitude=number(max_m, "m"),
            LegLength=duration(seconds) if seconds is not None else number(positive(length_nm), "NM"),
            MaxSpeed="" if max_kt is None else number(positive(max_kt), "kt"),
            UserEditable=True,
            CheckHoldingDistance="25NM",
            AllocateAltitudeAtHoldingBeforeArrivalAtIAFTimeDuration="00:10:00",
            AbsorbDelayInSingleHolding=True,
            DoNotLeaveEarlier=False,
        ),
    )


def plan_terminal(project, *, airport, waypoints=(), departures=(), corridors=(), holdings=()):
    """Compile one or several independent steps into a single native preview."""
    if project.version != "B5":
        raise ValueError("Terminal builder requires B5")
    with project_lock(project.directory):
        points = rows_by(project.table("Waypoint"), "ID")
        by_id, routes = {}, {}

        def add(item):
            key = item["object_type"], item["object_id"]
            if key in by_id:
                raise ValueError(f"Duplicate object {key}")
            by_id[key] = item

        for spec in waypoints:
            w = waypoint(airport, **spec)
            if spec["id"] in points:
                before = points[spec["id"]]
                if (
                    before.get("Airport") not in ("", airport)
                    or geometry(coordinate(before["2DLocation"]), coordinate(spec["point"]))[0] > 0.0001
                ):
                    raise ValueError(
                        "Existing waypoint has different coordinates or airport: " + spec["id"]
                    )
                if "comment" not in spec:
                    del w["fields"]["Comment"]
            if spec["id"] not in points and not w["raw_fields"]:
                w["raw_fields"]["WPTType"] = ",".join(["true"] + ["false"] * 19)
            add(w)
            points[spec["id"]] = points.get(spec["id"], {}) | w["fields"] | w["raw_fields"]
        if departures:
            runways = rows_by(project.table("Runway"), "ID")
            owners = {}
            for owner, row in rows_by(project.table("SID"), "ID").items():
                for leg in row["SIDLegList"].split(","):
                    owners.setdefault(leg, set()).add(owner)
            for spec in departures:
                if runways.get(spec["runway"], {}).get("Airport") != airport:
                    raise ValueError("Wrong airport or unknown runway")
                for item in sid(airport, **spec):
                    if item["object_type"] == "SIDLeg" and owners.get(item["object_id"], set()) - {
                        spec["id"]
                    }:
                        raise ValueError("SIDLeg belongs to another departure")
                    add(item)
        for spec in corridors:
            options = dict(spec)
            gate, direction = options.pop("gate"), options.pop("direction")
            key = (gate, direction)
            if key in routes:
                if spec != routes[key]:
                    raise ValueError(f"Conflicting corridor definitions {key}")
                continue
            routes[key] = spec
            external = options.pop("external", None)
            if gate not in points:
                raise ValueError(f"Unknown gate {gate}")
            if external is None:
                external = options.pop("external_id", f"EXT_{gate}_{direction}")
                inside = points[options.pop("inner")]["2DLocation"]
                g = coordinate(points[gate]["2DLocation"])
                dist, bearing = geometry(g, coordinate(inside))
                if dist < 1e-6:
                    raise ValueError("Cannot derive a bearing from coincident points")
                out = destination(
                    g, bearing + 180 + options.pop("offset_deg", 0), positive(options.pop("distance_nm"))
                )
                w = waypoint(
                    airport,
                    external,
                    out,
                    comment="Model connector only",
                    wpt_type=points[gate].get("WPTType"),
                )
                if external in points and points[external]["2DLocation"] != w["fields"]["2DLocation"]:
                    raise ValueError("Connector would overwrite a different waypoint")
                add(w)
            elif external not in points:
                raise ValueError("Missing external waypoint")
            add(routing(airport, gate, direction, external, **options))
        for spec in holdings:
            add(holding(**spec))
        return project.plan(by_id.values())


def read_network(project, *, entries=None, auxiliary=()):
    """Rebuild the saved approach graph for route_audit, retaining vectoring and constraints."""
    legs, incoming, used = [], set(), set()
    for key, row in rows_by(project.table("ApproachLeg"), "ID").items():
        cells = split_cells(row["WaypointList"])
        if len(cells) % 4 or len(cells) < 8:
            raise ValueError("Unknown WaypointList layout: " + key)
        ids = cells[::4]
        edges = parse_connections(row["ToLegList"])
        used.update(ids)
        incoming.update(e["leg_id"] for e in edges)
        legs.append(
            dict(
                id=key,
                fix_ids=ids,
                runway_id=row["ToRunway"] or None,
                successors=edges,
                restrictions=[cells[i : i + 4] for i in range(0, len(cells), 4)],
            )
        )
    pts = rows_by(project.table("Waypoint"), "ID")
    fixes = [
        dict(
            id=k,
            location=coordinate(pts[k]["2DLocation"]),
            role="auxiliary" if k in auxiliary else "published",
        )
        for k in sorted(used)
    ]
    roots = [l["id"] for l in legs if l["id"] not in incoming]
    return dict(legs=legs, fixes=fixes, entry_leg_ids=roots if entries is None else list(entries))
