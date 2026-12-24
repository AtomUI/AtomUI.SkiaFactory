"""Prepare pinned WebAssembly probe commands and classify their observations."""

import ast
from dataclasses import dataclass
import os
from pathlib import Path
import re
import subprocess

from scripts.contracts import decode
from scripts.verify import observe

ROOT = Path(__file__).resolve().parents[1]
PROBES = ROOT / "tests" / "consumer" / "browser"


@dataclass(frozen=True)
class Profile:
    sdk: str
    version: str
    exception_mode: str

    @property
    def target(self):
        return f"wasm-emscripten-{self.version}"


def select_profile(sdk):
    versions = decode((ROOT / "manifests/toolchains.json").read_text(encoding="utf-8"))
    version = versions["tools"]["emscripten"]["versions_by_sdk_band"].get(sdk)
    modes = {"3.1.56": "legacy", "6.0.3": "standard"}
    if version not in modes:
        raise ValueError(f"unsupported browser SDK band {sdk}")
    return Profile(sdk, version, modes[version])


def version_response(executable, env):
    return subprocess.check_output([str(executable), "--version"], env=env, text=True, timeout=20)


def _workspace(profile, sdk_root, work_root):
    sdk = sdk_root.resolve()
    work = work_root.resolve() / profile.target
    if work.is_relative_to(ROOT) or work.is_relative_to(sdk) or sdk.is_relative_to(work):
        raise ValueError("browser workspace must be isolated from source and SDK")
    if (work_root / profile.target).is_symlink() or (work / "cache").is_symlink():
        raise ValueError("browser workspace and cache cannot be links")
    return work


def _config(sdk):
    config = sdk / ".emscripten"
    if not config.resolve().is_relative_to(sdk):
        raise ValueError("Emscripten config resolves outside the selected SDK")
    expected = {"LLVM_ROOT", "BINARYEN_ROOT", "NODE_JS"}
    fixed = {}
    for stmt in ast.parse(config.read_text(encoding="utf-8")).body:
        if (not isinstance(stmt, ast.Assign) or len(stmt.targets) != 1
                or not isinstance(stmt.targets[0], ast.Name)):
            raise ValueError("Emscripten config must use plain literal assignments")
        name = stmt.targets[0].id
        if name in fixed:
            raise ValueError(f"duplicate Emscripten config field {name}")
        fixed[name] = ast.literal_eval(stmt.value)
    if not expected <= fixed.keys():
        raise ValueError("Emscripten config lacks pinned compiler or runtime tools")
    for name in expected | ({"EMSCRIPTEN_ROOT"} & fixed.keys()):
        value = fixed[name]
        if name == "NODE_JS" and isinstance(value, (list, tuple)) and value:
            value = value[0]
        if not isinstance(value, str):
            raise ValueError(f"Emscripten config {name} must name a pinned tool path")
        path = Path(value)
        if not path.is_absolute() or not path.resolve().is_relative_to(sdk):
            raise ValueError(f"Emscripten config {name} resolves outside the selected SDK")
    return config


def plan(profile, sdk_root, work_root, *, probe_version=version_response, objects=()):
    """Resolve tool paths and commands for one SDK, with an isolated cache and output."""
    sdk = sdk_root.resolve()
    work = _workspace(profile, sdk_root, work_root)
    host_fields = ("PATH", "SystemRoot", "ComSpec", "PATHEXT", "TEMP", "TMP", "TMPDIR")
    env = {key: os.environ[key] for key in host_fields if key in os.environ}
    env["EM_CACHE"] = str(work / "cache")
    env["EM_CONFIG"] = str(_config(sdk))
    tools_dir = sdk / "upstream" / "emscripten"
    cc = tools_dir / ("emcc.bat" if os.name == "nt" else "emcc")
    cxx = tools_dir / ("em++.bat" if os.name == "nt" else "em++")
    for exe in (cc, cxx):
        if not exe.resolve().is_relative_to(sdk):
            raise ValueError("browser compiler resolves outside the selected SDK")
        output = probe_version(exe, env)
        match = re.search(r"^em(?:cc|\+\+) .* (\d+\.\d+\.\d+)(?: [^\r\n]*)?$", output, re.MULTILINE)
        if match is None or match[1] != profile.version:
            raise ValueError(f"expected Emscripten {profile.version} from {exe.name}")
    paths = [check_object(profile, item) for item in objects]
    # The older SDK uses legacy Wasm exception instructions by default.
    mode = [] if profile.exception_mode == "legacy" else ["-sWASM_LEGACY_EXCEPTIONS=0"]
    common = ["-msimd128", "-sSUPPORT_LONGJMP=wasm", *mode]
    exception_flags = ["-fwasm-exceptions"]
    commands = [
        [str(cc), *common, "-c", str(PROBES / "jump.c"), "-o", "jump.o"],
        [str(cxx), *common, *exception_flags, "-c", str(PROBES / "probe.cpp"), "-o", "probe.o"],
        [str(cxx), *common, *exception_flags, "probe.o", "jump.o", *paths,
         "-sMIN_WEBGL_VERSION=2", "-sMAX_WEBGL_VERSION=2", "-o", "probe.html"],
    ]
    return work, env, commands


