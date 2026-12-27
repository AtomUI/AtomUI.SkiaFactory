"""Validate release JSON with local schemas and the platform catalog."""

import argparse
import hashlib
import json
from pathlib import Path
import re

from jsonschema import Draft202012Validator, ValidationError
from referencing import Registry, Resource

from scripts.targets import CACHES, load_platforms, validate_archive_name, validate_targets

SCHEMAS = Path(__file__).resolve().parents[1] / "schemas"
KINDS = ("manifest", "build-info", "verification")


def decode(text):
    def object_pairs(pairs):
        value = {}
        for key, item in pairs:
            if key in value:
                raise ValueError(f"duplicate key {key!r}")
            value[key] = item
        return value

    def invalid_constant(token):
        raise ValueError(f"invalid JSON constant {token}")

    return json.loads(text, object_pairs_hook=object_pairs, parse_constant=invalid_constant)


def _tag(record):
    prefix = "m" + str(record.get("milestone", r"[1-9][0-9]*")) + "-" + record["sha"][:10]
    if not re.fullmatch(prefix + r"(?:-r(?:[2-9]|[1-9][0-9]+))?", record["tag"]):
        raise ValueError("tag does not match the locked source")


def _target_metadata(package, targets):
    validate_targets(package, [target["id"] for target in targets])
    expected = {target["id"]: target for target in package["targets"]}
    for target in targets:
        reference = expected[target["id"]]
        fields = ("os", "arch", "variant")
        if any(target[field] != reference[field] for field in fields):
            raise ValueError(f"incorrect metadata for {target['id']}")
        if reference["minimum"] is not None and target["minimum"] != reference["minimum"]:
            raise ValueError(f"incorrect minimum for {target['id']}")


def _results(results, targets, archive_sha256=None, build_info_sha256=None):
    seen = set()
    for item in results:
        key = (item["archive_sha256"], item["target"], item["check"], item.get("backend"))
        if key in seen or item["target"] not in targets:
            raise ValueError(f"duplicate or unknown verification target {key}")
        seen.add(key)
        if archive_sha256 is not None and item["archive_sha256"] != archive_sha256:
            raise ValueError("verification belongs to a different archive")
        proof = item.get("evidence")
        if proof and proof["target"] != item["target"]:
            raise ValueError("verification evidence belongs to a different target")
        if item["status"] != "passed":
            if item["status"] in {"skipped", "not_run"} and proof:
                raise ValueError("unexecuted verification contains execution evidence")
            if not item.get("reason"):
                raise ValueError("non-passing verification requires a reason")
            continue
        if "reason" in item:
            raise ValueError("passing verification must omit failure reason")
        if not proof or proof["exit_status"] != 0:
            raise ValueError("passing verification requires an executed check")
        if build_info_sha256 is not None and proof["build_info_sha256"] != build_info_sha256:
            raise ValueError("verification belongs to different build metadata")
        if item["check"] == "cpu" and not proof.get("readback"):
            raise ValueError("CPU verification requires pixel readback")
        if item["check"] in {"gpu", "browser"}:
            evidence = item["evidence"]
            backend = item.get("backend")
            if (not backend or backend.casefold() in {"cpu", "none"}
                    or not evidence.get("device") or evidence.get("actual_backend") != backend
                    or not evidence.get("submitted") or not evidence.get("readback")):
                raise ValueError("GPU or browser verification requires a matching render and readback")


def _usage(record):
    build = record["build"]
    private = re.compile(r"(?:-O[0-9szg]|-Ofast|/O[012dxt]|-W(?!l,).+|/W[0-4X])")
    usage = record["usage"]
    if any(private.fullmatch(flag) for flag in usage["compile"]):
        raise ValueError("private optimization or warning option in consumer requirements")
    # Include options may concatenate a path directly after the option name.
    host_path = re.compile(r"(?:/(?:home|Users|tmp|private|opt|usr|build|workspace)/|[A-Za-z]:[\\/])")
    groups = [usage["compile"], usage["link"]]
    for config in [build, *build["overrides"].values()]:
        groups.extend(config.get("compile", {}).values())
        groups += [config.get("archive") or [], config.get("link") or []]
    if any(host_path.search(flag) for flags in groups for flag in flags):
        raise ValueError("unredacted host path in build flags")


