"""Paired PRJ copies, managed jobs and composable model plans."""

from pathlib import Path
import re
import shutil
import uuid

from .core import IDENTIFIER, VERSIONS, Table, read_text, utc_now, write_json
from .experiments import excluded_input
from .project_lock import project_lock
from .transactions import stage_plan


def _root(text, old, new):
    match = re.findall(r"(?m)^projectrootdirectory=([^\r\n]*)", text)
    if len(match) != 1 or match[0].replace("\\", "/") not in (old, "./" + old):
        raise ValueError("Expected one relative projectrootdirectory matching the data folder")
    return re.sub(r"(?m)^projectrootdirectory=[^\r\n]*", lambda _: "projectrootdirectory=./" + new, text)


def _copy(source, target, *, reports):
    def skip(folder, names):
        for name in names:
            p = Path(folder) / name
            if p.is_symlink() or p.is_junction():
                raise ValueError(f"Linked project entry: {name}")
        return [
            n
            for n in names
            if n.endswith(".lck")
            or (not reports and excluded_input(Path("data") / Path(folder).relative_to(source) / n))
        ]

    if source.is_symlink() or source.is_junction() or target.resolve().is_relative_to(source.resolve()):
        raise ValueError("Use independent data directories without links")
    shutil.copytree(source, target, ignore=skip)


def import_project(sdk, source, *, version, label):
    """Adopt an external paired project by copying. Never register the live GUI path."""
    prj = Path(source).resolve(strict=True)
    if prj.suffix.lower() != ".prj" or not IDENTIFIER.fullmatch(label):
        raise ValueError("Expected an existing .prj and a simple job label")
    sdk.bridge.installation(version)
    if prj.with_suffix(".lck").exists():
        raise ValueError("Source has a lock. Use a closed snapshot")
    original = read_text(prj)
    releases = re.findall(r"(?m)^AirTOp\.Version=([^\r\n]+)", original)
    if releases and releases != [VERSIONS[version]]:
        raise ValueError("Source and selected release disagree")
    text = _root(original, prj.stem, "data")
    pid = f"{label[:35]}-{uuid.uuid4().hex[:10]}"
    folder = sdk.bridge.jobs / pid
    folder.mkdir()
    try:
        _copy(prj.with_suffix(""), folder / "data", reports=False)
        if prj.with_suffix(".lck").exists() or original != read_text(prj):
            raise ValueError("Source changed during import")
        (folder / "model.prj").write_text(text, encoding="utf-8")
        write_json(
            folder / "project.json",
            dict(
                project_id=pid,
                version=version,
                release=VERSIONS[version],
                created_at=utc_now(),
                model_revision=uuid.uuid4().hex,
                application_validated=False,
                template=label,
            ),
        )
    except BaseException:
        shutil.rmtree(folder)
        raise
    return sdk.project(pid)


class Project:
    def __init__(self, sdk, project_id):
        self.sdk, self.id = sdk, project_id
        self.directory, manifest = sdk.bridge.manifest(project_id)
        self.version = manifest["version"]

    def export(self, target, *, reports=False):
        """Create a new PRJ pair. Never replace a project or copy locks."""
        path = Path(target).resolve()
        data = path.with_suffix("")
        if (
            path.suffix.lower() != ".prj"
            or path.is_relative_to(self.sdk.bridge.jobs)
            or any(ch in path.stem for ch in "\\\n\r=;")
        ):
            raise ValueError("Choose a new .prj outside managed jobs")
        with project_lock(self.directory):
            self.sdk.bridge.require_idle(self.directory)
            if any(p.exists() for p in (data, path, path.with_suffix(".lck"))):
                raise FileExistsError(path)
            text = _root(read_text(self.directory / "model.prj"), "data", path.stem)
            path.parent.mkdir(parents=True, exist_ok=True)
            _copy(self.directory / "data", data, reports=reports)
            with path.open("x", encoding="utf-8") as f:
                f.write(text)
        return path

    def table(self, kind):
        """Read one persisted input table, including report settings."""
        if not re.fullmatch("[A-Za-z][A-Za-z0-9_]*", kind):
            raise ValueError("Invalid table name")
        root = self.directory / "data"
        paths = [p for p in root.rglob(kind + ".csv") if not excluded_input(p.relative_to(self.directory))]
        if len(paths) != 1 or not paths[0].resolve().is_relative_to(root.resolve()):
            raise ValueError(f"Expected one project table {kind}, found {len(paths)}")
        return Table(paths[0])

    def clone(self, label):
        return self.sdk.project(self.sdk.experiments.clone_project(self.id, label)["project_id"])

    def plan(self, changes):
        return self.sdk.models.plan_native(self.id, list(changes))

    def airspace(self, *, polygons=(), blocks=(), sectors=()):
        return self.sdk.models.plan_airspace(
            self.id,
            dict(schema_version="1.0", polygons=list(polygons), blocks=list(blocks), sectors=list(sectors)),
        )

    def approach(self, network):
        return self.sdk.models.plan_network(self.id, network)

    def review(self, *, tables=(), layers=(), styles=()):
        def prepare(batch):
            batch.visible(*tables)
            for spec in styles:
                batch.style(**spec)
            if layers:
                text = read_text(self.directory / "model.prj")
                order = re.findall(r"(?m)^map\.visiblelayer\.order=(.*)$", text)
                old = order[0].split(";") if order else []
                for name in layers:
                    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9]*", name):
                        raise ValueError("Invalid layer name")
                    batch.properties[f"map.Map.{name}.visible"] = "true"
                batch.properties["map.visiblelayer.order"] = ";".join(dict.fromkeys([*layers, *old]))

        return self.edit(prepare, kind="review_layout")

    def terminal(self, **options):
        from .terminal import plan_terminal

        return plan_terminal(self, **options)

    def dependencies(self, **options):
        from .runway import dependencies

        return self.edit(lambda batch: dependencies(batch, **options), kind="runway_dependencies")

    def outputs(self, **options):
        from .outputs import configure

        return self.edit(lambda batch: configure(batch, **options), kind="report_settings")

    def edit(self, build, *, kind="custom"):
        """Run a Python extension on detached tables under the same revision lock."""
        with project_lock(self.directory):
            self.sdk.bridge.require_idle(self.directory)
            batch = Batch(self)
            build(batch)
            return batch.preview(kind)

    def traffic(self, schedule):
        return self.sdk.traffic.plan(self.id, schedule)

    def apply(self, preview):
        if preview.get("state") != "planned":
            raise ValueError("Only a planned preview can be applied")
        plan = preview["plan"]
        if plan["project_id"] != self.id:
            raise ValueError("Wrong project")
        services = {"model": self.sdk.models, "traffic": self.sdk.traffic}
        return services[plan["namespace"]].apply(self.id, plan["plan_id"])

    def run(self, *, estimate_times=True, calculate_profiles=True):
        return self.sdk.bridge.start_run(self.id, estimate_times, calculate_profiles)

    def status(self):
        return self.sdk.bridge.get_run_status(self.id)

    def results(self):
        return self.sdk.bridge.read_results(self.id)


