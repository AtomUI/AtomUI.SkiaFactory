"""Resolve only requested host tools from preinstallation or verified assets."""

import argparse
import json
import platform
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import sys
import tarfile
from urllib.parse import urlsplit
import zipfile

from scripts.fetch import REPOSITORY, obtain
from scripts.resolve import digest, unique_fields


class ToolDigestMismatch(ValueError):
    """A tool that claims a pinned location has unexpected bytes."""


def host_key():
    system = {"Darwin": "macos", "Linux": "linux", "Windows": "windows"}.get(platform.system())
    machine = {"x86_64": "x64", "amd64": "x64", "aarch64": "arm64", "arm64": "arm64"}.get(platform.machine().lower())
    if not system or not machine:
        raise ValueError("unsupported tool host")
    return f"{system}-{machine}"


def llvm_member(info):
    parts = PurePosixPath(info.name).parts
    if len(parts) < 2:
        return info.isdir()
    _, section, *rest = parts
    if "license" in parts[-1].lower() or parts[-1] in {"COPYING", "NOTICE"}:
        return True
    if section == "bin":
        stem = Path(parts[-1]).stem if parts[-1].endswith(".exe") else parts[-1]
        return info.isdir() and not rest or bool(re.fullmatch(
            r"clang(?:-[0-9]+|[+][+]|-cl|-scan-deps)?|(?:ld\.|wasm-)?lld(?:-link)?|llvm-(?:ar|lib|ranlib|nm|objcopy|readelf|strip)",
            stem))
    if section == "include":
        # libc++ also ships target-specific headers under include/<triple>/c++.
        return not rest or rest[0] == "c++" or (len(rest) > 1 and rest[1] == "c++")
    if section in {"lib", "lib64"}:
        return (not rest or rest[0] in {"clang", "c++"} or parts[-1].startswith(
            ("libc++", "libunwind", "libclang-cpp", "libLLVM", "libclang_rt", "libomp", "libLTO")))
    return False


def checked_tar_member(info, directory, llvm):
    if llvm and not llvm_member(info):
        return None
    if info.isfile() and info.size > shutil.disk_usage(directory).free:
        raise ValueError("insufficient disk space for tool member extraction")
    return tarfile.data_filter(info, directory)


def extract_asset(archive, name, directory, executable):
    """Expand verified archives inside a fresh private directory."""
    llvm = executable in {"clang", "clang-cl.exe"}

    def archive_filter(info, path):
        return checked_tar_member(info, path, llvm)

    if name.endswith(".zip"):
        with zipfile.ZipFile(archive) as package:
            paths = set()
            for member in package.infolist():
                parts = PurePosixPath(member.filename)
                canonical = str(parts).casefold()
                if (canonical in paths or parts.is_absolute() or ".." in parts.parts or "\\" in member.filename
                        or ":" in member.filename or stat.S_ISLNK(member.external_attr >> 16)):
                    raise ValueError(f"invalid zip path: {member.filename}")
                paths.add(canonical)
            if sum(member.file_size for member in package.infolist()) > shutil.disk_usage(directory).free:
                raise ValueError("insufficient disk space for tool archive")
            package.extractall(directory)
    elif name.endswith(".tar.zst"):
        # The verified LLVM distribution uses a 1 GiB Zstandard window.
        options = ["--memory=1024MB"] if llvm else []
        with subprocess.Popen(["zstd", "-dc", *options, "--", str(archive)], stdout=subprocess.PIPE) as process:
            try:
                with tarfile.open(fileobj=process.stdout, mode="r|") as package:
                    package.extractall(directory, filter=archive_filter)
                while process.stdout.read(1024 * 1024):
                    pass
            except BaseException:
                process.kill()
                raise
            if process.wait():
                raise ValueError("cannot decompress tool archive")
    elif name.endswith(".tar.gz"):
        with tarfile.open(archive, "r:gz") as package:
            package.extractall(directory, filter=archive_filter)
    elif executable.startswith("vcpkg"):
        shutil.copyfile(archive, directory / executable)
    else:
        raise ValueError(f"unsupported tool archive format: {name}")


