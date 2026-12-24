"""Run an independently configured package consumer and bind its results."""

from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import platform
import shlex
import sys
import subprocess

from scripts import contracts


def digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


@dataclass(frozen=True)
class Identity:
    target: str
    archive_sha256: str
    build_info_sha256: str

    @classmethod
    def from_files(cls, target, archive, build_info):
        return cls(target, digest(archive), digest(build_info))


@dataclass(frozen=True)
class Toolchain:
    cmake: Path
    ninja: Path
    compiler: Path
    flags: tuple[str, ...] = ()

    def identity(self):
        files = tuple(digest(path) for path in (self.cmake, self.ninja, self.compiler))
        stamp = repr((platform.system(), platform.machine(), files, self.flags)).encode()
        return f"{platform.system()} {platform.machine()} {hashlib.sha256(stamp).hexdigest()}"


def validate_reuse(record, identity, environment):
    """Check evidence belongs to the intended archive, build, target and environment."""
    contracts.validate("verification", record)
    for item in record["results"]:
        if (item["archive_sha256"], item["target"]) != (identity.archive_sha256, identity.target):
            raise ValueError("verification belongs to a different archive or target")
        proof = item.get("evidence")
        if proof and proof["build_info_sha256"] != identity.build_info_sha256:
            raise ValueError("verification belongs to different build metadata")
        if proof and proof["environment"] != environment:
            raise ValueError("verification belongs to a different execution environment")


def observe(identity, check, evidence, *, backend=None, skipped_reason=None, failure=None):
    """Convert an observation into a verification entry using the package contract."""
    result = {"target": identity.target, "archive_sha256": identity.archive_sha256,
              "check": check}
    if backend is not None:
        result["backend"] = backend
    if failure:
        result.update(status="failed", reason=failure)
    elif evidence is None or evidence["executed"] == 0:
        reason = skipped_reason or "no check executed"
        result.update(status="skipped" if skipped_reason else "not_run", reason=reason)
    else:
        result.update(status="passed", evidence=evidence)
        if evidence["target"] != identity.target or evidence["build_info_sha256"] != identity.build_info_sha256:
            raise ValueError("execution evidence belongs to a different target or build")
        try:
            contracts.validate("verification", {"schema_version": 1, "results": [result]})
        except ValueError as error:
            result.pop("evidence")
            result.update(status="failed", reason=str(error))
    return result


def _run(command, env, cwd):
    try:
        result = subprocess.run(command, env=env, cwd=cwd, capture_output=True, text=True,
                                encoding="utf-8", errors="replace", timeout=120)
    except (OSError, subprocess.TimeoutExpired) as error:
        print(error, file=sys.stderr)
        raise ValueError(f"could not execute {Path(command[0]).name}") from error
    if result.returncode:
        print(result.stdout + result.stderr, file=sys.stderr)
        raise ValueError(f"{Path(command[0]).name} exited {result.returncode}")
    return result.stdout


def _inside(value, root, description):
    path = Path(value).resolve()
    if not path.is_relative_to(root):
        raise ValueError(f"{description} resolved outside its expected directory")
    if not path.exists():
        raise ValueError(f"{description} is missing")
    return path


def verify_cpu(package, build, tools, identity, pixels, *, dimensions=(4, 4)):
    """Build and run the shipped CMake sample for a native target.

    The sample emits bindings.txt with executable, linked library and package
    config paths. Its JSON output identifies the header and observed pixels.
    For other execution environments, record observed evidence with observe().
    """
    package = Path(package).resolve()
    build = Path(build).resolve()
    if build.is_relative_to(package) or (build.exists() and any(build.iterdir())):
        raise ValueError("verification needs an empty build directory outside the package")
    env = {name: os.environ[name] for name in ("PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP")
           if name in os.environ}
    env["LC_ALL"] = "C"
    build.mkdir(parents=True, exist_ok=True)
    machine = {"AMD64": "x64", "x86_64": "x64", "ARM64": "arm64",
               "arm64": "arm64", "aarch64": "arm64"}.get(platform.machine())
    system = {"Darwin": "macos", "Windows": "windows", "Linux": "linux"}.get(platform.system())
    environment = tools.identity()
    flags = subprocess.list2cmdline(tools.flags) if system == "windows" else shlex.join(tools.flags)
    try:
        if not system or not machine or identity.target != f"{system}-{machine}":
            raise ValueError("native execution environment does not match the target")
        if digest(package / "build-info.json") != identity.build_info_sha256:
            raise ValueError("package build metadata differs from verification identity")
        sample = _inside(package / "examples/minimal", package, "consumer source")
        _run([str(tools.cmake), "-S", str(sample), "-B", str(build), "-G", "Ninja",
              "-DCMAKE_BUILD_TYPE=Release", f"-DCMAKE_MAKE_PROGRAM={tools.ninja}",
              f"-DCMAKE_CXX_COMPILER={tools.compiler}", f"-DCMAKE_CXX_FLAGS={flags}",
              f"-DCMAKE_PREFIX_PATH={package}", "-DCMAKE_FIND_USE_PACKAGE_REGISTRY=OFF",
              "-DCMAKE_FIND_USE_SYSTEM_PACKAGE_REGISTRY=OFF"], env, build)
        executable, library, config = (build / "bindings.txt").read_text(encoding="utf-8").splitlines()
        library = _inside(library, package, "linked library")
        config = _inside(config, package, "package configuration")
        _run([str(tools.cmake), "--build", str(build), "--parallel", "2"], env, build)
        executable = _inside(executable, build, "consumer executable")
        command = [str(executable)]
        data = contracts.decode(_run(command, env, build))
        header = _inside(data["header"], package, "included header")
        matches = ((data["width"], data["height"]) == dimensions
                   and (data["background"], data["interior"]) == pixels)
        if not matches:
            raise ValueError(f"pixel mismatch: expected {dimensions}, {pixels}; "
                             f"observed {(data['width'], data['height'])}, "
                             f"{(data['background'], data['interior'])}")
        if data["actual_backend"] != "cpu":
            raise ValueError("consumer did not report CPU rendering")
        evidence = {"executed": data["executed"], "exit_status": 0, "readback": True,
                    "actual_backend": data["actual_backend"], "command": [executable.relative_to(build).as_posix()],
                    "environment": environment, "target": identity.target,
                    "build_info_sha256": identity.build_info_sha256}
        result = observe(identity, "cpu", evidence)
    except OSError as error:
        print(error, file=sys.stderr)
        result = observe(identity, "cpu", None, failure="consumer input or output could not be read")
    except (ValueError, TypeError, KeyError) as error:
        result = observe(identity, "cpu", None, failure=str(error))
    else:
        print(f"{identity.target}: header={header}; library={library}; configuration={config}")
    record = {"schema_version": 1, "results": [result]}
    validate_reuse(record, identity, environment)
    return record
