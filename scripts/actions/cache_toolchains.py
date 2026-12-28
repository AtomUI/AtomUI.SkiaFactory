"""Explicit platform toolchain choices for the two hosted x64 cache recipes."""
import os
from pathlib import Path
import re
import shutil
import subprocess

from scripts import toolchains
from .common import digest, read, require, write

PINS = "cmake/toolchains/windows-msvc-pins.cmake"
MANIFEST = "tools/dev_env/manifest.json"


def windows_inputs(settings, env, servicing):
    """Read the values set by the selected stable x64 developer command prompt."""
    require(settings["toolchain"]["visual_studio"] == "latest-stable", "unsupported Windows selector")
    versions = {name: env[key].rstrip("\\/") for name, key in
                (("vs", "VSCMD_VER"), ("toolset", "VCTOOLSVERSION"), ("sdk", "WINDOWSSDKVERSION"))}
    require(env["VSCMD_ARG_TGT_ARCH"] == env["VSCMD_ARG_HOST_ARCH"] == "x64", "expected x64 VS and CRT")
    require(re.fullmatch(r"\d+\.\d+\.\d+", versions["vs"]) and
            re.fullmatch(r"14\.\d+\.\d+", versions["toolset"]) and
            re.fullmatch(r"10\.0\.\d+\.0", versions["sdk"]) and
            re.fullmatch(re.escape(versions["sdk"].rsplit(".", 1)[0]) + r"\.\d+", servicing),
            "inconsistent VS, MSVC or SDK version")
    return dict(versions, servicing=servicing)


def windows_recipe(consumer, recipe, root, settings):
    """Bind both the unmodified consumer checker and vcpkg to the same derived inputs."""
    bin_dir = Path(os.environ["WINDOWSSDKVERBINPATH"]) / "x64"
    cmd = ('$v = (Get-Item -LiteralPath $env:SF_SDK_FILE).VersionInfo; '
           '"$($v.FileMajorPart).$($v.FileMinorPart).$($v.FileBuildPart).$($v.FilePrivatePart)"')
    servicing = subprocess.check_output(
        ["pwsh", "-NoProfile", "-Command", cmd], text=True,
        env=dict(os.environ, SF_SDK_FILE=str(bin_dir / "rc.exe"))).strip()
    actual = windows_inputs(settings, os.environ, servicing)
    derived = root / "selected"
    # Only the isolated projection changes. Keep the consumer checkout and read-only snapshot intact.
    for key in (PINS, MANIFEST):
        require(digest(consumer / key) == digest(recipe / key), "consumer differs from approved snapshot")
    shutil.copytree(consumer, derived, ignore=shutil.ignore_patterns(".git"))
    manifest = read(derived / MANIFEST)
    profile = manifest["profiles"][settings["profile_id"]]
    require(profile["toolset"] == settings["toolchain"]["toolset"], "different MSVC toolset family")
    profile.update(vs=actual["vs"], sdk=actual["servicing"])
    write(derived / MANIFEST, manifest)
    pins = derived / PINS
    text = pins.read_text(encoding="utf-8")
    for key, version in [("MSVC_TOOLSET_VERSION", actual["toolset"]), ("WINDOWS_SDK_VERSION", actual["sdk"])]:
        text, count = re.subn(rf'^set\(ATOMVM_{key} "[0-9.]+"\)$',
                              f'set(ATOMVM_{key} "{version}")', text, flags=re.M)
        require(count == 1, f"missing or ambiguous Windows setting: {key}")
    pins.write_bytes(text.encode())
    actual["pins_sha256"] = digest(pins)
    return derived, actual


def intel_xcode(profile):
    developer = Path(f"/Applications/Xcode_{profile['xcode']}.app/Contents/Developer").resolve(strict=True)
    env = dict(os.environ, DEVELOPER_DIR=str(developer))
    def selected(*args):
        return subprocess.check_output(args, env=env, text=True, timeout=30).strip()

    require(toolchains.host_key() == "macos-x64" and selected("uname", "-m") == "x86_64",
            "Intel cache requires a native Intel runner")
    require(selected("xcodebuild", "-version").splitlines()[0] == "Xcode " + profile["xcode"]
            and selected("xcrun", "--sdk", "macosx", "--show-sdk-version") == profile["sdk"],
            "wrong Xcode or macOS SDK")
    binary = Path(selected("xcrun", "--sdk", "macosx", "--find", "clang"))
    require(binary.resolve().is_relative_to(developer), "Apple Clang is outside the selected Xcode")
    for driver in (binary, binary.with_name("clang++")):
        toolchains.check_arch(driver, "macos-x64")
        require(selected(driver, "-dumpmachine").startswith("x86_64-apple-"), "wrong compiler architecture")
    version = selected(binary, "--version").splitlines()[0]
    require(version.startswith("Apple clang version "), "expected the Xcode compiler")
    return binary, dict(compiler=version, xcode=profile["xcode"], sdk=profile["sdk"],
                        minimum=profile["deployment_target"], arch="x86_64")
