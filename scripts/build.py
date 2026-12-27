"""Build one explicit GN target and record its effective Ninja commands."""

import argparse
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path, PurePosixPath

from scripts.resolve import digest, unique_fields
from scripts.targets import load_platforms
from scripts.toolchains import host_key, inspect_tool
from scripts.workspace import REPOSITORY

MANIFEST = REPOSITORY / "manifests/toolchains.json"


def build_identity(profile, source, tools):
    """Bind the chosen recipe, source revision and resolved tool identities."""
    identity = {"profile": profile, "source": source, "tools": tools}
    encoded = json.dumps(identity, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def select_sdk(profile, combinations):
    allowed = [item for item in combinations
               if all(item.get(key) == profile[key] for key in ("host", "target", "sdk"))
               and re.fullmatch("[0-9a-f]{64}", item.get("files_sha256", ""))]
    if len(allowed) != 1:
        raise ValueError("missing or ambiguous SDK for requested host, target and version")
    return allowed[0]


def split_command(command):
    if os.name != "nt":
        return shlex.split(command)
    import ctypes
    from ctypes import wintypes

    argv_parser = ctypes.windll.shell32.CommandLineToArgvW
    argv_parser.argtypes = (wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_int))
    argv_parser.restype = ctypes.POINTER(wintypes.LPWSTR)
    count = ctypes.c_int()
    vector = argv_parser(command, ctypes.byref(count))
    if not vector:
        raise ValueError("invalid Windows build command")
    try:
        return vector[:count.value]
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.cast(vector, ctypes.c_void_p))


def scrub(argument, roots):
    for label, root in sorted(roots.items(), key=lambda item: len(str(item[1])), reverse=True):
        for spelling in (str(root), root.as_posix()):
            argument = re.sub(re.escape(spelling) + r"(?=$|[/\\\"])", lambda _, token=label: token, argument)
    if re.search(r"(?i)(?:secret|token|password|api[_-]?key)\s*=", argument):
        raise ValueError("command contains a sensitive parameter")
    if re.search('(?:^|[=:"\']|-I|-L|/I)(?:[A-Za-z]:[/\\\\]|/(?:home|Users|tmp|private|opt|usr|var|mnt)/)', argument, re.IGNORECASE):
        raise ValueError("command refers to an unregistered absolute path")
    return argument


def record_gn(arguments, roots):
    """Normalize Skia's documented host paths in GN declarations only."""
    default_paths = {
        ("skia_system_freetype2_include_path", '"/usr/include/freetype2"'): '"$SYSTEM_FREETYPE_INCLUDE"',
        ("win_sdk", '"C:/Program Files (x86)/Windows Kits/10"'): '"$WINDOWS_SDK_DEFAULT"',
    }
    result = {}
    for argument in arguments:
        name = argument["name"]
        values = {}
        for key in ("current", "default"):
            if field := argument.get(key):
                value = field["value"]
                placeholder = default_paths.get((name, value)) if key == "default" else None
                values[key] = placeholder if placeholder else scrub(value, roots)
        result[name] = values
    return result


def command_args(row, roots):
    args = row.get("arguments") or split_command(row["command"])
    result = []
    for item in args:
        if item.startswith("@"):
            rsp = (Path(row["directory"]) / item[1:]).resolve()
            if not any(rsp.is_relative_to(root) for root in roots.values()):
                raise ValueError("response file outside the build roots")
            expansion = split_command(rsp.read_text(encoding="utf-8-sig"))
            if any(arg.startswith("@") for arg in expansion):
                raise ValueError("nested response file cannot be captured")
            result.extend(expansion)
        else:
            result.append(item)
    return [scrub(arg, roots) for arg in result]


def capture(commands, roots, libraries):
    by_output = {row["output"]: row for row in commands if row.get("output")}
    records = {}
    for library in libraries:
        archive = command_args(by_output[library], roots)
        members = {arg: command_args(by_output[arg], roots) for arg in archive
                   if arg in by_output and arg.endswith((".o", ".obj"))}
        if not members:
            raise ValueError(f"no compile commands captured for {library}")
        records[library] = {"compile": members, "archive": archive, "link": None}
    first = libraries[0]
    return {**records[first], "overrides": {key: value for key, value in records.items() if key != first}}


def gn_value(value):
    if type(value) is bool:
        return str(value).lower()
    if type(value) is int:
        return str(value)
    if isinstance(value, str):
        if any(ord(ch) < 32 for ch in value):
            raise ValueError("control character in GN argument")
        return '"' + value.replace("\\", "\\\\").replace('"', '\\"').replace("$", "\\$") + '"'
    if isinstance(value, list):
        return "[" + ", ".join(map(gn_value, value)) + "]"
    raise ValueError("unsupported GN argument type")


