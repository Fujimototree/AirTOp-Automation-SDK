"""Optional stdio adapter. Imports do not open a project or parse argv."""

import argparse
from . import AirTOp


def create_server(config):
    from mcp.server.fastmcp import FastMCP

    sdk = AirTOp(config)
    bridge, models, procedures = sdk.bridge, sdk.models, sdk.procedures
    traffic, evaluation, experiments = sdk.traffic, sdk.evaluation, sdk.experiments
    mcp = FastMCP("AirTOp Automation SDK")

    @mcp.tool()
    def diagnose_environment() -> dict:
        """Check paths, exact releases, persisted schemas and each configured Java; never enables an unverified runtime."""
        return bridge.doctor()

    @mcp.tool()
    def get_modeling_contract() -> dict:
        """Get typed airport, airspace and normal approach-network inputs plus native editing limits."""
        return models.contract()

    @mcp.tool()
    def list_object_types(version: str, search: str = "", offset: int = 0, limit: int = 40) -> dict:
        """Search/page real persisted object schemas from this exact installed version."""
        return models.catalog(version, search, offset, limit)

    @mcp.tool()
    def get_object_schema(version: str, object_type: str, project_id: str | None = None) -> dict:
        """Read actual writable columns and distinguish computed UI properties. Does not infer field semantics."""
        return models.schema(version, object_type, project_id)

    @mcp.tool()
    def read_model_objects(
        project_id: str, object_type: str, offset: int = 0, limit: int = 20, object_id: str | None = None
    ) -> dict:
        """Read/page raw serialized object cells from an owned project, optionally by identity."""
        return models.query(project_id, object_type, offset, limit, object_id)

    @mcp.tool()
    def plan_model_changes(project_id: str, changes: list[dict]) -> dict:
        """Preview native object upserts against installed columns, unique IDs and selected references. Compound cells require explicit raw_fields; operational semantics still need AirTOP checks."""
        return models.plan_native(project_id, changes)

    @mcp.tool()
    def plan_airport_model(project_id: str, model: dict) -> dict:
        """Preview B5 airport, physical/logical runways and controller from explicit coordinates/metres. Surface traffic needs a separate ground network."""
        return models.plan_airport(project_id, model)

    @mcp.tool()
    def plan_airspace_model(project_id: str, model: dict) -> dict:
        """Preview B5 polygon/block/sector/controller inputs with explicit metre altitude bounds. Does not establish 3D airspace completeness."""
        return models.plan_airspace(project_id, model)

    @mcp.tool()
    def read_zsfz_chart_tables(project_id: str, source_ids: dict[str, str]) -> dict:
        """Review prepared ZSFZ 2024 vector PDFs. Map 4Y01, 4Z01..06, 3C, 3D, 4C, 4D to source IDs. Cross-check paths; no edits."""
        from .chart_tables import review

        return review(bridge, project_id, source_ids)

    @mcp.tool()
    def audit_approach_paths(network: dict, expected_routes: list[dict]) -> dict:
        """Expand all Approach Leg branches to Final. Compare with {name,fix_ids,runway_id} itineraries through FAF. No edits."""
        from .route_audit import check_paths

        return check_paths(network, expected_routes)

    @mcp.tool()
    def plan_approach_network(project_id: str, network: dict) -> dict:
        """Preview normal waypoint chains and direct or explicit Vectoring connections, Final first; retain point altitude/IAS limits and flag overlapping solid/dashed segments."""
        return models.plan_network(project_id, network)

    @mcp.tool()
    def create_auxiliary_fix(
        from_fix: dict, to_fix: dict, auxiliary_id: str, fraction: float = 0.5
    ) -> dict:
        """Calculate a labelled modeling-only point inside an explicitly selected TF segment. Does not create a published fix, add constraints or modify a project."""
        return models.auxiliary_fix(from_fix, to_fix, auxiliary_id, fraction)

    @mcp.tool()
    def apply_model_plan(project_id: str, plan_id: str) -> dict:
        """Apply an unchanged owned model plan with lock, stale guards, before snapshots and rollback; invalidates previous run evidence."""
        return models.apply(project_id, plan_id)

    @mcp.tool()
    def get_traffic_contract() -> dict:
        """Get strict schedule/pattern schemas and departure/arrival/enroute binding requirements."""
        return traffic.contract()

    @mcp.tool()
    def generate_traffic_schedule(pattern: dict) -> dict:
        """Generate explicit unique flights/times from a bounded pattern; does not modify or run a model."""
        return traffic.generate(pattern)

    @mcp.tool()
    def plan_traffic_import(project_id: str, schedule: dict) -> dict:
        """Preview merge/replace traffic against existing aircraft types, routes, runways and procedures; clear derived state and retain evaluation targets."""
        return traffic.plan(project_id, schedule)

    @mcp.tool()
    def apply_traffic_plan(project_id: str, plan_id: str) -> dict:
        """Apply a source-bound traffic plan with rollback and a new model revision; previous run results become historical."""
        return traffic.apply(project_id, plan_id)

    @mcp.tool()
    def get_evaluation_contract() -> dict:
        """Read event-based completion/throughput/delay definitions and metrics requiring additional evidence."""
        return evaluation.contract()

    @mcp.tool()
    def evaluate_run(project_id: str, options: dict | None = None) -> dict:
        """Evaluate the current revision/run using fresh hashed output, actual movements, completion and explicit targets; unknown capacity/separation/workload stay unknown."""
        return evaluation.evaluate(project_id, options)

    @mcp.tool()
    def get_experiment_contract() -> dict:
        """Get demand-scenario, serial execution and descriptive comparison requirements."""
        return experiments.contract()

    @mcp.tool()
    def clone_project(project_id: str, label: str = "scenario") -> dict:
        """Clone an owned idle model for reuse, excluding prior generated output and retaining source identity."""
        return experiments.clone_project(project_id, label)

    @mcp.tool()
    def create_experiment(project_id: str, label: str, scenarios: list[dict]) -> dict:
        """Create independent scenarios from one owned model; validate every traffic schedule before applying any. Does not run AirTOP."""
        return experiments.create(project_id, label, scenarios)

    @mcp.tool()
    def start_experiment(
        experiment_id: str, estimate_times: bool = True, calculate_profiles: bool = True
    ) -> dict:
        """Start a bounded asynchronous supervisor: run and evaluate scenarios serially; retain failures explicitly."""
        return experiments.start(experiment_id, estimate_times, calculate_profiles)

    @mcp.tool()
    def get_experiment_status(experiment_id: str) -> dict:
        """Read batch and individual scenario states, including blocked/failed/unfinished cases."""
        return experiments.status(experiment_id)

    @mcp.tool()
    def compare_experiment(experiment_id: str) -> dict:
        """Compare observed throughput, completion and explicit-target delays; no automatic airport-capacity acceptance."""
        return experiments.compare(experiment_id)

    @mcp.tool()
    def inspect_installations() -> dict:
        """Read configured versions and their runtime/offline validation status."""
        return bridge.inspect_installations()

    @mcp.tool()
    def create_project(version: str, label: str = "proof", template: str = "simple") -> dict:
        """Create a new independent project from a matching version's installed sample."""
        return bridge.create_project(version, label, template)

    @mcp.tool()
    def inspect_project(project_id: str) -> dict:
        """Read actual project headers and object counts without changing the project."""
        return bridge.inspect_project(project_id)

    @mcp.tool()
    def set_airport_name(project_id: str, airport_id: str, name: str) -> dict:
        """Edit an existing airport in a project copy using the version's identity field."""
        return bridge.set_airport_name(project_id, airport_id, name)

    @mcp.tool()
    def configure_airport_name_watch(project_id: str, step: str = "01:00:00") -> dict:
        """Add periodic Airport.Name output, with B5 or B54 output/adapter configuration."""
        return bridge.configure_airport_name_watch(project_id, step)

    @mcp.tool()
    def validate_project_static(project_id: str) -> dict:
        """Check airport IDs and watch references; this is not AirTOp's full project check."""
        return bridge.validate_project_static(project_id)

    @mcp.tool()
    def start_run(project_id: str, estimate_times: bool = False, calculate_profiles: bool = False) -> dict:
        """Queue a bounded run using an enabled isolated runtime; returns immediately."""
        return bridge.start_run(project_id, estimate_times, calculate_profiles)

    @mcp.tool()
    def get_procedure_contract() -> dict:
        """Get the strict evidence/units/graph draft schema and version-specific import limits."""
        return procedures.contract()

    @mcp.tool()
    def prepare_procedure_source(project_id: str, source_path: str) -> dict:
        """Snapshot an allowed local PDF/structured source, hash it, extract text and render pages. Does not interpret charts."""
        return procedures.prepare(project_id, source_path)

    @mcp.tool()
    def validate_procedure_draft(project_id: str, draft: dict) -> dict:
        """Check evidence, coordinates, units, graph continuity, bounds and true/magnetic track consistency. Not a flight validation."""
        return procedures.validate(project_id, draft)

    @mcp.tool()
    def plan_procedure_import(
        project_id: str, draft: dict, route_id: str, runway_id: str, approach_leg_id: str
    ) -> dict:
        """Dry-run one normal arrival TF fix chain into versioned AirTOp tables. Unsupported semantics block writes. Retain excluded routes/notes."""
        return procedures.plan(project_id, draft, route_id, runway_id, approach_leg_id)

    @mcp.tool()
    def apply_procedure_plan(project_id: str, plan_id: str) -> dict:
        """Apply an unchanged B5 plan with before snapshots, stale-file guards and rollback. Requires later real AirTOp checks."""
        return procedures.apply(project_id, plan_id)

    @mcp.tool()
    def get_run_status(project_id: str) -> dict:
        """Read job state; terminal states include succeeded, completed_with_issues, failed."""
        return bridge.get_run_status(project_id)

    @mcp.tool()
    def read_results(project_id: str) -> dict:
        """Read fresh output evidence, trajectory rows and errors from this specific run."""
        return bridge.read_results(project_id)

    @mcp.tool()
    def plan_terminal_model(
        project_id: str,
        airport: str,
        waypoints: list[dict] | None = None,
        departures: list[dict] | None = None,
        corridors: list[dict] | None = None,
        holdings: list[dict] | None = None,
    ) -> dict:
        """Batch B5 waypoints, independent CF/TF/DF SIDs, directional routings and holds. Omit unrelated groups. Apply with apply_model_plan."""
        return sdk.project(project_id).terminal(
            airport=airport,
            waypoints=waypoints or [],
            departures=departures or [],
            corridors=corridors or [],
            holdings=holdings or [],
        )

    @mcp.tool()
    def plan_runway_dependencies(
        project_id: str,
        airport: str,
        runway: str,
        dd_seconds: int,
        aa_nm: float,
        da_nm: float,
        other: str | None = None,
        overrides: list[dict] | None = None,
        configuration: str = "",
        id: str | None = None,
        wake_id: str = "DEFAULT_ICAO",
    ) -> dict:
        """Preview one ordered B5 noncrossing runway pair, DD wake matrix, AA/DA distances and AD vacated. Overrides use leader, follower, seconds."""
        return sdk.project(project_id).dependencies(
            airport=airport,
            runway=runway,
            dd_seconds=dd_seconds,
            aa_nm=aa_nm,
            da_nm=da_nm,
            other=other,
            overrides=overrides or [],
            configuration=configuration,
            id=id,
            wake_id=wake_id,
        )

    @mcp.tool()
    def plan_report_settings(
        project_id: str,
        airport: str,
        watch_id: str | None = None,
        step_seconds: int = 3600,
        steps: int = 1,
        watch_seconds: int | None = None,
        airspace_only: bool = False,
        reference_id: str | None = None,
        workload_schema: str | None = None,
        sectors: list[str] | None = None,
        workload_seconds: int = 3600,
    ) -> dict:
        """Preview B5 delay watch and optional airborne-only or workload settings from a managed reference job. No run."""
        return sdk.project(project_id).outputs(
            airport=airport,
            watch_id=watch_id,
            step_seconds=step_seconds,
            steps=steps,
            watch_seconds=watch_seconds,
            airspace_only=airspace_only,
            reference_id=reference_id,
            workload_schema=workload_schema,
            sectors=sectors,
            workload_seconds=workload_seconds,
        )

    @mcp.tool()
    def sample_sector_columns(project_id: str, points: list[dict]) -> dict:
        """Inspect B5 sector ownership at lat/lon samples. Local polygons, metres, half-open levels, static In/Out only."""
        from .airspace import read_sectors, vertical

        project = sdk.project(project_id)
        if project.version != "B5" or not 1 <= len(points) <= 100:
            raise ValueError("Supply 1..100 B5 samples")
        model = read_sectors(project)
        return {"columns": [{"point": p, "layers": vertical(p, **model)} for p in points]}

    @mcp.tool()
    def audit_saved_approaches(
        project_id: str, expected_routes: list[dict], auxiliary: list[str] | None = None
    ) -> dict:
        """Read saved B5 Waypoint/ApproachLeg tables and compare every path to independent fix sequences."""
        from .terminal import read_network
        from .route_audit import check_paths

        project = sdk.project(project_id)
        if project.version != "B5":
            raise ValueError("Expected B5")
        return check_paths(read_network(project, auxiliary=auxiliary or []), expected_routes)

    return mcp


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", required=True)
    create_server(parser.parse_args().config).run(transport="stdio")


if __name__ == "__main__":
    main()
