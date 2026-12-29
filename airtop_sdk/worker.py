"""Independent, bounded AirTOp process worker. No licensing changes."""
import argparse
import json
import os
import re
import subprocess
import time
import traceback
import uuid

from .core import Bridge, Table, read_text, utc_now, write_json
from .deployment import input_manifest, sha256_file
from .runtime import checked_runtime, launch_args


def procedure_rule_findings(warnings):
    """Report observed rule violations separately from technical run completion."""
    findings=[]
    for message in warnings:
        code=None
        if "above max speed restriction" in message: code="APPROACH_SPEED_LIMIT"
        elif "descend rate" in message and "exceeded max descend rate" in message: code="DESCENT_RATE_LIMIT"
        if code:findings.append({"code":code,"message":message})
    return findings


def execute(bridge, project_id):
    directory, manifest = bridge.manifest(project_id)
    settings, runtime = checked_runtime(bridge, manifest["version"])
    lock = (bridge.jobs / ("runtime-" + manifest["version"] + ".lock")).open("a+b")
    try:
        lock.write(b"0")
        lock.flush()
        lock.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        options_path = directory / "run_options.json"
        options = json.loads(read_text(options_path)) if options_path.exists() else {}
        if options.get("run_id") and options.get("model_revision") != manifest.get("model_revision"):
            raise ValueError("Queued run model revision no longer matches the project")
        run_id = options.get("run_id") or uuid.uuid4().hex
        inputs = options.get("input_manifest") or input_manifest(directory)
        started = time.time()
        started_at = utc_now()
        write_json(directory / "run.json", {"state": "running", "project_id": project_id, "run_id": run_id,
                   "model_revision": manifest.get("model_revision"), "started_at": started_at,
                   "started_epoch": started, "worker_pid": os.getpid()})
        command, env = launch_args(bridge.config, settings, runtime, manifest["version"],
                                   project=directory / "model.prj", options=options)
        with (directory / "console.log").open("wb") as console:
            completed = subprocess.run(command, cwd=runtime, env=env, stdout=console, stderr=subprocess.STDOUT, timeout=int(bridge.config.get("run_timeout_seconds", 180)), creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        fresh = []
        for folder in [directory / "data/report", directory / "data/meta"]:
            if folder.exists():
                for path in folder.rglob("*"):
                    if path.is_file() and path.stat().st_mtime >= started:
                        fresh.append(path)
        simlog = directory / "data/meta/model_simlog.csv"
        log_rows = Table(simlog).rows if simlog.exists() and simlog.stat().st_mtime >= started else []
        errors = [row[2] for row in log_rows if row[0].lower() in ("error", "fatal")]
        loadlog = directory / "data/meta/model_loading_log.csv"
        loading_rows = Table(loadlog).rows if loadlog.exists() and loadlog.stat().st_mtime >= started else []
        loading_errors = [row[2] for row in loading_rows if row[0].lower() in ("error", "fatal")]
        console_text = (directory / "console.log").read_text(encoding="utf-8", errors="replace")
        # This release also prefixes ordinary progress messages with FAIL.
        # Check failures by context rather than treating every such line as fatal.
        runtime_errors = [line for line in console_text.splitlines() if line.startswith("FAIL") and (
            "[Simulator]" in line or "project check error[Error" in line or
            ("[LoadProject]" in line and ("parseObject:" in line or "Exception" in line))
        )]
        warnings = [row[2] for row in log_rows if row[0].lower() == "warning"]
        stopped = any("Simulation stopped" in row[2] for row in log_rows)
        state_line = re.search(r"^simulator.state=(.*)$", read_text(directory / "model.prj"), re.M)
        planned_end = state_line[1].split(";")[2].replace(r"\:", ":") if state_line else None
        stop_times = [row[1] for row in log_rows if "Simulation stopped" in row[2]]
        observed_end = stop_times[-1] if stop_times else None
        reached_planned_end = planned_end is not None and observed_end == planned_end
        trajectories = []
        for path in fresh:
            if re.fullmatch(r"Trajectory_.*\.csv", path.name):
                table = Table(path)
                required = ["Profile", "BeginTime", "EndTime"]
                valid_rows = sum(all(row[table.columns.index(c)] for c in required)
                                 for row in table.rows) if all(c in table.columns for c in required) else 0
                trajectories.append({"path": str(path), "relative_path": path.relative_to(directory).as_posix(),
                                     "sha256": sha256_file(path), "rows": len(table.rows), "rows_with_profile_and_times": valid_rows})
        name_events = []
        for path in fresh:
            if path.suffix == ".csv" and path.stat().st_size < 2_000_000:
                text = read_text(path)
                if "MCP_AIRPORT_NAME" in text or "mcp_airport_name" in path.name.lower():
                    name_events.append({"path": str(path), "relative_path": path.relative_to(directory).as_posix(),
                                        "sha256": sha256_file(path), "preview": text[:1800]})
        success = (completed.returncode == 0 and stopped and reached_planned_end and
                   not errors and not loading_errors and not runtime_errors and
                   any(t["rows_with_profile_and_times"] > 0 for t in trajectories))
        result = {"project_id": project_id, "version": manifest["version"], "state": "succeeded" if success else "completed_with_issues", "exit_code": completed.returncode, "simulation_stopped_marker": stopped, "planned_end": planned_end, "observed_end": observed_end, "reached_planned_end": reached_planned_end, "simulation_errors": errors, "loading_errors": loading_errors, "runtime_errors": runtime_errors, "warning_count": len(warnings), "simulation_warnings": warnings[:5], "fresh_output_files": len(fresh), "trajectories": trajectories, "airport_name_events": name_events, "elapsed_seconds": round(time.time() - started, 2), "completed_at": utc_now()}
        result["preprocessing"] = [arg for arg in command if arg.startswith("-Dauto.run.") and not arg.startswith("-Dauto.run.project_source=")]
        result.update(run_id=run_id, model_revision=manifest.get("model_revision"), started_at=started_at,
                      started_epoch=started, run_inputs_sha256=inputs["sha256"], input_manifest_path="run_options.json")
        result["validation_scope"] = "load/check/runtime/output only; succeeded is not procedure conformance approval"
        result["conformance_findings"] = procedure_rule_findings(warnings)
        result["procedure_conformance"] = "issues_observed" if result["conformance_findings"] else "not_verified"
        write_json(directory / "results.json", result)
        write_json(directory / "run.json", {key: result[key] for key in ["project_id", "version", "state", "run_id", "model_revision", "started_at", "started_epoch", "exit_code", "elapsed_seconds", "completed_at"]})
    finally:
        lock.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", required=True)
    parser.add_argument("--project-id", required=True)
    args = parser.parse_args()
    bridge = Bridge(args.config)
    try:
        execute(bridge, args.project_id)
    except Exception as exc:
        directory = bridge.project_dir(args.project_id)
        state_path = directory / "run.json"
        previous = json.loads(read_text(state_path)) if state_path.exists() else {}
        write_json(state_path, {**previous, "project_id": args.project_id, "state": "failed", "error": str(exc), "completed_at": utc_now()})
        traceback.print_exc()