def native_tool_table(gn, gn_identity, ninja, clang):
    policy = json.loads(MANIFEST.read_text(encoding="utf-8"))["tools"]
    host = host_key()
    llvm = inspect_tool(clang, "llvm", policy["llvm"], host)
    names = ("clang++", "llvm-ar") if not host.startswith("windows-") else ("clang-cl", "lld-link")
    records = {
        "gn": inspect_tool(gn, "gn", gn_identity, host),
        "ninja": inspect_tool(ninja, "ninja", policy["ninja"], host),
        "cc": llvm,
    }
    for key, name in zip(("cxx", "ar"), names):
        path = llvm["components"].get(name, llvm["path"])
        if name == "lld-link":
            path = Path(llvm["path"]).with_name("lld-link.exe")
            inspect_tool(path, "lld-link", {"exact": llvm["version"]}, host)
        records[key] = {"path": path, "version": llvm["version"], "sha256": digest(Path(path))}
    return records


def check_sources(source, inputs):
    if not isinstance(inputs, dict) or not inputs:
        raise ValueError("source identity requires pinned file digests")
    for name, expected in inputs.items():
        file = (source / name).resolve()
        if Path(name).is_absolute() or not file.is_relative_to(source) or digest(file) != expected:
            raise ValueError(f"source identity mismatch: {name}")


def check_commands(commands, executables):
    for args in commands.values():
        compiler = args[0]
        if compiler not in {"$TOOL_CC", "$TOOL_CXX", executables["cc"], executables["cxx"]}:
            raise ValueError(f"compile command did not use a verified compiler: {compiler}")


def target_settings(profile, target):
    """Map release targets to explicit Skia GN operating systems and CPUs."""
    modes = {
        "linux": ("linux", "linux", "llvm"),
        "windows": ("win", "windows", "llvm"),
        "macos": ("mac", "macos", "llvm"),
        "android": ("android", "linux", "ndk_clang"),
        "ios": ("ios", "macos", "apple_clang"),
        "tvos": ("tvos", "macos", "apple_clang"),
        "maccatalyst": ("ios", "macos", "apple_clang"),
        "emscripten": ("wasm", "linux", "emcc"),
    }
    if target["os"] not in modes:
        raise ValueError(f"GN target adapter unavailable for {target['os']}")
    gn_os, supported_host, compiler = modes[target["os"]]
    host = host_key()
    if profile["host"] != host or host.rsplit("-", 1)[0] != supported_host:
        raise ValueError(f"unsupported host {host} for GN target {gn_os}")
    if profile.get("compiler_family") != compiler:
        expected = "LLVM" if compiler == "llvm" else compiler
        raise ValueError(f"GN target {gn_os} requires compiler_family {expected}")
    gn_cpu = "wasm" if target["arch"] == "wasm32" else target["arch"]
    settings = {"target_os": gn_os, "target_cpu": gn_cpu}
    if gn_os in {"ios", "tvos"}:
        settings["ios_use_simulator"] = target["variant"] == "simulator"
    if target["os"] == "maccatalyst":
        arch = "x86_64" if target["arch"] == "x64" else "arm64"
        triple = profile.get("triple", "")
        if (not re.fullmatch(rf"{arch}-apple-ios[0-9]+(?:\.[0-9]+)*-macabi", triple)
                or "--target=" + triple not in profile["target_args"].get("extra_cflags", [])):
            raise ValueError("Catalyst requires an explicit matching macabi compiler target")
    return settings


