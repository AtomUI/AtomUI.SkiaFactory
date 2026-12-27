"""Assemble and independently verify a relocatable Skia developer archive."""

import argparse
import gzip
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import tarfile
import tempfile

from scripts import contracts
from scripts.resolve import digest
from scripts.targets import archive_name, load_platforms

ROOT = Path(__file__).resolve().parents[1]
TEMPLATES = ROOT / "scripts/templates"
SYSTEMS = {"linux": "Linux", "windows": "Windows", "macos": "Darwin", "android": "Android"}
APPLE_BUNDLES = {"ios", "tvos", "maccatalyst"}


def relative_path(name):
    path = PurePosixPath(name)
    if (name != path.as_posix() or path.is_absolute()
            or not name or any(part in {".", ".."} for part in path.parts)
            or re.search(r"[\\:\x00-\x1f]", name)):
        raise ValueError(f"invalid package path: {name}")
    return path


def read_source(root, name):
    path = root / relative_path(name)
    if path.resolve() != path or not path.is_file():
        raise ValueError(f"invalid or linked source path: {name}")
    return path


def cmake_atom(value, *, path=False):
    if not value or any(ch in value for ch in ('"', '$', '\\', ';', '\n', '\r')):
        raise ValueError(f"unsafe CMake input: {value!r}")
    if path:
        relative_path(value)
        value = "${_skia_prefix}/" + value
    return '"' + value + '"'


def cmake_config(target):
    usage = target["usage"]
    libraries = [cmake_atom(item, path=True) for item in usage["libraries"]]
    frameworks = [cmake_atom("-framework " + name) for name in usage["frameworks"]]
    properties = {
        "IMPORTED_LOCATION": [libraries[0]],
        "INTERFACE_INCLUDE_DIRECTORIES": [cmake_atom(item, path=True) for item in usage["includes"]],
        "INTERFACE_COMPILE_DEFINITIONS": [cmake_atom(item) for item in usage["defines"]],
        "INTERFACE_COMPILE_OPTIONS": [cmake_atom(item) for item in usage["compile"]],
        "INTERFACE_LINK_LIBRARIES": libraries[1:] + frameworks,
        "INTERFACE_LINK_OPTIONS": [cmake_atom(item) for item in usage["link"]],
    }
    commands = ["  set_property(TARGET SkiaFactory::skia PROPERTY " + key + " " + " ".join(values) + ")"
                for key, values in properties.items() if values]
    text = (TEMPLATES / "SkiaFactoryConfig.cmake.in").read_text(encoding="utf-8")
    return (text.replace("@system@", SYSTEMS[target["target"]["os"]])
            .replace("@arch@", target["target"]["arch"])
            .replace("@properties@", "\n".join(commands)))


def output_directory(info, target):
    base = "out/Release-" + info["target_name"]
    return f"{base}/{target['target']['id']}" if len(info["targets"]) > 1 else base


def layout_allowed(name, info):
    path = relative_path(name)
    if path.suffix in {".a", ".lib"}:
        declared = {library for item in info["targets"] for library in item["usage"]["libraries"]}
        return name in declared or any(library.endswith(".xcframework") and name.startswith(library + "/")
                                       for library in declared)
    if path.parts[0] in {"include", "modules", "src", "third_party"}:
        return path.suffix in {".h", ".hpp", ".inc", ".inl"}
    if name.startswith("licenses/"):
        return len(path.parts) >= 2
    if name.startswith("examples/minimal/"):
        allowed = {".c", ".cc", ".cpp", ".h", ".hpp", ".mm", ".m", ".sh", ".cmake", ".txt", ".md",
                   ".xcconfig", ".xcscheme", ".pbxproj", ".plist", ".json", ".js", ".css", ".html"}
        return (path.name != "CMakeCache.txt" and path.suffix in allowed and
                not any(part.startswith(".") or part in {"CMakeFiles", "build"} for part in path.parts))
    if name.startswith("out/Release-" + info["target_name"] + "/"):
        return path.name == "args.gn" or path.suffix in {".a", ".lib"} or (
            ".xcframework/" in name and path.name == "Info.plist")
    if (path.name in {"CMakeCache.txt", "CMakeLists.txt"} or "CMakeFiles" in path.parts
            or path.suffix in {".c", ".cpp", ".cc", ".cxx", ".m", ".mm", ".o", ".obj", ".cmake"}):
        return False
    return any(name in target["usage"]["resources"] for target in info["targets"])