def check_object(profile, metadata):
    """Check observed object or runtime metadata before linking."""
    checks = {"emscripten": profile.version, "architecture": "wasm32", "threads": False,
              "simd": True, "exception_mode": profile.exception_mode}
    path = Path(metadata["path"]).resolve()
    for key, expected in checks.items():
        actual = metadata.get(key)
        if type(actual) is not type(expected) or actual != expected:
            raise ValueError(f"{path.name}: {key} expected {expected!r}, got {actual!r}")
    return str(path)


def link_failure(stderr):
    if re.search(r"(?i)(undefined symbol|unresolved|undefined reference)[^\n]*(?:setjmp|longjmp)", stderr):
        return "runtime missing a required setjmp or longjmp symbol"
    return "browser probe failed to link"


def validate_readback(profile, identity, sample, *, command, environment, exit_status):
    """Turn a browser runner's observation into a release verification record."""
    if identity.target != profile.target:
        raise ValueError("browser observation is bound to a different SDK target")
    if exit_status:
        return observe(identity, "browser", None, backend="WebGL2", failure="browser probe exited unsuccessfully")
    if (sample.get("status") != "ok" or sample.get("backend") != "WebGL2"
            or sample.get("rgba") != "ff0000ff" or not sample.get("device")):
        return observe(identity, "browser", None, backend="WebGL2", failure="WebGL 2 draw or pixel readback mismatch")
    proof = dict(executed=1, command=list(command), exit_status=0, environment=environment,
                 target=identity.target, build_info_sha256=identity.build_info_sha256,
                 actual_backend="WebGL2", submitted=True, readback=True, device=sample["device"])
    return observe(identity, "browser", proof, backend="WebGL2")


def parse_browser_output(stdout):
    """Read the probe report from a browser driver's console capture."""
    lines = [line for line in stdout.splitlines() if line.startswith("SKIA_PROBE ")]
    if len(lines) != 1:
        return {}
    details = lines[0].split(maxsplit=3)
    if len(details) != 4:
        return {}
    _, backend, rgba, device = details
    return dict(status="ok", backend=backend, rgba=rgba, device=device)


def run_probe(profile, sdk_root, work_root, identity, *, browser, probe_version=version_response,
              execute=subprocess.run, objects=()):
    """Compile the probe and use an injected browser driver to run its page."""
    if identity.target != profile.target:
        raise ValueError("browser observation is bound to a different SDK target")
    work = _workspace(profile, sdk_root, work_root)
    work.mkdir(parents=True, exist_ok=False)
    _, env, commands = plan(profile, sdk_root, work_root, probe_version=probe_version, objects=objects)
    for index, command in enumerate(commands):
        result = execute(command, cwd=work, env=env, capture_output=True, text=True,
                         encoding="utf-8", timeout=120)
        if result.returncode:
            reason = link_failure(result.stderr) if index == 2 else "browser probe failed to compile"
            return observe(identity, "browser", None, backend="WebGL2", failure=reason)
        outputs = (("jump.o",), ("probe.o",), ("probe.html", "probe.js", "probe.wasm"))[index]
        for name in outputs:
            path = work / name
            if path.is_symlink() or not path.is_file() or path.stat().st_size == 0:
                return observe(identity, "browser", None, backend="WebGL2",
                               failure=f"browser probe did not produce {name}")
    # Driver serves the page locally and waits for the browser's console report.
    observation = browser(work / "probe.html")
    return validate_readback(profile, identity, parse_browser_output(observation["stdout"]),
                             command=observation["command"], environment=observation["environment"],
                             exit_status=observation["exit_status"])