def build(profile, source, output, tools, *, jobs=2, compile_timeout=600):
    source, output = Path(source).resolve(), Path(output).resolve()
    if output.is_relative_to(REPOSITORY) or output.is_relative_to(source):
        raise ValueError("output must be outside the repository and source tree")
    catalog = load_platforms()
    package = catalog[profile["rid"]]
    target = next((target for target in package["targets"] if target["id"] == profile["target"]), None)
    if target is None:
        raise ValueError("target is not part of the requested package")
    platform_settings = target_settings(profile, target)
    sdk = select_sdk(profile, profile["sdk_combinations"]) if "sdk_combinations" in profile else None
    tool_policy = json.loads(MANIFEST.read_text(encoding="utf-8"))
    expected_ninja = tool_policy["tools"]["ninja"]["exact"]
    if tools["ninja"]["version"] != expected_ninja:
        raise ValueError("Ninja does not match the pinned toolchain")
    roots = {"$BUILD": output, "$SOURCE": source}
    if sdk:
        sdk_path = Path(sdk["path"])
        if not sdk_path.is_absolute() or not sdk_path.is_dir():
            raise ValueError("invalid SDK path")
        roots["$SDK"] = sdk_path.resolve()
        files = sdk.get("files")
        check_sources(roots["$SDK"], files)
        identity = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        if identity != sdk["files_sha256"]:
            raise ValueError("SDK file inventory does not match its frozen digest")
    roots.update({k: Path(v) for k, v in profile.get("extra_roots", {}).items()})
    executables = {}
    tool_hashes = {}
    for name in ("gn", "ninja", "cc", "cxx", "ar"):
        record = tools[name]
        path = Path(record["path"])
        if not path.is_absolute() or digest(path) != record["sha256"]:
            raise ValueError(f"{name} does not match its verified identity")
        executables[name] = str(path)
        roots[f"$TOOL_{name.upper()}"] = path.resolve() if str(path) == str(path.resolve()) else path
        tool_hashes[name] = {"sha256": record["sha256"], "version": record["version"]}
    if profile.get("compiler_family") == "llvm":
        expected = tool_policy["tools"]["llvm"]["exact"]
        llvm_tools = ("cc", "cxx", "ar")
        if target["os"] == "macos" and profile.get("family") == "macos":
            # Skia's Apple GN toolchain explicitly uses Xcode libtool, even
            # when the C and C++ drivers come from the LLVM distribution.
            apple_ar = profile["native_tools"]["ar"]
            if (tools["ar"] != apple_ar or Path(apple_ar["path"]).name != "libtool"
                    or not Path(apple_ar["path"]).resolve().is_relative_to(roots["$SDK"])):
                raise ValueError("macOS archive tool must belong to the selected Xcode installation")
            llvm_tools = ("cc", "cxx")
        if any(tools[name]["version"] != expected for name in llvm_tools):
            raise ValueError("compiler or archiver does not match the pinned LLVM version")
    check_sources(source, profile["source_identity"])
    arguments = {**profile["common_args"], **profile["target_args"]}
    if any(not re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_]*", key) for key in arguments):
        raise ValueError("invalid GN argument name")
    for name in ("cc", "cxx", "ar"):
        if name in arguments and arguments[name] != executables[name]:
            raise ValueError(f"GN attempted to override verified {name}")
        arguments[name] = Path(executables[name]).as_posix()
    if sdk:
        sdk_arg = profile.get("gn_sdk_arg")
        if not sdk_arg and "--sysroot=$SDK" in arguments.get("extra_cflags", []):
            for name in ("extra_cflags", "extra_cflags_cc", "extra_ldflags"):
                if name in arguments:
                    arguments[name] = [flag.replace("$SDK", str(sdk_path)) for flag in arguments[name]]
        elif not sdk_arg or not re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_]*", sdk_arg):
            raise ValueError("SDK selection requires an explicit GN SDK argument")
        elif sdk_arg in arguments and arguments[sdk_arg] != str(sdk_path):
            raise ValueError("GN SDK path conflicts with the verified SDK")
        else:
            arguments[sdk_arg] = Path(profile.get("sdk_root", sdk_path)).as_posix()
    for key, expected in platform_settings.items():
        if arguments.get(key, expected) != expected:
            raise ValueError(f"GN {key} does not match the requested target")
    arguments.update(is_debug=False, is_component_build=False, **platform_settings)
    requires_sdk_compiler = target["os"] in {"android", "ios", "tvos", "maccatalyst", "emscripten"}
    if requires_sdk_compiler and (
        not sdk or any(not Path(executables[name]).resolve().is_relative_to(roots["$SDK"]) for name in ("cc", "cxx"))
    ):
        raise ValueError("this target requires its selected SDK compiler")
    libraries = profile["libraries"]
    if not libraries or len(set(libraries)) != len(libraries):
        raise ValueError("static library targets must be specified once")
    suffix = ".lib" if target["os"] == "windows" else ".a"
    for text in libraries:
        path = PurePosixPath(text)
        if path.is_absolute() or ".." in path.parts or not text.endswith(suffix):
            raise ValueError("invalid static library target")
    build_settings = profile["settings"]
    if set(build_settings) != {"optimization", "instruction_set", "pic", "lto", "sanitizers"}:
        raise ValueError("incomplete build settings")
    output.mkdir()
    permitted = {"PATH", "SystemRoot", "WINDIR", "COMSPEC", "PATHEXT"}
    env = {key: value for key, value in os.environ.items() if key.upper() in {k.upper() for k in permitted}}
    env.update(CC=executables["cc"], CXX=executables["cxx"], AR=executables["ar"],
               TMP=str(output), TEMP=str(output), TMPDIR=str(output))

    env.update(profile.get("build_env", {}))
    if profile.get("family") in ("apple_mobile", "macos"):
        env["PATH"] = str(Path(executables["ar"]).parent) + os.pathsep + env["PATH"]
    def run(*argv):
        proc = subprocess.run(argv, cwd=source, env=env, text=True, stdout=subprocess.PIPE, timeout=600)
        if proc.returncode:
            print(proc.stdout[-3500:], file=sys.stderr)
            raise ValueError(f"{Path(argv[0]).name} {argv[1]} failed ({proc.returncode})")
        return proc.stdout

    arg_text = "\n".join(f"{key} = {gn_value(value)}" for key, value in sorted(arguments.items()))
    run(executables["gn"], "gen", str(output), f"--args={arg_text}", "--fail-on-unused-args")
    effective = json.loads(run(executables["gn"], "args", str(output), "--list", "--json"))
    contents = run(executables["ninja"], "-C", str(output), "-t", "compdb-targets", "-x", *libraries)
    commands = json.loads(contents, object_pairs_hook=unique_fields)
    recorded = capture(commands, roots, libraries)
    if "usage" in profile:
        groups = [recorded, *recorded["overrides"].values()]
        macros = {arg[2:] for group in groups for argv in group["compile"].values()
                  for arg in argv if arg.startswith(("-D", "/D"))}
        missing = set(profile["usage"]["defines"]) - macros
        if missing:
            raise ValueError(f"{target['id']}: public macros missing in Ninja commands: {sorted(missing)}")
    verified_archive = {"$TOOL_AR", executables["ar"]}
    if profile.get("family") in ("apple_mobile", "macos"):
        if shutil.which("libtool", path=env["PATH"]) != executables["ar"]:
            raise ValueError("Xcode libtool does not match selected SDK")
        verified_archive.add("libtool")
    python = Path(sys.executable).resolve()
    python_spec = tool_policy["tools"]["python"]
    inspect_tool(python, "python", python_spec, profile["host"])
    env["PATH"] = str(python.parent) + os.pathsep + env.get("PATH", "")
    tool_hashes["python"] = {"version": ".".join(map(str, sys.version_info[:3])),
                             "sha256": digest(python)}
    frozen = build_identity(profile, profile["source_identity"], tool_hashes)
    for record in [recorded, *recorded["overrides"].values()]:
        check_commands(record["compile"], executables)
        archive = record["archive"]
        if "&&" in archive:
            boundary = archive.index("&&")
            prefix = archive[:boundary]
            # GN removes an existing archive before invoking ar.
            located = shutil.which("python3", path=env["PATH"])
            script = (output / prefix[1].replace("$SOURCE", str(source), 1)).resolve() if len(prefix) == 3 else source
            if (len(prefix) != 3 or prefix[0] != "python3" or script != source / "gn/rm.py"
                    or "gn/rm.py" not in profile["source_identity"]
                    or not located or Path(located).resolve() != python
                    or not (output / prefix[2]).resolve().is_relative_to(output)):
                raise ValueError("unverified archive preparation command")
            archive = archive[boundary + 1:]
        if not archive or archive[0] not in verified_archive:
            raise ValueError("archive command did not use a verified archiver")
    if type(jobs) is not int or jobs < 1 or compile_timeout <= 0:
        raise ValueError("invalid build resource limits")
    subprocess.run([executables["ninja"], "-C", str(output), f"-j{jobs}", *libraries],
                   cwd=source, env=env, check=True, timeout=compile_timeout, stdout=sys.stderr)
    for library in libraries:
        result = (output / library).resolve()
        if not result.is_relative_to(output) or result.stat().st_size == 0:
            raise ValueError(f"missing or empty archive: {library}")
    gn = record_gn(effective, roots)
    return {"identity": frozen, "target": target, "tools": tool_hashes,
            "build": {**recorded, "gn": gn, "configuration": "Release", **build_settings}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("profile", "source", "output", "tools"):
        parser.add_argument(f"--{name}", required=True, type=Path)
    args = parser.parse_args()
    try:
        profile = json.loads(args.profile.read_text(), object_pairs_hook=unique_fields)
        tools = json.loads(args.tools.read_text(), object_pairs_hook=unique_fields)
        result = build(profile, args.source, args.output, tools)
    except (ValueError, TypeError, KeyError, OSError, subprocess.SubprocessError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
