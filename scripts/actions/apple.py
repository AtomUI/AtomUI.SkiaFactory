"""Combine only like Apple variants and verify every library in the resulting bundle."""

import plistlib
import re
import subprocess
from pathlib import Path

from .common import require


def check_plist(doc, expected):
    found = {}
    for lib in doc["AvailableLibraries"]:
        key = (lib["SupportedPlatform"], lib.get("SupportedPlatformVariant", "device"))
        archs = lib["SupportedArchitectures"]
        require(key not in found and len(archs) == len(set(archs)), "duplicate Apple variant or architecture")
        found[key] = set(archs)
    require(found == expected, f"XCFramework slice mismatch: expected {expected}, got {found}")


def frameworks(root, items, records, prefix, add):
    groups = {}
    libraries = items[0]["libraries"]
    for item in items:
        require(item["libraries"] == libraries, f"library mismatch for {item['target']}")
        target = records[item["target"]]["target"]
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
            require(binary.resolve().is_relative_to(bundle) and binary.is_file(), "missing XCFramework library")
            archs = subprocess.check_output(["xcrun", "lipo", "-archs", binary], text=True).split()
            require(sorted(archs) == sorted(lib["SupportedArchitectures"]), "XCFramework binary mismatch")
        for path in bundle.rglob("*"):
            if path.is_file():
                add(f"{prefix}/{path.relative_to(root).as_posix()}", path)
        names.append(f"{prefix}/{bundle.name}")
    return names