def check_arch(path, host):
    with path.open("rb") as stream:
        magic = stream.read(64)
        if magic.startswith(b"\x7fELF"):
            machine = int.from_bytes(magic[18:20], "little" if magic[5] == 1 else "big")
            expected = 183 if host.endswith("-arm64") else 62
            if not host.startswith("linux-") or machine != expected:
                raise ValueError(f"unexpected host architecture for {path}")
        elif magic.startswith(b"MZ"):
            stream.seek(int.from_bytes(magic[60:64], "little"))
            pe = stream.read(6)
            expected = 0xAA64 if host.endswith("-arm64") else 0x8664
            if not host.startswith("windows-") or pe[:4] != b"PE\0\0" or int.from_bytes(pe[4:6], "little") != expected:
                raise ValueError(f"unexpected host architecture for {path}")
        elif host.startswith("macos-") and magic[:4] in (b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe"):
            expected = 0x0100000C if host.endswith("-arm64") else 0x01000007
            if magic.startswith(b"\xcf"):
                machines = [int.from_bytes(magic[4:8], "little")]
            else:
                count = int.from_bytes(magic[4:8], "big")
                if not 1 <= count <= 16:
                    raise ValueError(f"invalid universal executable: {path}")
                stream.seek(8)
                machines = [int.from_bytes(stream.read(20)[:4], "big") for _ in range(count)]
            if expected not in machines:
                raise ValueError(f"unexpected host architecture for {path}")


def inspect_tool(path, name, spec, host):
    path = Path(path).resolve()
    check_arch(path, host)
    if "sha256" in spec and digest(path) != spec["sha256"]:
        raise ToolDigestMismatch(f"{name} executable digest mismatch")
    output = subprocess.check_output([str(path), "version" if name == "vcpkg" else "--version"],
                                     stderr=subprocess.STDOUT, text=True, timeout=20)
    expected = spec.get("exact") or spec.get("series")
    if not expected:
        raise ValueError(f"no pinned identity supplied for {name}")
    if name == "vcpkg":
        version = re.search(r"\b\d{4}-\d{2}-\d{2}\b", output)
        revision = spec.get("revision")
        if revision and revision not in output:
            raise ValueError("vcpkg revision mismatch")
    elif name == "gn":
        revision = spec.get("revision")
        printed = re.search(r"\(([0-9a-f]{10,40})\)", output)
        if (not isinstance(revision, str) or not re.fullmatch(r"[0-9a-f]{40}", revision)
                or printed is None or not revision.startswith(printed[1])):
            raise ValueError("GN revision mismatch")
        if not spec.get("sha256") or not revision:
            raise ValueError("GN requires a frozen digest and revision")
        version = re.search(r"(?m)^\d+\b", output)
    else:
        version = re.search(r"\b\d+\.\d+(?:\.\d+)?\b", output)
    actual = version[0] if version else ""
    if actual != expected and not ("series" in spec and actual.startswith(expected + ".")):
        raise ValueError(f"{name} version mismatch: {actual} != {expected}")
    components = {}
    component_sha256 = {}
    if name == "llvm":
        exe = ".exe" if host.startswith("windows-") else ""
        names = ("clang-cl", "lld-link", "llvm-lib") if exe else ("clang++", "llvm-ar")
        if host.startswith("linux-"):
            names += ("ld.lld",)
        for component in names:
            binary = path.parent / (component + exe)
            check_arch(binary, host)
            # llvm-lib is the MSVC-compatible entry point of llvm-ar. It treats
            # --version as a filename, so only use the byte-identical ar driver.
            probe = binary
            if component == "llvm-lib":
                probe = binary.with_name("llvm-ar.exe")
                if digest(probe) != digest(binary):
                    raise ValueError("llvm-lib differs from the verified LLVM archiver")
            reported = subprocess.check_output([str(probe), "--version"], stderr=subprocess.STDOUT,
                                               text=True, timeout=20)
            match = re.search(r"\b\d+\.\d+\.\d+\b", reported)
            if not match or match[0] != expected:
                raise ValueError(f"LLVM component {component} version mismatch: {reported.strip()}")
            components[component] = str(binary)
            component_sha256[component] = digest(binary)
        resource = Path(subprocess.check_output([str(path), *(["--driver-mode=gcc"] if exe else []), "-print-resource-dir"], text=True, timeout=20).strip())
        if not (resource / "include/stddef.h").is_file():
            raise ValueError("LLVM resource headers missing")
        if host.startswith("linux-"):
            prefix = path.parent.parent
            if not (prefix / "include/c++/v1/vector").is_file():
                raise ValueError("LLVM libc++ headers missing")
            if any(not any((prefix / "lib").glob(f"**/{library}"))
                   for library in ("libc++.a", "libc++abi.a")):
                raise ValueError("LLVM runtime libraries missing")
    return {"path": str(path), "version": actual, "sha256": digest(path), "components": components,
            "component_sha256": component_sha256}


def prepare_tool(manifest, name, cache, workdir, *, preinstalled=None, offline=False,
                 opener=None, host=None, override=None):
    host = host or host_key()
    cache, workdir = Path(cache).resolve(), Path(workdir).resolve()
    if any(path.is_relative_to(REPOSITORY) for path in (cache, workdir)):
        raise ValueError("tool workdir and cache must be outside the repository")
    spec = dict(manifest["tools"][name])
    for key, value in (override or {}).items():
        if key in spec and spec[key] != value:
            raise ValueError(f"{name} override conflicts with fixed field {key}")
        spec[key] = value
    executable = {"llvm": "clang-cl" if host.startswith("windows-") else "clang",
                  "python": "python" if host.startswith("windows-") else "python3"}.get(name, name)
    if host.startswith("windows-"):
        executable += ".exe"
    candidate = preinstalled or (sys.executable if name == "python" else shutil.which(executable))
    if candidate:
        try:
            return {**inspect_tool(candidate, name, spec, host), "source": "preinstalled"}
        except ToolDigestMismatch:
            raise
        except (OSError, ValueError, subprocess.SubprocessError):
            if preinstalled and not spec.get("binaries"):
                raise
    binaries = spec.get("binaries", {})
    asset = binaries.get(host) or (binaries.get("macos-universal") if host.startswith("macos-") else None)
    if not asset:
        raise ValueError(f"no verified {name} is available for {host}")
    cached = (Path(cache) / asset["sha256"]).is_file()
    archive = obtain(asset, cache, offline=offline, opener=opener)
    directory = Path(workdir) / name
    directory.mkdir()
    extract_asset(archive, urlsplit(asset["url"]).path, directory, executable)
    executables = [path for path in directory.rglob(executable) if path.is_file()]
    if name == "cmake":
        # The distribution includes share/bash-completion/completions/cmake.
        executables = [path for path in executables if path.parent.name == "bin"]
    if len(executables) != 1:
        raise ValueError(f"tool archive does not contain a unique {executable}")
    if not host.startswith("windows-"):
        executables[0].resolve().chmod(executables[0].stat().st_mode | stat.S_IXUSR)
    return {**inspect_tool(executables[0], name, spec, host),
            "source": "cache" if cached else "download", "asset_sha256": asset["sha256"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tool")
    parser.add_argument("--manifest", type=Path, default=Path("manifests/toolchains.json"))
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--workdir", type=Path, required=True)
    parser.add_argument("--preinstalled", type=Path)
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--identity", type=Path, help="additional identity from the frozen SDK or source recipe")
    args = parser.parse_args()
    try:
        manifest = json.loads(args.manifest.read_text(), object_pairs_hook=unique_fields)
        override = (json.loads(args.identity.read_text(), object_pairs_hook=unique_fields)
                    if args.identity else None)
        result = prepare_tool(manifest, args.tool, args.cache, args.workdir,
                              preinstalled=args.preinstalled, offline=args.offline, override=override)
    except (ValueError, KeyError, OSError, subprocess.SubprocessError, tarfile.TarError, zipfile.BadZipFile) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
