"""Validate the consumer probe's per-case observations independently of build success."""

import re

from scripts.actions.common import digest, require
from scripts.actions.matrix import CACHES

COMMON = (15, 16, 19, 20, 22)
VULKAN = (*COMMON, 17, 18, 21)
CONFIGS = ("Debug", "Release")


def cases(profile):
    task, variant = CACHES[profile]
    if profile.startswith("linux-"):
        groups = [("Vulkan", VULKAN)]
    elif profile.startswith("windows-"):
        groups = [("D3D11", COMMON), ("D3D12", COMMON)]
    else:
        groups = [("Metal", COMMON)]
    for config in CONFIGS:
        point = 8
        for backend, patches in groups:
            for patch in patches:
                yield dict(configuration=config, backend=backend, point=point, patch=patch, variant=variant,
                           acceptance=f"{task}.{point}", profile=profile)
                point += 1


def _positive(value):
    return type(value) is int and value > 0


def _pixels(data):
    return (data["background"], data["foreground"]) == (0xff0000ff, 0xff00ff00)


def _cache(data):
    default, small, product = (data[name] for name in ("default","small","product"))
    return (default["capacity"] == data["default_capacity"] and product["capacity"] == data["product_capacity"]
            and 0 < small["capacity"] < min(default["capacity"], product["capacity"])
            and all(r["keys"] == default["keys"] and _positive(r["hits_after_reuse"])
                    and r["evicted"] == max(0,len(r["keys"]) - r["capacity"])
                    for r in (default,small,product)) and _positive(small["evicted"]))


def _refusal(data):
    for case in ("miss", "compiling", "allocation", "disabled"):
        row = data[case]
        if (row["snap"] != "failed" or row["after_id"] != row["before_id"] + 1
                or row["refuse"] is not (case != "disabled")):
            return False
        if case in ("miss","compiling") and (row["reason"] != "kPipelineCompilationRefused"
                                             or row["inline_compiles"] != 0):
            return False
        if case in ("allocation","disabled") and row["reason"] != "allocation":
            return False
    return True


def _allocation(data):
    return all(data[k]["queued"] == 0 and data[k]["snap"] == "failed"
               and data[k]["recovery"] == "success" and data[k]["replayed"] == 0
               for k in ("vertex", "instance"))


def _timing(data):
    return (data["recordings"] >= 2 and data["start"] < data["end"]
            and data["submits"] == 1 and data["completion_callbacks"] == 1
            and data["disabled_queries"] == 0 and data["failure_callbacks"] == [None])


def _atlas(data):
    return (data["pages_1024"] == [1024, 1024, 512] and data["pages_1535"] == data["pages_1024"]
            and data["default_pages"] == data["expected_default"] and data["minimum_pages"] == data["expected_minimum"]
            and len(data["default_pages"]) == len(data["minimum_pages"]) == 3
            and all(_positive(x) for x in data["minimum_pages"] + data["default_pages"])
            and data["oversized_fallback"] is True and _pixels(data["oversized"]))


CHECKS = {
    15: _cache,
    16: _refusal,
    17: lambda d: (d["api"] >= [1,1] and d["vma"] is True and d["properties2"] is True
                   and _positive(d["allocations"])),
    18: lambda d: (d["held_until_sync_return"] is True and _positive(d["length"])
                   and d["length"] == d["retained_length"] and d["sha256"] == d["retained_sha256"]
                   and re.fullmatch("[a-f0-9]{64}",d["sha256"]) and d["released"] is True),
    19: _allocation,
    20: lambda d: (d["installed_headers_only"] is True and d["variants"] == ["kSrcOut"]
                   and d["excluded_count"] == 14 and _pixels(d["inverse_clip"])),
    21: _timing,
    22: _atlas,
}


def evaluate(case, item, receipt, installed=None):
    """Run a single assertion set. A missing observation is a failed check, never a skip."""
    try:
        for key, value in case.items():
            require(item[key] == value, f"wrong {key}")
        for key in ("manifest_sha256", "skia_abi", "recipe_commit"):
            require(item[key] == receipt["sha256" if key == "manifest_sha256" else key], f"wrong {key}")
        profile = case["profile"]
        require(item["source"] == "vcpkg" and item["cmake_target"] == "unofficial::skia::skia", "wrong consumer")
        require(item["arch"] == profile.split("-")[1] and item["native"] is True, "wrong architecture")
        require(item["status"] == "passed" and item["exit_status"] == 0 and _positive(item["executed"])
                and item["command"] and item["environment"].strip(), "incomplete execution")
        require(item["device"].strip() and item["backend"] == item["actual_backend"]
                and item["submitted"] is True and item["readback"] is True and _pixels(item), "render mismatch")
        for name in ("header", "library"):
            expected = receipt["bindings"][case["configuration"]][name]
            require(item[name] == expected, f"wrong {name} binding")
            if installed is not None:
                path = (installed / item[name]["path"]).resolve(strict=True)
                require(path.is_relative_to(installed.resolve()) and digest(path) == item[name]["sha256"],
                        f"{name} not in verified installation")
        require(CHECKS[case["patch"]](item["observations"]), "missing or incorrect behavioral evidence")
    except (KeyError, AttributeError, IndexError, ValueError, OSError, TypeError) as exc:
        raise ValueError(f"{case['acceptance']} {case['configuration']} {case['backend']}: {exc}") from exc


def check(receipt, results, installed=None):
    selected = {(c["configuration"],c["backend"],c["point"]):c for c in cases(receipt["key"])}
    completed = {}
    for item in results:
        key = (item.get("configuration"),item.get("backend"),item.get("point"))
        require(key in selected, f"duplicate or unselected case {key}")
        case = selected.pop(key)
        evaluate(case,item,receipt,installed)
        completed.setdefault(case["acceptance"],[]).append(case["configuration"])
    require(not selected, f"missing product cases: {list(selected)}")
    return completed


def bindings(installed, record):
    skia, = [(k,v) for k,v in record["packages"].items() if k.startswith("skia:")]
    key, entry = skia
    prefix = installed / key.partition(":")[2]
    # The overlay exports both include/core/... and core/... below include/skia.
    # The product includes <include/core/SkCanvas.h> via unofficial::skia::skia.
    header = prefix / "include/skia/include/core/SkCanvas.h"
    alias = prefix / "include/skia/core/SkCanvas.h"
    require(header.is_file() and not header.is_symlink(), "missing product SkCanvas.h")
    if alias.exists():
        require(not alias.is_symlink() and digest(header) == digest(alias), "conflicting SkCanvas.h alias")
    def bind(file):
        require(file.resolve().is_relative_to(installed.resolve()),"foreign installation")
        return {"path":file.relative_to(installed).as_posix(),"sha256":digest(file)}
    pairs = {}
    for config in CONFIGS:
        libdir = (prefix / "debug" if config == "Debug" else prefix) / "lib"
        libs = [p for p in libdir.iterdir() if p.name in ("skia.lib", "libskia.a", "skia.a", "libskia.lib")]
        require(len(libs) == 1, f"{config}: expected one Skia library, saw {len(libs)}")
        lib = libs[0]
        pairs[config] = {"header":bind(header), "library":bind(lib)}
    return {"skia_abi":entry["abi"], "bindings":pairs}
