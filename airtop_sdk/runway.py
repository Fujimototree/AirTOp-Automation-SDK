"""B5 runway dependencies and variable-width wake matrices."""

from .terminal import identity, duration, positive
from .modeling import number


def dependencies(
    batch,
    *,
    airport,
    runway,
    dd_seconds,
    aa_nm,
    da_nm,
    other=None,
    id=None,
    wake_id="DEFAULT_ICAO",
    overrides=(),
    configuration="",
):
    if batch.project.version != "B5":
        raise ValueError("B5 runway tables required")
    other = other or runway
    prefix = identity(id or (runway if runway == other else runway + "_" + other))
    runways = batch.table("Runway")
    for k in (runway, other):
        rows = runways.find("ID", k)
        if len(rows) != 1 or rows[0][runways.columns.index("Airport")] != airport:
            raise ValueError("Missing runway or wrong airport: " + k)
    source = batch.table("WakeTurbulenceSeparation").find("Id", wake_id)
    if len(source) != 1:
        raise ValueError("Expected a single wake category source")
    row = source[0]
    classes = row[4:-1]
    if not classes or int(row[3]) != len(classes) or len(set(classes)) != len(classes):
        raise ValueError("Unknown wake class layout")
    n = len(classes)
    base = duration(dd_seconds)
    matrix = [base] * (n * n)
    edited = set()
    for item in overrides:
        ij = classes.index(item["leader"]) * n + classes.index(item["follower"])
        if ij in edited:
            raise ValueError("Duplicate ordered wake pair")
        edited.add(ij)
        matrix[ij] = duration(item["seconds"])
    wake = batch.table("WakeTurbulenceTimeSeparation")
    if wake.columns != ["Default", "Id", "Comment", "SeparationMatrix"]:
        raise ValueError("Unsupported time matrix header")
    wk, eng = prefix + "_WAKE", prefix + "_ENGINE"
    old = wake.find("Id", wk)
    if len(old) > 1:
        raise ValueError("Ambiguous time matrix")
    record = ["false", wk, "", str(n), *classes, ",".join(matrix)]
    if old:
        old[0][:] = record
    else:
        wake.rows.append(record)
    engine = batch.table("EngineBasedDistanceMatrix")
    engine.upsert("ID", eng, {})
    engine.find("ID", eng)[0][engine.columns.index("EngineBasedDistanceMatrix")] = ",".join(
        [number(positive(da_nm), "NM")] * 9
    )
    dd, aa, da, ad = [prefix + "_" + v for v in ("DD", "AA", "DA", "AD")]
    batch.table("DepAfterDepDependency").upsert(
        "ID",
        dd,
        dict(
            DefaultDependency="Start_TakeOff_After_Start_TakeOff_Separation",
            MinimumSeparationType="Time",
            MinimumTime=base,
            WakeTurbulenceTimeSeparation=wk,
            AircraftBasedListFactor="1.0",
            FrontAircraftAirborne=False,
        ),
    )
    batch.table("ArrAfterArrDependency").upsert(
        "ID",
        aa,
        dict(
            DefaultDependency="Min_Separation_To_Leading_Touch_Down",
            MinimumSeparationType="Distance",
            MinimumDistance=number(positive(aa_nm), "NM"),
            RunwayOccupancyTimeSource="RunwayOccupancyTimeList",
        ),
    )
    batch.table("DepBeforeArrDependency").upsert(
        "ID",
        da,
        dict(
            DefaultDependency="Start_TakeOff_Before_Other_Has_Captured_Rwy",
            SeparationType="Distance",
            CaptureDistanceValues=eng,
            WakeTurbulenceCaptureDistance=wake_id,
            ShortFinalApproachLeg=False,
            AircraftBasedListFactor="1.0",
        ),
    )
    batch.table("DepAfterArrDependency").upsert(
        "ID", ad, dict(DefaultDependency="Start_TakeOff_After_Other_Has_Vacated_Rwy")
    )
    rules = batch.table("RunwayDependency")
    for values in rules.rows:
        fields = dict(zip(rules.columns, values))
        if (
            fields["ID"] != prefix
            and fields["Active"] == "true"
            and (fields["Runway"], fields["ConstrainedByOther"], fields["Configuration"])
            == (runway, other, configuration)
        ):
            raise ValueError("Another active dependency covers this ordered pair and configuration")
    rules.upsert(
        "ID",
        prefix,
        dict(
            Active=True,
            Airport=airport,
            Runway=runway,
            ConstrainedByOther=other,
            Configuration=configuration,
            DepAfterDepFromOther=dd,
            DepBeforeArrToOther=da,
            DepAfterArrToOther=ad,
            ArrAfterArrToOther=aa,
            IsCrossing=False,
            IsCrossingAfterThreshold=False,
            IsOtherCrossingAfterThreshold=False,
        ),
    )
