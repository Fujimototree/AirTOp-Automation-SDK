"""Portable SDK / legacy API / optional MCP checks. No installation or network needed."""

from pathlib import Path
import tempfile
import unittest
import importlib.util
import os
from unittest.mock import patch

from airtop_sdk import AirTOp, Bridge, Table, airspace, terminal, schedule, reports
from airtop_sdk.core import write_json
from airtop_sdk.approach_encoding import encode_connections, parse_connections
from airtop_sdk.traffic import verify_approach_binding


class GeometryTests(unittest.TestCase):
    def test_geodesic_sampling(self):
        origin = airspace.coordinate("S 33 00 00 W 072 00 00")
        pts = airspace.arc(origin, 15, 0, 360, step_deg=10)
        self.assertEqual(len(pts), 36)
        for p in pts:
            self.assertAlmostEqual(airspace.geometry(origin, p)[0], 15)
        box = airspace.rectangle(pts, margin_nm=3)
        self.assertLess(box[0]["lat"], min(p["lat"] for p in pts))
        self.assertGreater(box[2]["lon"], max(p["lon"] for p in pts))

    def test_tangent_arc_not_linear_split(self):
        a, b = dict(lat=0, lon=0), dict(lat=0, lon=0.1)
        curve = airspace.turn_points(a, b, inbound_deg=0, turn="Right", count=3)
        self.assertAlmostEqual(curve[1]["lat"], 0.05, places=5)
        self.assertNotIn(a, curve)
        self.assertNotIn(b, curve)

    def test_nested_and_stacked_owners(self):
        point = dict(lat=20, lon=100)
        polygons = [dict(id="P", points=airspace.arc(point, 20, 0, 360))]
        blocks = [
            airspace.block("A", "P", 0, 7000, lateral_nm=4, vertical_ft=900),
            airspace.block("B", "P", 1500, 4200),
        ]
        sectors = [
            airspace.sector("LOW", include=["B"], capacity=9, controller_id="L"),
            airspace.sector("REST", include=["A"], exclude=["B"], capacity=22, controller_id="R"),
        ]

        def owners():
            return airspace.vertical(point, polygons=polygons, blocks=blocks, sectors=sectors)

        self.assertEqual([r["owners"] for r in owners()], [["REST"], ["LOW"], ["REST"]])
        sectors[1]["blocks"].pop(0)
        self.assertEqual(owners()[1]["status"], "overlap")
        sectors.pop()
        self.assertEqual(owners()[0]["status"], "hole")
        with self.assertRaisesRegex(ValueError, "boundary"):
            airspace.vertical(polygons[0]["points"][0], polygons=polygons, blocks=blocks, sectors=sectors)


class TerminalTests(unittest.TestCase):
    def test_sid_keeps_independent_constraints(self):
        legs = [
            dict(fix="A", path="CF", theta_deg=92, fly_type="FlyOver"),
            dict(fix="B", path="DF", turn="Right", fly_type="FlyBy", min_m=1500, max_kt=200),
        ]
        a, b, s = terminal.sid("APT", "R09", "D1", legs, rnav=True)
        self.assertEqual(a["fields"]["Theta"], "92°")
        self.assertEqual(b["fields"]["TurnDirection"], "Right")
        self.assertEqual(b["fields"]["MaxSpeed"], "200kt")
        self.assertEqual(s["raw_fields"]["SIDLegList"], "D1_01,D1_02")
        self.assertEqual(s["fields"]["DepartureFix"], "B")
        self.assertNotEqual(
            terminal.sid("APT", "R09", "D2", legs, rnav=True)[0]["object_id"], a["object_id"]
        )

    def test_two_directions(self):
        for side, structure in [("DEP", "AP G E"), ("ARR", "E G AP")]:
            self.assertEqual(terminal.routing("AP", "G", side, "E")["fields"]["Structure"], structure)

    def test_holding_requires_explicit_alternative(self):
        opts = dict(course_deg=250, turn="Left", min_m=2000, max_m=2300, magnetic_deg=-4, seconds=90)
        with self.assertRaisesRegex(ValueError, "below"):
            terminal.holding("H", "FIX", atc_offset_m=300, **opts)
        h = terminal.holding("H", "FIX", atc_offset_m=200, **opts)
        self.assertEqual(h["fields"]["MaxAltitude"], "2200m")
        self.assertEqual(h["fields"]["LegLength"], "00:01:30")

    def test_vectoring_binding(self):
        edge = dict(leg_id="F", vectoring=dict(from_transition_wpt="P", to_transition_wpt="Q"))
        raw = encode_connections("B5", [edge], width=17)
        self.assertEqual(parse_connections(raw)[0]["manoeuvre"], "Vectoring")
        records = {"A": dict(WaypointList="P,,,,"), "F": dict(WaypointList="Q,,,,", ToRunway="R")}
        self.assertEqual(verify_approach_binding("A", "R", records, {"A": raw}), ["A", "F"])
        with self.assertRaises(ValueError):
            verify_approach_binding("A", "R", records, {"A": raw.replace(",P,", ",X,")})


