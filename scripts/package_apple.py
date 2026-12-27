"""Combine only like Apple variants and verify every library in the resulting bundle."""

import plistlib
import re
import subprocess
from pathlib import Path

from scripts.actions.common import digest, require
from scripts.targets import load_platforms, validate_targets


def check_plist(doc, expected):
    found = {}
    for lib in doc["AvailableLibraries"]:
        key = (lib["SupportedPlatform"], lib.get("SupportedPlatformVariant", "device"))
        archs = lib["SupportedArchitectures"]
        require(key not in found and len(archs) == len(set(archs)), "duplicate Apple variant or architecture")
        found[key] = set(archs)
    require(found == expected, f"XCFramework slice mismatch: expected {expected}, got {found}")


def compare_headers(items, headers):
    template = None
    for item in items:
        target = item["target"]
        current = {name: digest(path) for name, path in headers[target].items()}
        require(current, f"missing public headers for {target}")
        if template is None:
            template = current
        for name in template.keys() | current.keys():
            require(current.get(name) == template.get(name), f"public header mismatch: {target} {name}")


def frameworks(root, items, records, prefix, add, *, headers=None):
    catalog = load_platforms()[items[0]["rid"]]
    validate_targets(catalog, [item["target"] for item in items])
    validate_targets(catalog, records)
    if headers is not None:
        compare_headers(items, headers)
    groups = {}
    libraries = items[0]["libraries"]
    for item in items:
        require(item["libraries"] == libraries, f"library mismatch for {item['target']}")
        target = records[item["target"]]["target"]
        expected = next(t for t in catalog["targets"] if t["id"] == item["target"])
        require(all(target[k] == expected[k] for k in ("id","variant","os","arch")),
                f"invalid Apple target {item['target']}")
        variant = target["variant"]
        key = ("ios", "maccatalyst") if variant == "catalyst" else (target["os"], variant)
        arch = "x86_64" if target["arch"] == "x64" else "arm64"
        groups.setdefault(key, {})[arch] = root / item["target"] / "build"
    expected = {key: set(paths) for key, paths in groups.items()}
    names = []
    for name in libraries:
        parts = []
        for (system, variant), paths in groups.items():
            inputs = []
            for arch, folder in paths.items():
                lib = folder / name
                require(lib.is_file() and not lib.is_symlink(), f"missing {name}: {variant}/{arch}")
                require(
                    subprocess.check_output(["xcrun", "lipo", "-archs", lib], text=True).strip() == arch,
                    f"{name}: wrong architecture for {variant}/{arch}",
                )
                marks = subprocess.check_output(["xcrun", "otool", "-l", lib], text=True)
                platforms = set(re.findall(r"^\s*platform\s+(\w+)", marks, re.MULTILINE))
                label = system.upper() + ("SIMULATOR" if variant == "simulator" else "")
                if variant == "maccatalyst":
                    label = "MACCATALYST"
                code = {"IOS": "2", "TVOS": "3", "MACCATALYST": "6", "IOSSIMULATOR": "7", "TVOSSIMULATOR": "8"}
                require(platforms and platforms <= {label, code[label]}, f"{name}: Mach-O mismatch for {label}")
                inputs.append(lib)
            merged = root / variant / Path(name).name
            merged.parent.mkdir(exist_ok=True)
            subprocess.run(["xcrun", "lipo", "-create", *inputs, "-output", merged], check=True)
            parts.extend(["-library", merged])
        bundle = root / (Path(name).stem + ".xcframework")
        subprocess.run(["xcodebuild", "-create-xcframework", *parts, "-output", bundle], check=True)
        doc = plistlib.loads((bundle / "Info.plist").read_bytes())
        check_plist(doc, expected)
        for lib in doc["AvailableLibraries"]:
            binary = bundle / lib["LibraryIdentifier"] / lib["LibraryPath"]
            require(binary.resolve().is_relative_to(bundle.resolve(strict=True)) and binary.is_file() and not binary.is_symlink(), "missing XCFramework library")
            archs = subprocess.check_output(["xcrun", "lipo", "-archs", binary], text=True).split()
            require(sorted(archs) == sorted(lib["SupportedArchitectures"]), "XCFramework binary mismatch")
        for path in bundle.rglob("*"):
            if path.is_file():
                add(f"{prefix}/{path.relative_to(root).as_posix()}", path)
        names.append(f"{prefix}/{bundle.name}")
    return names


def sample_project(template, usage):
    """Reference each delivered XCFramework directly, including transitive static libraries."""
    import json
    objects, references, libraries = [], [], []
    for n, path in enumerate(usage["libraries"], 1):
        ref, link = f"B{n:023X}", f"C{n:023X}"
        references.append(ref)
        libraries.append(link)
        objects.append(f'{ref} = {{isa = PBXFileReference; lastKnownFileType = wrapper.xcframework; '
                       f'path = {json.dumps("../../" + path)}; sourceTree = SOURCE_ROOT; }};')
        objects.append(f'{link} = {{isa = PBXBuildFile; fileRef = {ref}; }};')
    frameworks = [arg for name in usage["frameworks"] for arg in ("-framework", name)]
    return (template.replace("@REFERENCES@", ", ".join(references))
            .replace("@LIBRARIES@", ", ".join(libraries))
            .replace("@DEFINES@", ", ".join(map(json.dumps, usage["defines"])))
            .replace("@FRAMEWORKS@", ", ".join(map(json.dumps, frameworks)))
            .replace("@OBJECTS@", "\n  ".join(objects)))
