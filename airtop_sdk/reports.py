"""B5 event reports. Durations are seconds, sample labels are explicit."""

from pathlib import Path
from bisect import bisect_right
from collections import Counter
import re

from .core import Table, split_fields
from .traffic import time_seconds, format_time
from .procedures import geometry
from .outputs import STATUS


def seconds(text):
    if not text:
        return None
    if not re.fullmatch(r"\d+:[0-5]\d:[0-5]\d", text):
        raise ValueError("Unknown duration " + text)
    h, m, s = map(int, text.split(":"))
    return h * 3600 + m * 60 + s


def delay_bins(path, *, airport, day, period_minutes, stamp):
    """Select a complete simulation day. For end labels include next-day midnight."""
    if stamp not in ("start", "end") or period_minutes not in (15, 30, 60):
        raise ValueError("Specify start/end labels and a 15, 30 or 60 minute period")
    table = Table(Path(path))
    step = period_minutes * 60
    start = time_seconds(f"{day} 00:00:00")
    names = [n + "InPeriod" for n in STATUS]
    # Empty intermediate OPW slots can repeat the departure column name.
    indices = [max(i for i, x in enumerate(table.columns) if x == name) for name in names]
    data = {}
    for row in table.rows:
        if (
            row[table.columns.index("AirportStatus" if "AirportStatus" in table.columns else "Airport")]
            != airport
        ):
            continue
        t = time_seconds(row[table.columns.index("Time")]) - (step if stamp == "end" else 0)
        if not start <= t < start + 86400:
            continue
        if t in data or (t - start) % step:
            raise ValueError("Duplicate or misaligned watch sample")
        dp, d, ap, a = [int(row[i]) for i in indices[:4]]
        out, ground, seq = [seconds(row[i]) for i in indices[4:]]
        if min(dp, d, ap, a) < 0 or (d and out is None) or (a and (ground is None or seq is None)):
            raise ValueError("Invalid count or missing delay with movements at " + format_time(t))
        inbound = ground + seq if a else None
        total = (d * out if d else 0) + (a * inbound if a else 0)
        data[t] = dict(
            start=format_time(t),
            dep_plan=dp,
            dep=d,
            arr_plan=ap,
            arr=a,
            dep_s=out,
            ground_s=ground,
            sequencing_s=seq,
            arr_s=inbound,
            total_s=total,
            mean_s=total / (a + d) if a + d else None,
        )
    if len(data) != 86400 // step:
        raise ValueError(f"Incomplete day: {len(data)} bins")
    return [data[t] for t in sorted(data)]


def delay_summary(bins):
    sums = {k: sum(r[k] for r in bins) for k in ("dep_plan", "dep", "arr_plan", "arr", "total_s")}
    n = sums["arr"] + sums["dep"]
    sums["mean_s"] = sums["total_s"] / n if n else None
    return sums


def delay_workbook(path, bins, *, airport_name):
    """Native linked charts, with editable data and Excel time values. Requires [excel]."""
    from openpyxl import Workbook
    from openpyxl.chart import BarChart, LineChart, Reference

    if not bins:
        raise ValueError("No watch samples")
    wb = Workbook()
    ws = wb.active
    ws.title = "流量与延误"
    ws.freeze_panes = "B2"
    ws.append(
        [
            "时段起点",
            "计划离场",
            "实际离场",
            "计划进场",
            "实际进场",
            "离场地面延误",
            "进场地面延误",
            "进场排序延误",
            "平均进场延误",
            "总延误",
            "平均延误",
        ]
    )
    for i, b in enumerate(bins, 2):
        ws.append(
            [
                b["start"].split()[1][:5],
                b["dep_plan"],
                b["dep"],
                b["arr_plan"],
                b["arr"],
                *(None if b[k] is None else b[k] / 86400 for k in ("dep_s", "ground_s", "sequencing_s")),
                f'=IF(E{i}=0,"",G{i}+H{i})',
                f"=C{i}*F{i}+E{i}*SUM(G{i}:H{i})",
                f'=IF(C{i}+E{i}=0,"",J{i}/(C{i}+E{i}))',
            ]
        )
    n = len(bins) + 1
    ws.append(
        [
            "合计",
            *(f"=SUM({c}2:{c}{n})" for c in "BCDE"),
            None,
            None,
            None,
            f'=IF(E{n + 1}=0,"",SUMPRODUCT(E2:E{n},I2:I{n})/E{n + 1})',
            f"=SUM(J2:J{n})",
            f'=IF(C{n + 1}+E{n + 1}=0,"",J{n + 1}/(C{n + 1}+E{n + 1}))',
        ]
    )
    for col in "ABCDEFGHIJK":
        ws.column_dimensions[col].width = 17
    for row in ws.iter_rows(min_row=2, min_col=6, max_col=11):
        for cell in row:
            cell.number_format = "[h]:mm:ss"
    for chart, title, columns, anchor in [
        (BarChart(), "流量分布", (3, 5), "A"),
        (LineChart(), "延误分布", (9, 11), "G"),
    ]:
        chart.title = airport_name + title
        if isinstance(chart, BarChart):
            chart.type, chart.grouping, chart.overlap = "col", "stacked", 100
        else:
            chart.y_axis.numFmt = "[m]:ss"
        for c in columns:
            chart.add_data(Reference(ws, min_col=c, min_row=1, max_row=n), titles_from_data=True)
        chart.set_categories(Reference(ws, min_col=1, min_row=2, max_row=n))
        chart.legend.position = "b"
        chart.width, chart.height = 19, 10
        ws.add_chart(chart, anchor + str(n + 3))
    with Path(path).open("xb") as f:
        wb.save(f)


