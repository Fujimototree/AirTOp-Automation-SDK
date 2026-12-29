"""Adapt a timetable with explicit corridor and procedure assignments."""

from collections import Counter, defaultdict
from pathlib import Path
import csv

from .core import Table
from .traffic import time_seconds, rows_by


def validate_rotations(flights):
    rotations = defaultdict(list)
    for flight in flights:
        rotations[flight["registration"]].append(flight)
    for registration, group in rotations.items():
        if len(group) < 2:
            continue
        group.sort(key=lambda x: time_seconds(x["start_time"]))
        stations = set()
        for v in group:
            if (
                v["phase"] == "enroute"
                or bool(v.get("origin_airport")) == bool(v.get("destination_airport"))
                or (v["phase"] == "arrival" and v.get("reference_time") != "Arrival")
            ):
                raise ValueError("Use single-station ARR/DEP references for " + registration)
            stations.add(v.get("origin_airport") or v.get("destination_airport"))
        if len(stations) != 1 or len({f["aircraft_type"].upper() for f in group}) != 1:
            raise ValueError("Inconsistent station or type for " + registration)
        for a, b in zip(group, group[1:]):
            if a["phase"] == b["phase"] or time_seconds(a["start_time"]) >= time_seconds(b["start_time"]):
                raise ValueError("Non-alternating or simultaneous movements for " + registration)
    return len(rotations)


def adapt(
    rows,
    *,
    source,
    airport,
    runway,
    bindings,
    mode,
    aircraft_types=None,
    rename_duplicates=False,
    simulation_window=None,
):
    """bindings[oldRouting] is a list of (newRouting, SID or initial ApproachLeg).
    The chronological round robin is stable; CSV order is retained separately.
    """
    from .traffic import SCHEDULE_SCHEMA, Draft202012Validator

    rows = list(rows)
    counters, seen = Counter(), set()
    exported, flights = [None] * len(rows), []
    reserved = {row["callsign"] for row in rows}

    def parse(row):
        incoming = row["destin"] == source
        if (
            (row["origin"] == source) == incoming
            or bool(row["ArrTime"]) != incoming
            or bool(row["DepTime"]) == incoming
        ):
            raise ValueError("Expected one movement at source for " + row["callsign"])
        stamp = row["ArrTime"] or row["DepTime"]
        if " " not in stamp:
            raise ValueError("Supply an explicit AirTOp day for " + row["callsign"])
        day, clock = stamp.split()
        stamp = day + " " + ":".join(f"{int(x):02}" for x in clock.split(":"))
        return time_seconds(stamp), incoming, stamp

    for i, row in sorted(enumerate(rows), key=lambda v: parse(v[1])[0]):
        _, incoming, stamp = parse(row)
        old = row["routingID"]
        choices = bindings.get(old)
        if not choices:
            raise ValueError(f"Missing corridor assignment: {old} (row {i + 2})")
        rid, procedure = choices[counters[old] % len(choices)]
        counters[old] += 1
        if not procedure:
            raise ValueError("Supply an explicit procedure for " + old)
        original = callsign = row["callsign"]
        if callsign in seen:
            if not rename_duplicates:
                raise ValueError("Duplicate callsign: " + callsign)
            suffix = 2
            while f"{original}_{suffix}" in seen | reserved:
                suffix += 1
            callsign = f"{original}_{suffix}"
        seen.add(callsign)
        code = (aircraft_types or {}).get(row["AircraftType"], row["AircraftType"])
        note = " ".join((original, row["AircraftType"], old))
        flight = dict(
            callsign=callsign,
            registration=row["AircraftRegistration"],
            aircraft_type=code,
            phase="arrival" if incoming else "departure",
            start_time=stamp,
            reference_time="Arrival" if incoming else "Departure",
            routing_id=rid,
            requested_flight_level="FL" + str(row["REL"]).removeprefix("FL"),
            comment=row.get("comment", ""),
            source_note=note,
        )
        if incoming:
            flight.update(destination_airport=airport, arrival_runway=runway, approach_leg_id=procedure)
        else:
            flight.update(origin_airport=airport, departure_runway=runway, sid_id=procedure)
        flights.append(flight)
        designator = runway.removeprefix(airport + "_")
        exported[i] = dict(
            row,
            DepTime="" if incoming else stamp,
            ArrTime=stamp if incoming else "",
            callsign=callsign,
            AircraftType=code,
            origin="" if incoming else airport,
            destin=airport if incoming else "",
            routingID=rid,
            SecondComment=note,
            DepRwy="" if incoming else designator,
            ArrRwy=designator if incoming else "",
        )
    schedule = dict(schema_version="1.0", mode=mode, flights=flights, allow_rotations=True)
    if simulation_window:
        schedule["simulation_window"] = simulation_window
    Draft202012Validator(SCHEDULE_SCHEMA).validate(schedule)
    validate_rotations(flights)
    return schedule, exported


def read_csv(path, *, encoding="utf-8-sig"):
    with Path(path).open(encoding=encoding, newline="") as f:
        return list(csv.DictReader(f))


def write_csv(path, rows):
    if not rows:
        raise ValueError("Empty timetable")
    with Path(path).open("x", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def apply_estimates(batch, sbm):
    """Use explicit matching V3 estimates; preserve planned reference times."""
    flights = batch.table("FlightPlan")
    old = rows_by(flights, "Callsign")
    estimates = rows_by(Table(Path(sbm)), "Callsign")
    if set(old) != set(estimates) or not old:
        raise ValueError("SBM and plan callsigns differ or are empty")
    names = (
        "ArrivalTime",
        "EstimatedOffBlockTime",
        "EstimatedTimeAtRunwayEntry",
        "EstimatedStartTakeOffRollTime",
        "EstimatedTakeOffTime",
        "EstimatedTaxiingDuration",
    )
    for callsign, info in estimates.items():
        plan = old[callsign]
        reference = {"Arrival": "ArrivalTime", "Departure": "EstimatedOffBlockTime"}[plan["ReferenceTime"]]
        if (
            info["Aircraft"] != plan["Aircraft"]
            or not info[reference]
            or plan["ReferenceTimeValue"] != info[reference]
        ):
            raise ValueError("Different aircraft or reference time for " + callsign)
        flights.upsert(
            "Callsign",
            callsign,
            {"DepartureTime": info["EstimatedOffBlockTime"], **{key: info[key] for key in names}},
        )
