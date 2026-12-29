"""Configure B5 periodic and event watches, workload and associated adapters."""

from .core import Table
from .terminal import duration, identity
from .traffic import rows_by

STATUS = (
    "DemandLiftOffCount",
    "LiftOffCount",
    "DemandTouchDownCount",
    "TouchDownCount",
    "AverageDepartureGroundDelay",
    "AverageArrivalGroundDelay",
    "AverageSequencingDelay",
)
KEYS = (
    "DEMAND_LIFT_OFF_COUNT",
    "LIFT_OFF_COUNT",
    "DEMAND_TOUCH_DOWN_COUNT",
    "TOUCH_DOWN_COUNT",
    "AVERAGE_DEPARTURE_GROUND_DELAY",
    "AVERAGE_ARRIVAL_GROUND_DELAY",
    "AVERAGE_SEQUENCING_DELAY",
)


def complete_headers(bridge, table, reference=None):
    """Only borrow array definitions from a matching release and column layout."""
    root = bridge.installation("B5")[0] / "resources/airtop/samples"
    headers = {x.split("[")[0] for x in table.comments if "[" in x}
    if reference is None:
        samples = (
            "airport_tma-tracon_arrivals_pointmerge",
            "ground_sample-baseline",
            "airport_tma-tracon_arrivals_reference_arrival_gap_two_runways",
        )
        candidates = (Table(path) for sample in samples for path in (root / sample).rglob(table.path.name))
    else:
        candidates = [reference]
    for other in candidates:
        if other.comments[0] != table.comments[0] or other.columns != table.columns:
            continue
        for line in other.comments:
            key = line.split("[")[0]
            if "[" in line and key not in headers:
                table.comments.append(line)
                headers.add(key)
    required = {
        "Airspace": "#SectorBlockList",
        "FlightPlan": "#WaypointList",
        "ControllerWorkloadSchema": "#WeightedPropertyChangeCountList",
    }
    if table.path.stem in required and required[table.path.stem] not in headers:
        raise ValueError("Missing compound definitions for " + table.path.name)


def adapter(batch, name, **values):
    table = batch.table("AdapterSetting")
    rows = table.find("AdapterName", name)
    if len(rows) != 1:
        raise ValueError("Missing or ambiguous adapter: " + name)
    row = rows[0]
    idx = table.columns.index("Setting")
    fields = row[table.columns.index("FeatureNames")].split()
    cells = row[idx].split(r"\;")
    for field, val in dict(Active="true", **values).items():
        if field not in fields or fields.index(field) >= len(cells):
            raise ValueError(f"Unknown adapter layout {name}.{field}")
        cells[fields.index(field)] = val
    row[idx] = r"\;".join(cells)


def _copy(batch, ref, kind, key, ids):
    table, other = batch.table(kind), ref.table(kind)
    if table.columns != other.columns or table.comments[0] != other.comments[0]:
        raise ValueError("Different reference layout: " + kind)
    complete_headers(batch.project.sdk.bridge, table, other)
    for id in ids:
        if not table.find(key, id):
            rows = other.find(key, id)
            if len(rows) != 1:
                raise ValueError(f"Missing reference {kind}/{id}")
            table.rows.append(rows[0].copy())