def sector_summary(path, *, day):
    """Pair sector visits, sweep half-open intervals and report unmatched events."""
    start = time_seconds(f"{day} 00:00:00")
    end = start + 86400
    open_visits, changes, work = {}, Counter(), {}
    spans, errors = [], []
    entries = Counter()
    for line in Path(path).read_text(encoding="utf-8-sig").splitlines():
        fields = split_fields(line)
        if fields[0] not in ("SectorEntry", "SectorExit", "LastStepWorkDuration"):
            continue
        kind, stamp, id = fields[:3]
        t = time_seconds(stamp)
        if kind == "LastStepWorkDuration":
            if start < t <= end:
                work[stamp] = seconds(id)
        elif kind == "SectorEntry":
            if id in open_visits:
                errors.append((id, "duplicate entry", stamp))
                continue
            open_visits[id] = t
            if start <= t < end:
                entries[(t - start) // 3600] += 1
        else:
            a = open_visits.pop(id, None)
            if a is None or a > t:
                errors.append((id, "unmatched exit", stamp))
                continue
            if start <= a < end:
                spans.append(t - a)
            if max(a, start) < min(t, end):
                changes[max(a, start)] += 1
                changes[min(t, end)] -= 1
    errors.extend((id, "missing exit", format_time(t)) for id, t in open_visits.items())
    active = peak = 0
    for t in sorted(changes):
        active += changes[t]
        peak = max(peak, active)
    return dict(
        entries=sum(entries.values()),
        hourly_entries=[entries[h] for h in range(24)],
        mean_visit_s=sum(spans) / len(spans) if spans else None,
        peak_simultaneous=peak,
        workload_by_end_s=work,
        unmatched=errors,
    )


def trajectory_segment(record, start_field, stop_field):
    """Interpolate event endpoints within B5's 10-cell trajectory profile."""
    fields = record["Profile"].split("]", 1)[0].removesuffix(",").split(",")
    count = int(fields[1])
    if len(fields) < 2 + count * 10 or any(fields[2 + count * 10 :]):
        raise ValueError("Unsupported trajectory profile")
    pts = [
        (float(fields[i]) / 1000, *map(float, fields[i + 2].split()))
        for i in range(2, 2 + 10 * count, 10)
        if fields[i + 2]
    ]
    times = [p[0] for p in pts]
    lo, hi = (
        time_seconds(record[k]) - time_seconds(record["BeginTime"]) for k in (start_field, stop_field)
    )
    if not pts or times != sorted(times) or not times[0] <= lo < hi <= times[-1] + 1:
        raise ValueError("Events outside ordered trajectory")

    def interp(t):
        i = bisect_right(times, t) - 1
        if i == len(pts) - 1:
            return pts[i][1:]
        a, x, y = pts[i]
        b, u, v = pts[i + 1]
        f = (t - a) / (b - a)
        return (x + ((u - x + 180) % 360 - 180) * f + 180) % 360 - 180, y + (v - y) * f

    xy = [interp(lo), *(p[1:] for p in pts if lo < p[0] < hi), interp(hi)]
    coords = [dict(lat=y, lon=x) for x, y in xy]
    return dict(
        duration_s=hi - lo,
        distance_nm=sum(geometry(a, b)[0] for a, b in zip(coords, coords[1:])),
        points=coords,
    )