def _platform_abi(rid, target, abi):
    if rid.startswith("win-") and abi.get("crt") not in {"/MD", "/MT"}:
        raise ValueError("Release Windows CRT must be /MD or /MT")
    prefix = "browser-wasm-emscripten-"
    if rid.startswith(prefix) and target["toolchain"].get("emscripten") != rid.removeprefix(prefix):
        raise ValueError("actual Emscripten version differs from RID")


def validate(kind, record):
    """Raise ValueError for a broken package contract."""
    if kind not in KINDS:
        raise ValueError(f"unknown schema {kind!r}")
    schemas = {name: decode((SCHEMAS / f"{name}.json").read_text(encoding="utf-8"))
               for name in KINDS}
    registry = Registry().with_resources(
        (schema["$id"], Resource.from_contents(schema)) for schema in schemas.values()
    )
    try:
        Draft202012Validator(schemas[kind], registry=registry).validate(record)
    except ValidationError as error:
        location = ".".join(map(str, error.absolute_path))
        raise ValueError(f"{kind} {location}: {error.message}") from error
    platforms = load_platforms()
    if kind == "verification":
        _results(record["results"], {t["id"] for p in platforms.values() for t in p["targets"]})
        return
    _tag(record)
    if kind == "build-info":
        package = platforms.get(record["rid"])
        if package is None or package["target_name"] != record["target_name"]:
            raise ValueError("unknown RID or mismatched target name")
        _target_metadata(package, [item["target"] for item in record["targets"]])
        for item in record["targets"]:
            _platform_abi(record["rid"], item["target"], item["abi"])
            _usage(item)
        return
    if set(record["assets"]) != set(platforms):
        raise ValueError("manifest must contain exactly the platform catalog RIDs")
    if ("caches" in record) != ("consumer_commit" in record):
        raise ValueError("cache catalog and consumer commit must be provided together")
    if "caches" in record:
        if record["caches"].keys() != CACHES.keys():
            raise ValueError("incomplete cache catalog")
        for key, entry in record["caches"].items():
            if (entry["name"] != f"vcpkg-{record['tag']}-{key}.tar.gz"
                    or entry["variant"] != CACHES[key][1]):
                raise ValueError(f"wrong cache binding: {key}")
    for rid, item in record["assets"].items():
        package = platforms[rid]
        validate_archive_name(record["tag"], package, item["name"])
        _target_metadata(package, item["targets"])
        ids = {t["id"] for t in item["targets"]}
        if set(item["features"]) != ids or set(item["abi"]) != ids:
            raise ValueError("missing or unknown feature or ABI target")
        if item.get("xcframework", False) != (len(ids) > 1):
            raise ValueError("incorrect XCFramework marker")
        expected_emscripten = rid.removeprefix("browser-wasm-emscripten-") if rid.startswith("browser-") else None
        if item.get("emscripten") != expected_emscripten:
            raise ValueError("incorrect Emscripten version")
        for target in item["targets"]:
            _platform_abi(rid, target, item["abi"][target["id"]])
        _results(item["verification"], ids, item["sha256"], item["build_info_sha256"])


def validate_asset(manifest, rid, build_info_bytes):
    """Check that package metadata belongs to the selected manifest entry."""
    validate("manifest", manifest)
    record = decode(build_info_bytes.decode("utf-8"))
    validate("build-info", record)
    item = manifest["assets"][rid]
    if hashlib.sha256(build_info_bytes).hexdigest() != item["build_info_sha256"]:
        raise ValueError("build-info digest mismatch")
    if record["rid"] != rid or any(record[k] != manifest[k] for k in
                                   ("tag", "sha", "factory_commit", "recipe_sha256", "repository")):
        raise ValueError("build-info source or package identity mismatch")
    expected = {target["id"]: target for target in item["targets"]}
    for target in record["targets"]:
        ident = target["target"]["id"]
        if (target["target"] != expected[ident] or target["abi"] != item["abi"][ident]
                or target["features"] != item["features"][ident]):
            raise ValueError(f"build-info target metadata mismatch for {ident}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=KINDS)
    parser.add_argument("file", type=Path)
    args = parser.parse_args()
    try:
        validate(args.kind, decode(args.file.read_text(encoding="utf-8")))
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
