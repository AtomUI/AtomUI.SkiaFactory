"""Run the shipped consumer on an isolated target node. Never infer device coverage."""

import os
import subprocess
from pathlib import Path

from scripts import contracts, package, toolchains, verify
from tools.download import inspect_archive

from . import cache
from .common import ROOT, commit, digest, read, require, workspace, write


def required_checks(key):
    if key.startswith("browser-"):
        return {("structure", None), ("link", None), ("browser", "WebGL2")}
    backends = (
        ("D3D11", "D3D12")
        if key.startswith("win-")
        else (("Vulkan",) if key.startswith(("android-", "linux-")) else ("Metal",))
    )
    return {("structure", None), ("link", None), ("cpu", None), *(("gpu", b) for b in backends)}


def check_platform(receipt, target, results):
    contracts.validate("verification", {"schema_version": 1, "results": results})
    actual = set()
    for item in results:
        require(
            item["target"] == target
            and item["archive_sha256"] == receipt["sha256"]
            and item["status"] == "passed"
            and item["evidence"]["build_info_sha256"] == receipt["build_info_sha256"],
            f"{target}: failed, missing or unrelated verification",
        )
        if item["check"] == "cpu":
            require(item["evidence"].get("actual_backend") in ("cpu", "CPU"), "expected actual CPU rendering")
        actual.add((item["check"], item.get("backend")))
    expected = required_checks(receipt["key"])
    require(actual == expected, f"{target}: missing {expected - actual}, unexpected {actual - expected}")


def check_cache(receipt, results):
    key = receipt["key"]
    if key.startswith("linux-"):
        checks = {"Vulkan": range(8, 16)}
    elif key.startswith("windows-"):
        checks = {"D3D11": range(8, 13), "D3D12": range(13, 18)}
    else:
        checks = {"Metal": range(8, 13)}
    expected = {
        (mode, backend, point)
        for mode in ("Debug", "Release")
        for backend, points in checks.items()
        for point in points
    }
    for item in results:
        point = (item["configuration"], item["backend"], item["point"])
        require(
            point in expected
            and item["status"] == "passed"
            and item["profile"] == key
            and item["manifest_sha256"] == receipt["sha256"]
            and item["exit_status"] == 0
            and type(item["executed"]) is int
            and item["executed"] > 0
            and item["actual_backend"] == item["backend"]
            and item["submitted"] is True
            and item["readback"] is True
            and item["device"]
            and item["environment"],
            f"{key}: invalid cache observation {point}",
        )
        expected.remove(point)
    require(not expected, f"{key}: missing cache observations {sorted(expected)}")


def validate(receipt, target, results):
    require(target in receipt["targets"], "target does not belong to package")
    if receipt["kind"] == "platform":
        check_platform(receipt, target, results)
    else:
        from scripts.atomvm_verify import check
        check(receipt, results)


def linux(archive, sdk, target, root):
    policy = read(ROOT / "manifests/toolchains.json")
    tools = {name: toolchains.prepare_tool(policy, name, root / "tools", root) for name in ("cmake", "ninja", "llvm")}
    cmake = tools["cmake"]["path"]
    lib = Path(tools["llvm"]["path"]).parent.parent / "lib"
    (runtime,) = lib.glob("*/libc++.so.1")
    flags = ("-stdlib=libc++", "-fuse-ld=lld", f"-Wl,-rpath,{runtime.parent}")
    toolset = verify.Toolchain(
        Path(cmake), Path(tools["ninja"]["path"]), Path(tools["llvm"]["components"]["clang++"]), flags
    )
    identity = verify.Identity.from_files(target, archive, sdk / "build-info.json")
    cpu = verify.verify_cpu(sdk, root / "cpu", toolset, identity, (0xFF0000FF, 0xFF00FF00))["results"][0]
    require(cpu["status"] == "passed", cpu.get("reason", "CPU check failed"))
    common = {
        "environment": toolset.identity(),
        "target": target,
        "exit_status": 0,
        "executed": 1,
        "build_info_sha256": identity.build_info_sha256,
    }
    results = [
        cpu,
        verify.observe(identity, "structure", dict(common, command=["inspect_archive"])),
        verify.observe(identity, "link", dict(common, command=["cmake", "--build", "cpu"])),
    ]
    device = os.environ.get("SF_VULKAN_DEVICE")
    require(device, f"{target}: CPU passed, missing SF_VULKAN_DEVICE for hardware verification")
    gpu = root / "gpu"
    subprocess.run(
        [
            cmake,
            "-S",
            sdk / "examples/minimal/vulkan",
            "-B",
            gpu,
            "-G",
            "Ninja",
            "-DCMAKE_BUILD_TYPE=Release",
            f"-DCMAKE_MAKE_PROGRAM={toolset.ninja}",
            f"-DCMAKE_CXX_COMPILER={toolset.compiler}",
            "-DCMAKE_CXX_FLAGS=" + " ".join(flags),
        ],
        check=True,
    )
    subprocess.run([cmake, "--build", gpu, "--parallel", "2"], check=True)
    data = contracts.decode(subprocess.check_output([gpu / "vulkan", device], text=True))
    require((data["background"], data["interior"]) == (0xFF0000FF, 0xFF00FF00), "GPU pixels differ")
    proof = dict(common, command=["vulkan"])
    for field in ("actual_backend", "device", "executed", "submitted", "readback"):
        proof[field] = data[field]
    results.append(verify.observe(identity, "gpu", proof, backend="Vulkan"))
    return results


def run(row, target, ref, kind):
    root = workspace()
    directory = root / "input"
    receipt = read(directory / "receipt.json")
    require(
        receipt["key"] == row["key"] and receipt["kind"] == kind and target in row["targets"],
        "unexpected verification scope",
    )
    file = directory / package.relative_path(receipt["name"])
    require(digest(file) == receipt["sha256"], "candidate bytes changed")
    if kind == "cache":
        location = cache.restore(row, root, directory)
    else:
        observed = package.inspect_archive(file)
        require(observed["build_info_sha256"] == receipt["build_info_sha256"], "build metadata mismatch")
        top = file.name.removesuffix(".tar.gz")
        location = root / "moved SDK"
        inspect_archive(file, top, root, extracting=True)
        (root / top).rename(location)
    if kind == "platform" and row["key"].startswith("linux-"):
        results = linux(file, location, target, root)
    else:
        probe = Path(os.environ["SF_PROBE"])
        require(probe.is_absolute() and not probe.resolve().is_relative_to(root), "untrusted probe")
        raw = subprocess.check_output(
            [probe, kind, target, location, directory / "receipt.json"], cwd=root, text=True, timeout=5400
        )
        results = contracts.decode(raw)["results"]
    if kind == "cache":
        from scripts.atomvm_verify import check
        check(receipt, results, location)
    else:
        validate(receipt, target, results)
    write(
        root / "verification/verification.json",
        {"kind": kind, "key": target, "producer": commit(), "package": ref, "results": results},
    )
