"""Assemble and validate vcpkg cache release metadata."""

from collections.abc import Mapping
from pathlib import Path
import re

from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError

from scripts.cache_recipe import _identity
from scripts.contracts import decode
from tools.download import digest, safe_parts

_SCHEMAS = Path(__file__).resolve().parents[1] / "schemas" / "cache"
_HASH = re.compile(r"[0-9a-f]{64}")
_COMMIT = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
_OFFLINE_KINDS = {"tool": "file", "scripts": "tree", "registry": "tree",
                  "assets": "tree", "resolution": "file"}


def component(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]*", value):
        raise ValueError(f"invalid cache profile or variant {value!r}")
    safe_parts(value)
    return value


def _available(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"missing or invalid cache input {path.name}")
    return path


def _attachment(path, name):
    path = _available(path)
    return {"name": name, "size": path.stat().st_size, "sha256": digest(path)}


def verify_offline_spec(plan):
    if not isinstance(plan, dict) or set(plan) != _OFFLINE_KINDS.keys():
        raise ValueError("offline requirements must identify tool, scripts, registry, assets and resolution")
    for key, expected in _OFFLINE_KINDS.items():
        item = plan[key]
        if (not isinstance(item, dict) or set(item) != {"kind", "sha256"}
                or item["kind"] != expected or not _HASH.fullmatch(item["sha256"])):
            raise ValueError(f"invalid offline identity for {key}")


def load_metadata(cache_manifest, sbom):
    paths = {"cache-manifest": cache_manifest, "dependency-sbom": sbom}
    docs = {}
    for name, path in paths.items():
        docs[name] = decode(_available(path).read_text(encoding="utf-8"))
        schema = decode((_SCHEMAS / (name + ".json")).read_text(encoding="utf-8"))
        try:
            Draft202012Validator(schema).validate(docs[name])
        except ValidationError as error:
            raise ValueError(f"invalid {name} metadata") from error
    manifest, components = docs.values()
    if manifest["sbom_sha256"] != digest(sbom):
        raise ValueError("cache manifest SBOM digest mismatch")
    for key in ("input_digest", "variant", "features"):
        if manifest[key] != components[key]:
            raise ValueError(f"cache manifest and SBOM differ for {key}")
    member_keys = set(manifest["packages"][0])
    packages = {p["abi"]: p for p in manifest["packages"]}
    inventory = {p["abi"]: {k: p[k] for k in member_keys} for p in components["packages"]}
    if (len(packages) != len(manifest["packages"]) or len(inventory) != len(components["packages"])
            or inventory != packages):
        raise ValueError("cache manifest package set differs from SBOM")
    for abi, item in packages.items():
        if item["path"] != f"{abi[:2]}/{abi}.zip":
            raise ValueError(f"cache path does not match ABI {abi}")
    return manifest, packages


def release_tag(commit, profile, revision):
    if not isinstance(commit, str) or not _COMMIT.fullmatch(commit):
        raise ValueError("cache release requires a complete recipe commit")
    if type(revision) is not int or revision <= 0:
        raise ValueError("invalid cache release revision")
    return f"vcpkg-{commit[:10]}-{component(profile)}-r{revision}"