class ScheduleTests(unittest.TestCase):
    def test_csv_order_and_midnight(self):
        f = dict(callsign="AB", AircraftRegistration="REG", AircraftType="A", REL="100")
        dep = dict(f, origin="OLD", destin="", DepTime="2 1:00:0", ArrTime="", routingID="OUT")
        arr = dict(f, origin="", destin="OLD", DepTime="", ArrTime="1 23:30:0", routingID="IN")
        bindings = dict(OUT=[("R1", "S1")], IN=[("R2", "L1")])
        args = dict(
            source="OLD",
            airport="NEW",
            runway="NEW_23",
            mode="replace",
            bindings=bindings,
            rename_duplicates=True,
        )
        plan, rows = schedule.adapt([dep, arr], **args)
        self.assertEqual(rows[0]["DepTime"], "2 01:00:00")
        self.assertEqual(rows[0]["callsign"], "AB_2")
        self.assertEqual(plan["flights"][0]["reference_time"], "Arrival")
        self.assertEqual(dep["origin"], "OLD")
        with self.assertRaisesRegex(ValueError, "alternating"):
            schedule.adapt([dep, dep], **args)
        with self.assertRaisesRegex(ValueError, "Missing corridor"):
            schedule.adapt([dict(dep, routingID="BAD")], **args)


class FileTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        folder = self.root / "airport"
        (folder / "report/events").mkdir(parents=True)
        (folder / "report/events/raw.csv").write_text("generated")
        (folder / "report/AirspaceReport.csv").write_text("#Header:report\n#ID\n#LineCount=0\n")
        (folder / "Airport.csv").write_text("#Header:airport\n#ICAOID Name\n#LineCount=1\nAAA;Old\n")
        self.prj = self.root / "airport.prj"
        self.prj.write_text("AirTOp.Version=2.3.29B5\nprojectrootdirectory=./airport\n")
        meta = self.root / "resources/airtop/metadata"
        meta.mkdir(parents=True)
        (meta / "versioninfo.prop").write_text("version=2.3.29B5\n")
        self.config = self.root / "config.json"
        write_json(self.config, dict(installations=dict(B5=dict(source_root=str(self.root)))))
        env = patch.dict(os.environ, {"AIRTOP_JOBS_ROOT": str(self.root / "jobs")})
        env.start()
        self.addCleanup(env.stop)
        self.sdk = AirTOp(self.config)

    def test_paired_copy_edit_apply_and_export(self):
        p = self.sdk.import_project(self.prj, version="B5", label="work")
        self.assertEqual(p.table("AirspaceReport").rows, [])
        self.assertFalse((p.directory / "data/report/events/raw.csv").exists())
        preview = p.edit(lambda b: b.table("Airport").upsert("ICAOID", "AAA", {"Name": "Updated"}))
        self.assertEqual(p.table("Airport").rows[0][1], "Old")
        self.assertEqual(p.apply(preview)["state"], "applied")
        out = p.export(self.root / "copy.prj")
        self.assertIn("./copy", out.read_text())
        self.assertEqual(Table(self.root / "copy/Airport.csv").rows[0][1], "Updated")
        self.assertEqual(Table(self.root / "airport/Airport.csv").rows[0][1], "Old")
        with self.assertRaises(FileExistsError):
            p.export(self.prj)

    def test_lock_and_wrong_root(self):
        lock = self.prj.with_suffix(".lck")
        lock.touch()
        with self.assertRaisesRegex(ValueError, "lock"):
            self.sdk.import_project(self.prj, version="B5", label="test")
        self.assertTrue(lock.exists())
        lock.unlink()
        self.prj.write_text("projectrootdirectory=../other\n")
        with self.assertRaises(ValueError):
            self.sdk.import_project(self.prj, version="B5", label="test")

    def test_mcp_is_optional_and_legacy_import_stable(self):
        from core import Bridge as Old

        self.assertIs(Old, Bridge)
        if importlib.util.find_spec("mcp"):
            from airtop_sdk.mcp_server import create_server
            import asyncio

            tools = asyncio.run(create_server(self.config).list_tools())
            names = {t.name for t in tools}
            self.assertTrue(
                {"plan_model_changes", "plan_terminal_model", "start_run", "sample_sector_columns"} <= names
            )

    def test_delay_weighting_and_day_boundaries(self):
        from airtop_sdk.outputs import STATUS
        from airtop_sdk.traffic import format_time

        path = self.root / "watch.csv"
        labels = [k + "InPeriod" for k in STATUS]
        labels.insert(4, labels[4])
        lines = ["#Header:watch", "#Time AirportStatus " + " ".join(labels)]
        for h in range(25):
            lines.append(format_time(h * 3600) + ";AP;1;1;3;3;;00:01:00;00:00:10;00:00:10")
        path.write_text("\n".join(lines))
        rows = reports.delay_bins(path, airport="AP", period_minutes=60, day=1, stamp="end")
        self.assertEqual(reports.delay_summary(rows)["mean_s"], 30)
        self.assertEqual(rows[-1]["start"], "1 23:00:00")
        if importlib.util.find_spec("openpyxl"):
            import openpyxl

            report = self.root / "out.xlsx"
            reports.delay_workbook(report, rows, airport_name="Example")
            wb = openpyxl.load_workbook(report)
            self.assertEqual(len(wb.active._charts), 2)
            self.assertEqual(wb.active["K2"].data_type, "f")
            wb.close()

    def test_sector_simultaneous_boundaries(self):
        path = self.root / "visits.csv"
        path.write_text(
            "SectorEntry;1 01:00:00;A\nSectorEntry;1 01:02:00;B\n"
            "SectorExit;1 01:02:00;A\nSectorExit;1 01:03:00;B\nSectorEntry;1 01:04:00;C"
        )
        result = reports.sector_summary(path, day=1)
        self.assertEqual(result["mean_visit_s"], 90)
        self.assertEqual(result["peak_simultaneous"], 1)
        self.assertEqual(len(result["unmatched"]), 1)

    def test_launch_mode_is_explicit(self):
        from airtop_sdk.runtime import launch_args

        cfg = self.sdk.bridge.config
        settings = {"java_executable": "java"}
        gui, _ = launch_args(cfg, settings, self.root, "B5")
        batch, _ = launch_args(
            cfg,
            settings,
            self.root,
            "B5",
            project=self.prj,
            options={"estimate_times": True, "calculate_profiles": True},
        )
        self.assertFalse(any("-Dauto.run" in v for v in gui))
        self.assertIn("-Dauto.run.flight_time_estimation=V3", batch)
        self.assertIn("-Dauto.run.approach_profile_saving=true", batch)
        self.assertIn("-Dauto.run.project_source=" + str(self.prj), batch)

    def test_matrix_leader_follower_orientation(self):
        from airtop_sdk.runway import dependencies
        from types import SimpleNamespace
        from unittest.mock import Mock

        values = {}

        def table(name):
            if name not in values:
                values[name] = Mock()
                values[name].rows = []
                values[name].find.return_value = []
            return values[name]

        table("Runway").columns = ["ID", "Airport"]
        table("Runway").find.return_value = [["R", "A"]]
        table("WakeTurbulenceSeparation").find.return_value = [["true", "ICAO", "", "2", "H", "M", ""]]
        wake = table("WakeTurbulenceTimeSeparation")
        wake.columns = ["Default", "Id", "Comment", "SeparationMatrix"]
        engine = table("EngineBasedDistanceMatrix")
        engine.columns = ["ID", "EngineBasedDistanceMatrix"]
        engine.find.return_value = [["E", ""]]
        b = SimpleNamespace(project=SimpleNamespace(version="B5"), table=table)
        dependencies(
            b,
            airport="A",
            runway="R",
            dd_seconds=100,
            aa_nm=4,
            da_nm=5,
            overrides=[dict(leader="M", follower="H", seconds=140)],
        )
        self.assertEqual(wake.rows[0][-1], "00:01:40,00:01:40,00:02:20,00:01:40")
        self.assertEqual(engine.find.return_value[0][1].split(","), ["5NM"] * 9)