def validate_inputs(info, sizes):
    names = set(sizes)
    nonempty = {name for name, size in sizes.items() if size > 0}
    licenses = {"licenses/skia.txt", *(dep["license"] for dep in info["dependencies"])}
    if any(not name.startswith("licenses/") or name not in nonempty for name in licenses):
        raise ValueError("missing package license")
    kernel = info["targets"][0]["target"]["os"]
    sample = {name.removeprefix("examples/minimal/") for name in nonempty if name.startswith("examples/minimal/")}
    if kernel in SYSTEMS:
        ready = "main.cpp" in sample
    elif kernel in APPLE_BUNDLES:
        ready = any(name.endswith(".xcodeproj/project.pbxproj") for name in sample)
    else:
        ready = {"build.sh", "index.html"} <= sample
    if not ready:
        raise ValueError("missing or empty platform sample entry")
    for item in info["targets"]:
        usage = item["usage"]
        if not all(any(name.startswith(include + "/") and PurePosixPath(name).suffix in {".h", ".hpp", ".inc", ".inl"}
                       for name in nonempty) for include in usage["includes"]):
            raise ValueError("declared include directory has no nonempty headers")
        for library in usage["libraries"]:
            if not (library in nonempty or kernel in APPLE_BUNDLES and library.endswith(".xcframework")
                    and library + "/Info.plist" in nonempty
                    and any(name.startswith(library + "/") and name.endswith(".a") for name in nonempty)):
                raise ValueError(f"missing or empty library {library}")
        if not set(usage["resources"]) <= names:
            raise ValueError("missing declared resource")
        if output_directory(info, item) + "/args.gn" not in names:
            raise ValueError("missing GN arguments for target")
        groups = [item["build"], *item["build"]["overrides"].values()]
        flags = [flag for group in groups for values in group.get("compile", {}).values() for flag in values]
        macros = {flag[2:] for flag in flags if flag.startswith(("-D", "/D"))}
        if any(re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*(?:=[^\r\n]+)?", define) is None for define in usage["defines"]):
            raise ValueError("invalid public macro")
        if not set(usage["defines"]) <= macros:
            raise ValueError("public macro does not match the actual build")


def validate_run_note(note):
    if not isinstance(note, str) or not note.strip() or re.search(r"(?i)(?:/(?:home|Users|tmp)/|[A-Za-z]:[\\/])", note):
        raise ValueError("missing or unsafe sample run instructions")


def readme(info, note):
    validate_run_note(note)
    lines = ["# " + info["tag"] + " · " + info["target_name"], "",
             "Use the matching platform SDK. See build-info.json for the ABI and declared usage.", "",
             "| Target | Minimum | Runtime requirements |", "| --- | --- | --- |"]
    for entry in info["targets"]:
        target = entry["target"]
        lines.append("| " + " | ".join((target["id"], target["minimum"], ", ".join(entry["usage"]["requires"]))) + " |")
    kernel = info["targets"][0]["target"]["os"]
    if kernel in SYSTEMS and kernel != "android":
        lines += ["", "From the package root, configure and run examples/minimal with the matching toolchain.", "",
                  "```sh", 'cmake -S "examples/minimal" -B "example build" -DCMAKE_BUILD_TYPE=Release',
                  'cmake --build "example build" --config Release', 'ctest --test-dir "example build" -C Release --output-on-failure', "```", "",
                  "To use the package in your own project, set CMAKE_PREFIX_PATH to the package root.", "",
                  "```cmake", "find_package(SkiaFactory CONFIG REQUIRED)", "target_link_libraries(app PRIVATE SkiaFactory::skia)", "```"]
    elif kernel == "android":
        lines += ["", "Configure examples/minimal with the NDK toolchain and the matching Android API and ABI.",
                  "Run the resulting sample on a matching Android device."]
    elif kernel in APPLE_BUNDLES:
        lines += ["", "Open the project in examples/minimal using Xcode. Choose the matching device or simulator."]
    else:
        lines += ["", "Use the required Emscripten version. Run examples/minimal/build.sh and open the generated sample page."]
    return "\n".join(lines + ["", note, ""])


def render(info, note):
    files = {"README.md": readme(info, note).encode(), "build-info.json": (json.dumps(info, separators=(",", ":")) + "\n").encode()}
    for item in info["targets"]:
        path = output_directory(info, item) + "/defines.txt"
        files[path] = "".join(define + "\n" for define in item["usage"]["defines"]).encode()
    if info["targets"][0]["target"]["os"] in SYSTEMS:
        files["lib/cmake/SkiaFactory/SkiaFactoryConfig.cmake"] = cmake_config(info["targets"][0]).encode()
        files["examples/minimal/CMakeLists.txt"] = (TEMPLATES / "CMakeLists.txt.in").read_bytes()
        if "resources/icudtl.dat" in info["targets"][0]["usage"]["resources"]:
            files["examples/minimal/CMakeLists.txt"] += (
                b'set_property(TARGET consumer PROPERTY MSVC_RUNTIME_LIBRARY "MultiThreaded")\n'
                b'add_custom_command(TARGET consumer POST_BUILD COMMAND "${CMAKE_COMMAND}" -E copy_if_different '
                b'"${CMAKE_CURRENT_LIST_DIR}/../../resources/icudtl.dat" "$<TARGET_FILE_DIR:consumer>" VERBATIM)\n'
            )
    return files


def archive_receipt(path, raw, info):
    result = dict(name=path.name, size=path.stat().st_size, sha256=digest(path),
                  build_info_sha256=hashlib.sha256(raw).hexdigest(),
                  targets=[item["target"] for item in info["targets"]],
                  abi={item["target"]["id"]: item["abi"] for item in info["targets"]},
                  features={item["target"]["id"]: item["features"] for item in info["targets"]},
                  configuration="Release", verification=[])
    if len(info["targets"]) > 1:
        result["xcframework"] = True
    if info["rid"].startswith("browser-"):
        result["emscripten"] = info["rid"].removeprefix("browser-wasm-emscripten-")
    return result


def inspect_archive(path):
    path = Path(path)
    prefix = path.name.removesuffix(".tar.gz")
    with tarfile.open(path, "r:gz") as tar:
        members = {}
        for member in tar:
            relative_path(member.name)
            root, slash, name = member.name.partition("/")
            if root != prefix or not slash or not member.isfile() or name.casefold() in members:
                raise ValueError("archive contains wrong root, duplicate entries, or non-file members")
            members[name.casefold()] = member
        def read(name):
            member = members.get(name.casefold())
            if member is None or member.name != prefix + "/" + name or member.size > (48 if name == "build-info.json" else 16) * 1024 * 1024:
                raise ValueError(f"missing or invalid archive metadata {name}")
            with tar.extractfile(member) as stream:
                return stream.read()
        raw = read("build-info.json")
        info = contracts.decode(raw.decode())
        contracts.validate("build-info", info)
        if path.name != archive_name(info["tag"], load_platforms()[info["rid"]]):
            raise ValueError("archive filename does not match metadata")
        generated = render(info, "fixture")
        for name, content in generated.items():
            observed = read(name)
            if name == "README.md":
                text = observed.decode("utf-8")
                expected = content.decode("utf-8").removesuffix("fixture\n")
                if not text.startswith(expected) or not text.removeprefix(expected).strip():
                    raise ValueError("missing sample instructions or incompatible guide")
            elif name != "build-info.json" and observed != content:
                raise ValueError(f"archive consumer configuration differs from usage: {name}")
        names = {member.name.partition("/")[2] for member in members.values()}
        if any(not layout_allowed(name, info) for name in names - generated.keys()):
            raise ValueError("archive contains a member outside the package layout")
        validate_inputs(info, {member.name.partition("/")[2]: member.size for member in members.values()})
        for name in names:
            if name.startswith("licenses/") and not members[name.casefold()].size:
                raise ValueError("empty license file")
            if name.endswith("/args.gn"):
                text = read(name).decode("utf-8")
                if not text.strip() or re.search(r'(?i)(?:/(?:home|Users|tmp|private|opt|mnt)/|[A-Z]:[\\/]|(?:token|password|secret)\s*=)', text):
                    raise ValueError("missing or unredacted GN arguments")
    return archive_receipt(path, raw, info)


class CheckedStream:
    def __init__(self, stream):
        self.stream = stream
        self.hash = hashlib.sha256()

    def read(self, size):
        data = self.stream.read(size)
        self.hash.update(data)
        return data


def assemble(root, spec, output_dir):
    root, output_dir = Path(root).resolve(), Path(output_dir).resolve()
    if output_dir.is_relative_to(ROOT):
        raise ValueError("output directory must be outside the repository")
    info = spec["build_info"]
    contracts.validate("build-info", info)
    build_records = spec["build_records"]
    if set(build_records) != {item["target"]["id"] for item in info["targets"]}:
        raise ValueError("build records do not match the target set")
    for item in info["targets"]:
        entry = build_records[item["target"]["id"]]
        if any(entry["target"].get(key) != item["target"][key] for key in ("id", "os", "arch", "variant")) or entry["build"] != item["build"]:
            raise ValueError("build record differs from package metadata")
    generated = render(info, spec["run_note"])
    sources = {}
    known = {name.casefold() for name in generated}
    for name, entry in spec["files"].items():
        if name.casefold() in known or not layout_allowed(name, info):
            raise ValueError(f"invalid or duplicate package layout entry: {name}")
        candidate = read_source(root, entry["source"])
        if not re.fullmatch(r"[0-9a-f]{64}", entry["sha256"]):
            raise ValueError(f"input digest mismatch: {name}")
        sources[name] = (candidate, entry["sha256"])
        known.add(name.casefold())
    validate_inputs(info, {name: path.stat().st_size for name, (path, _) in sources.items()})
    filename = archive_name(info["tag"], load_platforms()[info["rid"]])
    prefix = filename.removesuffix(".tar.gz")
    output_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".package-", dir=output_dir) as staging:
        path = Path(staging) / filename
        with path.open("xb") as raw, gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as compressed:
            with tarfile.open(fileobj=compressed, mode="w|") as tar:
                for name in sorted(set(sources) | set(generated)):
                    member = tarfile.TarInfo(f"{prefix}/{name}")
                    member.mode = 0o755 if name == "examples/minimal/build.sh" else 0o644
                    if name in sources:
                        candidate, expected = sources[name]
                        with candidate.open("rb") as stream:
                            member.size = os.fstat(stream.fileno()).st_size
                            checked = CheckedStream(stream)
                            tar.addfile(member, checked)
                            if checked.hash.hexdigest() != expected or stream.read(1):
                                raise ValueError(f"input digest mismatch: {name}")
                    else:
                        member.size = len(generated[name])
                        tar.addfile(member, io.BytesIO(generated[name]))
        result = inspect_archive(path)
        os.link(path, output_dir / filename)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    build = subparsers.add_parser("assemble")
    for arg in ("source", "spec", "output"):
        build.add_argument("--" + arg, required=True, type=Path)
    inspect = subparsers.add_parser("inspect")
    inspect.add_argument("path", type=Path)
    args = parser.parse_args()
    try:
        result = (assemble(args.source, contracts.decode(args.spec.read_text(encoding="utf-8")), args.output)
                  if args.command == "assemble" else inspect_archive(args.path))
    except (OSError, ValueError, TypeError, KeyError, tarfile.TarError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