def _workload(batch, ref, schema, sectors, period):
    if ref.version != "B5":
        raise ValueError("Choose a B5 reference job with workload settings")
    _copy(batch, ref, "AirspaceType", "ID", ["ES", "ACC"])
    _copy(batch, ref, "ControllerWorkloadSchema", "ID", [schema])
    _copy(batch, ref, "ConflictCondition", "Id", rows_by(ref.table("ConflictCondition"), "Id"))
    _copy(batch, ref, "AircraftCondition", "Id", ["DESCENDING_OR_CLIMBING"])
    config = rows_by(batch.table("ControllerWorkloadSchema"), "ID")[schema]
    parts = set(config["WeightedPropertyChangeCountList"].split(","))
    ids = parts & rows_by(ref.table("ObjectPropertyChangeWatch"), "ID").keys()
    if not ids:
        raise ValueError("The selected workload schema has no matching watches")
    _copy(batch, ref, "ObjectPropertyChangeWatch", "ID", sorted(ids))
    controls = batch.table("ATCSector")
    areas = batch.table("Airspace")
    complete_headers(batch.project.sdk.bridge, areas, ref.table("Airspace"))
    radar = batch.table("RadarController")
    controllers = rows_by(radar, "ID")
    available = rows_by(controls, "ID")
    for sid in sectors or available:
        sector = available[sid]
        aid = sector["Airspace"] or sid
        blocks = sector["SectorBlockList"]
        if not blocks or len(blocks.split(",")) % 3:
            raise ValueError("Expected B5 SectorBlockList: " + sid)
        controls.upsert("ID", sid, dict(Airspace=aid))
        if not areas.find("ID", aid) or not sector["Airspace"]:
            if areas.find("ID", aid):
                raise ValueError("Unlinked Airspace name collision: " + aid)
            areas.upsert("ID", aid, dict(Name=aid, AirspaceType="ES", Generated=False))
        area = areas.find("ID", aid)[0]
        index = areas.columns.index("SectorBlockList")
        if area[index] and area[index] != blocks:
            raise ValueError("Different Airspace bounds: " + aid)
        area[index] = blocks
        areas.upsert("ID", aid, dict(ControllerWorkloadSchema=schema))
        assigned = [k for k, r in controllers.items() if sid in r["ATCSectorList"].split(",")]
        if len(assigned) != 1:
            raise ValueError("Expected one radar controller for " + sid)
        radar.upsert("ID", assigned[0], dict(ControllerWorkloadSchema=schema))
        table = batch.table("AirspaceReport")
        table.upsert(
            "ID",
            aid,
            dict(
                Active=True,
                Airspace=aid,
                UserEditable=False,
                ShowSelectionOnly=False,
                ShowReference=True,
                ByAirspaceStatus=False,
            ),
        )
        table.find("ID", aid)[0][table.columns.index("AirspaceReportDataList")] = "{1," + period + "}"
    for key in ("AIRSPACEREPORTER", "AIRSPACEEVENTWORKLOADADAPTER", "RADARCONTROLLEREVENTWORKLOADADAPTER"):
        adapter(batch, key, StepDuration=period, NumberOfSteps="1")


def _events(batch, airport):
    watches, cond = batch.table("ObjectPropertyChangeWatch"), batch.table("AircraftCondition")
    for tag, phase, field, info in (
        (
            "ARR",
            "RwyDecelerating",
            "DestinationInfo",
            "ARRIVAL_RUNWAY AIRCRAFT_TYPE INITIALFLIGHTPLAN.ROUTING.INITIALAPPROACHFIX TOTAL_FLIGHT_DURATION TOUCH_DOWN_TIME ARRIVAL_AIRPORT SEQUENCING_DELAY FLIGHT_REPORT.EN_ROUTE_DELAY",
        ),
        (
            "DEP",
            "EnRoute",
            "OriginInfo",
            "DEPARTURE_RUNWAY AIRCRAFT_TYPE DEPARTURE_FIX TOTAL_FLIGHT_DURATION LIFTOFFTIME DEPARTURE_AIRPORT RUNWAY_DELAY",
        ),
    ):
        key = airport + "_" + tag + "_INFO"
        exp = f'FlightPlanPhase Is {phase} AND ( InitialFlightPlan.{field} Is "Ⓢ {airport}" )'
        cond.upsert("Id", key, dict(Type="Advanced", UserEditable=True, AndOr="AND", AircraftCondition=exp))
        watches.upsert(
            "ID",
            key,
            dict(
                Active=True,
                UserEditable=True,
                ObjectProperty="AIRCRAFT.FLIGHTPLANPHASE",
                ObjectCondition=key,
                GenerateEvent=False,
                Breakpoint=False,
                ShowListPropertyContent=False,
                GenerateIfEmptyProperty=True,
                UseEnumValueListDisplayFormat=False,
                OutputMode="File",
                **{f"InfoProperty{i}": "AIRCRAFT." + v for i, v in enumerate(info.split(), 1)},
            ),
        )
    for name in ["InitialFlightPlan.Routing.InitialApproachFix", "LiftOffTime"]:
        batch.table("ObjectProperty").upsert(
            "ID",
            "AIRCRAFT." + name.upper(),
            dict(
                Property="Aircraft." + name,
                UserEditable=True,
                Mode="Simple",
                DataType="Aircraft",
                Unit="Default",
                FormulaResultType="None",
            ),
        )
    adapter(batch, "AIRCRAFTGROUNDREPORTADAPTER", ArrivalTaxiStart="TouchDown", DepartureTaxiEnd="LiftOff")


