"""B5 launch arguments for isolated interactive and batch sessions."""

import os
from pathlib import Path
import re
import subprocess

from .core import VERSIONS, read_text
from .deployment import diagnose_installation, runtime_environment


def checked_runtime(bridge, version):
    _, settings = bridge.installation(version)
    readiness = diagnose_installation(bridge.config, version, check_java=True)
    if not readiness["runtime_ready"]:
        raise ValueError(readiness.get("runtime_block_reason", "Runtime is not ready"))
    runtime = Path(settings["runtime_root"]).resolve()
    # The caller must prepare a separate runtime copy before enabling execution.
    source = Path(settings["source_root"]).resolve()
    if runtime == source or not (runtime / "airtop.jar").exists():
        raise ValueError("Execution requires a separate valid runtime copy")
    runtime_metadata = read_text(runtime / "resources/airtop/metadata/versioninfo.prop")
    if not re.search(r"^version=" + re.escape(VERSIONS[version]) + r"\s*$", runtime_metadata, re.M):
        raise ValueError("Runtime copy does not match this project's requested version")
    return settings, runtime


def launch_args(config, settings, runtime, version, *, project=None, options=None):
    options = options or {}
    state = runtime_environment(config, version if project else version + "-gui")
    cp = os.pathsep.join(map(str, [runtime / "resources", *sorted(runtime.glob("*.jar"))]))
    command = [
        settings["java_executable"],
        "-cp",
        cp,
        "-Xmx1024M" if project else "-Xmx1536M",
        "-XX:+UseCompressedOops",
        "-Dmap.buffersize=100mb",
        "-Dmap.class=map",
        "-Dairtop.waypoint_dataset.auto_build_geo_waypoint.active=false",
        f"-Duser.home={state['home']}",
        f"-Djava.io.tmpdir={state['temp']}",
        f"-Djava.util.prefs.userRoot={state['preferences']}",
    ]
    if project:
        command.append(f"-Dauto.run.project_source={project}")
        if options.get("estimate_times") is True:
            command.append("-Dauto.run.flight_time_estimation=V3")
        if options.get("calculate_profiles") is True:
            for action in ("calculation", "saving"):
                for phase in ("sid", "approach"):
                    command.append(f"-Dauto.run.{phase}_profile_{action}=true")
    command.append("com.airtopsoft.airtop.gui.TAtoMainPanel")
    env = state["env"]
    env["PATH"] = str(runtime / "native/win64") + os.pathsep + env.get("PATH", "")
    return command, env


def open_gui(sdk, log):
    """Start an empty GUI with a fresh console log. Load a saved copy via Open."""
    settings, runtime = checked_runtime(sdk.bridge, "B5")
    command, env = launch_args(sdk.bridge.config, settings, runtime, "B5")
    path = Path(log).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as output:
        return subprocess.Popen(
            command,
            cwd=runtime,
            env=env,
            stdout=output,
            stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