def _repository(value):
    if (not isinstance(value, str) or
            not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", value)):
        raise ValueError("invalid cache repository")
    safe_parts(value)


def assemble(repository, recipe_commit, builder_commit, profile, revision, variants, *, offline_inputs=None):
    """Return the release manifest and original attachments for verified variants."""
    tag = release_tag(recipe_commit, profile, revision)
    _repository(repository)
    if not isinstance(builder_commit, str) or not _COMMIT.fullmatch(builder_commit):
        raise ValueError("cache release requires a complete builder commit")
    if not isinstance(variants, Mapping) or not variants:
        raise ValueError("cache release requires at least one variant")
    offline_inputs = {} if offline_inputs is None else offline_inputs
    if set(offline_inputs) - set(variants):
        raise ValueError("offline requirements name an unknown variant")
    release = {"schema_version": 1, "repository": repository, "tag": tag, "profile": profile,
               "revision": revision, "recipe_commit": recipe_commit, "builder_commit": builder_commit,
               "variants": {}, "assets": {}}
    attachments = {}
    for variant, (directory, identity) in sorted(variants.items()):
        component(variant)
        directory = Path(directory)
        cache_manifest, sbom = directory / "cache-manifest.json", directory / "dependency-sbom.json"
        lock, records = load_metadata(cache_manifest, sbom)
        for key in ("variant", "features", "input_digest"):
            if lock[key] != identity[key]:
                raise ValueError(f"frozen {key} mismatch for variant {variant}")
        inputs = identity["identity"]
        if lock["input_digest"] != _identity(inputs):
            raise ValueError(f"frozen input digest mismatch for {variant}")
        if lock["variant"] != variant or inputs["recipe_commit"] != recipe_commit:
            raise ValueError(f"recipe commit or variant mismatch: {variant}")
        entry = {key: lock[key] for key in ("input_digest", "features")}
        for field, path in (("cache_manifest", cache_manifest), ("sbom", sbom)):
            desc = _attachment(path, f"{variant}-{path.name}")
            entry[field] = desc
            attachments[desc["name"]] = path
        paths = entry["packages"] = {}
        for abi, item in sorted(records.items()):
            if item["triplet"] not in {inputs["target_triplet"], inputs["host_triplet"]}:
                raise ValueError(f"unexpected triplet for ABI {abi}")
            path = directory / item["path"]
            if path.parent.is_symlink():
                raise ValueError("unexpected link at ABI bucket")
            desc = _attachment(path, abi + ".zip")
            if (desc["size"], desc["sha256"]) != (item["size"], item["sha256"]):
                raise ValueError(f"bytes differ from sealed metadata for ABI {abi}")
            if abi in release["assets"] and desc != release["assets"][abi]:
                raise ValueError(f"conflicting contents for ABI {abi}")
            release["assets"][abi] = desc
            paths[item["path"]] = abi
            attachments.setdefault(desc["name"], path)
        if variant in offline_inputs:
            plan = offline_inputs[variant]
            verify_offline_spec(plan)
            tool = inputs["tool"]
            if (plan["tool"]["sha256"], plan["scripts"]["sha256"]) != (tool["exe_sha256"], tool["scripts_sha256"]):
                raise ValueError(f"offline tool or scripts differ from frozen identity: {variant}")
            entry["offline_inputs"] = plan
        release["variants"][variant] = entry
    validate_release(release)
    return release, attachments


def _validate_attachment(a, name):
    if (not isinstance(a, dict) or set(a) != {"name", "size", "sha256"}
            or a["name"] != name or type(a["size"]) is not int or a["size"] < 1
            or not _HASH.fullmatch(a["sha256"])):
        raise ValueError("invalid release attachment")
    safe_parts(name)


def validate_release(doc):
    required = {"schema_version", "repository", "tag", "profile", "revision", "recipe_commit",
                "builder_commit", "variants", "assets"}
    try:
        if type(doc["schema_version"]) is not int or doc["schema_version"] != 1 or set(doc) != required:
            raise ValueError("invalid cache release format")
        _repository(doc["repository"])
        if (doc["tag"] != release_tag(doc["recipe_commit"], doc["profile"], doc["revision"])
                or not _COMMIT.fullmatch(doc["builder_commit"]) or not doc["variants"]):
            raise ValueError("invalid release commit, tag or variants")
        assets = doc["assets"]
        used = set()
        for abi, item in assets.items():
            if not _HASH.fullmatch(abi):
                raise ValueError("invalid release asset ABI")
            _validate_attachment(item, abi + ".zip")
        for variant, entry in doc["variants"].items():
            component(variant)
            names = {"input_digest", "features", "packages", "cache_manifest", "sbom"}
            if not (names <= set(entry) <= names | {"offline_inputs"}):
                raise ValueError("invalid cache variant fields")
            if (not _HASH.fullmatch(entry["input_digest"]) or not isinstance(entry["features"], list)
                    or not all(isinstance(x, str) and x for x in entry["features"])
                    or len(set(entry["features"])) != len(entry["features"]) or not entry["packages"]):
                raise ValueError("invalid cache variant identity")
            _validate_attachment(entry["cache_manifest"], variant + "-cache-manifest.json")
            _validate_attachment(entry["sbom"], variant + "-dependency-sbom.json")
            if "offline_inputs" in entry:
                verify_offline_spec(entry["offline_inputs"])
            for path, abi in entry["packages"].items():
                if abi not in assets or path != f"{abi[:2]}/{abi}.zip":
                    raise ValueError("invalid variant package mapping")
                used.add(abi)
        if used != assets.keys():
            raise ValueError("unmapped release assets")
    except (AttributeError, KeyError, TypeError) as error:
        raise ValueError("invalid cache release format") from error