class Batch:
    """Batch edits to tables with variable-width rows and project properties."""

    def __init__(self, project):
        self.project = project
        self.tables = {}
        self.original = {}
        self.properties = {}

    def table(self, kind):
        if kind not in self.tables:
            table = self.project.table(kind)
            self.original[kind] = table.to_bytes()
            self.tables[kind] = table
        return self.tables[kind]

    def visible(self, *kinds, map_layer=False):
        for kind in kinds:
            self.table(kind)
            self.properties[f"table.Table.{kind}.visible"] = "true"
            if map_layer:
                self.properties[f"map.Map.{kind}.visible"] = "true"

    def style(self, kind, *, id, outline, fill=None, width=2, theme="DEFAULT", template=None):
        """Copy only one layer's style so other layers keep their shared defaults."""
        from .terminal import identity, positive

        def rgba(values):
            if len(values) != 4 or any(type(x) is not int or not 0 <= x <= 255 for x in values):
                raise ValueError("Expected four RGBA bytes")
            return " ".join(map(str, values))

        styles, themes = self.table("Style"), self.table("Theme")
        key, index = themes.columns.index("CompositeKey"), themes.columns.index("Style")
        matches = [r for r in themes.find("ID", theme) if r[key].split(".")[-1] == kind]
        if len(matches) != 1:
            raise ValueError("Select exactly one theme and layer")
        target = matches[0]
        if any(row is not target and row[index] == id for row in themes.rows):
            raise ValueError("Style ID already belongs to another layer")
        if target[index] != id:
            base = styles.find("ID", template or target[index])
            if len(base) != 1 or styles.find("ID", id):
                raise ValueError("Missing source or occupied style ID")
            new = base[0].copy()
            new[styles.columns.index("ID")] = identity(id)
            styles.rows.append(new)
            target[index] = id
        values = dict(Outline=rgba(outline), DefaultLineWidth=positive(width), SelectionLineWidth=width + 1)
        if fill is not None:
            values["Fill"] = rgba(fill)
        styles.upsert("ID", id, values)

    def preview(self, kind):
        p = self.project
        payload = {}
        for name, table in self.tables.items():
            raw = table.to_bytes()
            if raw != self.original[name]:
                payload[table.path.relative_to(p.directory).as_posix()] = raw
        if self.properties:
            text = read_text(p.directory / "model.prj")
            for key, value in self.properties.items():
                if (
                    not re.fullmatch(r"[\w.-]+", key)
                    or key == "projectrootdirectory"
                    or re.search(r"[\r\n\0]", value)
                ):
                    raise ValueError("Invalid project property")
                line = key + "=" + value
                text, n = re.subn("^" + re.escape(key) + "=.*$", lambda _: line, text, flags=re.M)
                if not n:
                    text = text.rstrip("\n") + "\n" + line + "\n"
            payload["model.prj"] = text.encode("utf-8")
        if not payload:
            return {"state": "unchanged", "project_id": p.id, "project_modified": False}
        return stage_plan(p.sdk.bridge, p.id, "model", payload, {"kind": kind, "files": sorted(payload)})