def configure(
    batch,
    *,
    airport,
    watch_id=None,
    step_seconds=3600,
    steps=1,
    watch_seconds=None,
    airspace_only=False,
    reference_id=None,
    workload_schema=None,
    sectors=None,
    workload_seconds=3600,
):
    """Enable explicit report groups. Reuse a named same-version reference for workload/events."""
    p = batch.project
    if p.version != "B5" or len(batch.table("Airport").find("ICAOID", identity(airport))) != 1:
        raise ValueError("Expected one B5 airport")
    if type(steps) is not int or steps < 1:
        raise ValueError("Expected a positive step count")
    if not (watch_id or airspace_only or workload_schema):
        raise ValueError("Select at least one report group")
    ref = p.sdk.project(reference_id) if reference_id else None
    if (workload_schema or airspace_only) and (not ref or ref.version != "B5" or ref.id == p.id):
        raise ValueError("Provide a separate B5 job with the required definitions")
    if watch_id:
        status = batch.table("AirportStatus")
        complete_headers(p.sdk.bridge, status)
        status.upsert(
            "ID",
            airport,
            dict(
                Airport=airport,
                UserEditable=False,
                LiftOffDelayForCount="00:10:00",
                OnBlockDelayForCount="00:10:00",
                RecordPreviousStepsValues=False,
            ),
        )
        values = {}
        props = batch.table("ObjectProperty")
        for index, code, name in zip((1, 2, 3, 4, 9, 10, 11), KEYS, STATUS):
            key = "AIRPORT_STATUS." + code + "_IN_PERIOD"
            values["ObjectProperty" + (str(index) if index > 1 else "")] = key
            if not props.find("ID", key):
                props.upsert(
                    "ID",
                    key,
                    dict(
                        Property="AirportStatus." + name + "InPeriod",
                        UserEditable=False,
                        Mode="Simple",
                        DataType="3DCameraMotionControl",
                        Unit="Default",
                        FormulaResultType="None",
                    ),
                )
        batch.table("ObjectPropertyWatch").upsert(
            "WatchID",
            identity(watch_id),
            dict(
                Active=True,
                TimeStepDuration=duration(step_seconds * steps if watch_seconds is None else watch_seconds),
                GenerateEvent=False,
                ShowListPropertyContent=False,
                UserEditable=True,
                OutputMode="File",
                **values,
            ),
        )
        adapter(
            batch, "AIRPORTSTATUSADAPTER", StepDuration=duration(step_seconds), NumberOfSteps=str(steps)
        )
        for name in (
            "SEQUENCINGDELAYADAPTER",
            "APPROACHSEQUENCINGEVENTREPORTER",
            "NETFLIGHTINDICATORADAPTER",
            "RUNWAYARRIVALANDDEPARTURESEPARATIONREPORTER",
        ):
            adapter(batch, name)
    if workload_schema:
        _workload(batch, ref, workload_schema, sectors, duration(workload_seconds))
    if airspace_only:
        batch.table("Airport").upsert("ICAOID", airport, dict(DisableGround=True))
        _events(batch, airport)
    if workload_schema or airspace_only:
        cw = batch.table("ObjectPropertyChangeWatch")
        ids = {
            v
            for row in cw.rows
            for k, v in zip(cw.columns, row)
            if v and k.startswith(("ObjectProperty", "InfoProperty"))
        }
        _copy(batch, ref, "ObjectProperty", "ID", sorted(ids))
