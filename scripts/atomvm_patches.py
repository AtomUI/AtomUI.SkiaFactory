"""Inspect an exported AtomVMCPP recipe as data. No upstream code is executed."""

import hashlib
import json
from pathlib import Path
import re

from scripts.cache_recipe import _registries
from scripts.contracts import decode
from scripts.resolve import digest, read_archive_metadata, recipe_digest

PORTS = "cmake/dependencies/ports"
TRIPLETS = "cmake/dependencies/triplets"
COMPAT = "atomvm-skia-test-compat"
LOCKS = ("third_party/dependencies.lock.json", "cmake/dependencies/locks/linux-x64-clang-tsan.json")
ENV = "tools/dev_env/manifest.json"
GN_POLICY = "tools/dependencies/skia.py"
GN_DRIVER = "tests/feasibility/linux/support/build/skia_gn.py"
INPUTS = ("vcpkg.json", "vcpkg-configuration.json", "CMakePresets.json", PORTS, TRIPLETS,
          "cmake/toolchains", "cmake/platform/wayland-inputs.json", ENV, GN_POLICY, GN_DRIVER,
          "cmake/project/AtomVMConfigureInputs.cmake", "cmake/testing/AtomVMTestDependencies.cmake",
          "cmake/dependencies/AtomVMVcpkgPolicy.cmake", "cmake/dependencies/skia.cmake",
          "tools/dependencies/inputs.py", "tools/dependencies/host_system.py",
          "tools/dependencies/vcpkg-bundle.files.json", *LOCKS)
REGISTRY = "https://github.com/microsoft/vcpkg"
ARCHIVE = "skia.tar.gz"
_HEADER = "patches/002-graphite.patch"
_REFUSAL = "patches/016-graphite-refuse-inline-compile.patch"

# Explicit projection of the two reviewed selectors in the investigation snapshot.
# Never run a foreign Python module or infer applicability from a numeric range.
_GN_SELECTORS = ("382ad3edec1b0d4ecf9cb94aa9b8d57725a009695380925d3201965c24dc586d",
                 "985ff56f93890894170e299f1bd71402cc86c507af228813bbef8f5806ce4de1")
_GN_CUSTOM = (
    "patches/015-graphite-pipeline-cache-capacity.patch", _REFUSAL,
    "patches/017-vma-properties2-dispatch.patch", "patches/018-vulkan-pipeline-cache-own-data.patch",
    "patches/019-graphite-draw-pass-allocation-failure.patch",
    "patches/020-graphite-clip-shader-precompile.patch",
    "patches/021-graphite-vulkan-submit-timing.patch",
    "patches/022-graphite-atlas-honor-max-path-atlas-size.patch",
)


def canonical(data):
    return (json.dumps(data, sort_keys=True, ensure_ascii=False, allow_nan=False,
                       separators=(",", ":")) + "\n").encode("utf-8")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def require(value, message):
    if not value:
        raise ValueError(message)


def read(path):
    return decode(path.read_text(encoding="utf-8"))


def inventory(root):
    """Walk without following links, including directory links and junctions."""
    require(root.is_dir() and not root.is_symlink() and not root.is_junction(), "invalid snapshot root")
    entries = {}
    for path in root.rglob("*"):
        name = path.relative_to(root).as_posix()
        require(not path.is_symlink() and not path.is_junction(), f"{name}: expected plain entry, got link")
        if not path.is_dir():
            require(path.is_file(), f"{name}: expected regular file")
            entries[name] = {"size": path.stat().st_size, "sha256": digest(path)}
    return entries


def _patch_list(text, name):
    paths = text.split()
    require(paths and len(set(paths)) == len(paths), f"{name}: empty or repeated PATCHES")
    for path in paths:
        require(re.fullmatch(r"patches/[a-zA-Z0-9_+.-]+\.(?:patch|diff)", path),
                f"{name}: nonliteral or invalid PATCHES path")
    return paths


def _strip_comments(text):
    require(not re.search(r"#\[=*\[", text), "unresolved CMake block comment")
    return re.sub(r"#[^\n]*", "", text).strip()


def _dawn_auxiliary(tail):
    """Only consume consecutive top-level calls of the reviewed download helpers."""
    tail = tail.strip()
    if not tail:
        return []
    # Fingerprint the two function definitions after stripping comments, not
    # the arguments or revisions of their call sites. Never run the port.
    helpers = re.match(r"(?s)function\(z_vcpkg_from_github_to_path\).*?endfunction\(\)\s*"
                       r"function\(z_vcpkg_from_git_to_path\).*?endfunction\(\)", tail)
    require(helpers and sha(helpers[0].encode()) ==
            "89181780dd8fe56bbd464c055d1bf35b483ae953c313c98f803a64ac651e2c94",
            "dawn: unreviewed download helper definitions")
    tail = tail[helpers.end():].lstrip()
    paths = []
    while call := re.match(r"z_vcpkg_from_(github|git)_to_path\s*\(([^()]*)\)", tail):
        fields, sep, items = call[2].partition("PATCHES")
        if sep:
            require(call[1] == "github" and re.search(r"\bREPO\s+KhronosGroup/SPIRV-Tools\s", fields),
                    "dawn: unknown auxiliary patch target")
            paths.extend(_patch_list(items, "dawn"))
        tail = tail[call.end():].lstrip()
    require(not re.search(r"\b(?:PATCHES|z_vcpkg_from_\w+_to_path|vcpkg_from_github)\b", tail, re.I),
            "dawn: conditional or unresolved auxiliary patch declaration")
    return paths


def github_port(text, name):
    """Accept the literal leading download declaration used by these overlays."""
    text = _strip_comments(text)
    if name == "skia":
        text = text.removeprefix('include("${CMAKE_CURRENT_LIST_DIR}/skia-functions.cmake")').strip()
    if name == "dawn":
        text = re.sub(r'^if\(NOT VCPKG_TARGET_IS_WINDOWS\)\s*message\(FATAL_ERROR "[^"]+"\)'
                      r'\s*endif\(\)\s*', '', text)
    call = re.match(r"vcpkg_from_github\s*\(([^()]*)\)", text)
    require(call, f"{name}: expected unconditional GitHub source")
    fields, sep, items = call[1].partition("PATCHES")
    tokens = fields.split()
    require(sep and len(tokens) % 2 == 0, f"{name}: malformed port source")
    args = dict(zip(tokens[::2], tokens[1::2]))
    require(len(args) * 2 == len(tokens) and args.get("OUT_SOURCE_PATH") == "SOURCE_PATH"
            and set(args) - {"HEAD_REF"} == {"OUT_SOURCE_PATH", "REPO", "REF", "SHA512"}
            and re.fullmatch(r"[0-9a-f]{40}", args["REF"])
            and re.fullmatch(r"[0-9a-fA-F]{128}", args["SHA512"]), f"{name}: invalid source identity")
    paths = _patch_list(items, name)
    tail = text[call.end():]
    if name == "dawn":
        paths += _dawn_auxiliary(tail)
    else:
        require(not re.search(r"\b(?:PATCHES|vcpkg_from_github)\b", tail, re.I),
                f"{name}: unexpected source or PATCHES declaration")
    return args, paths


def _port(root, name, registry):
    base = root / PORTS / name
    require(read(base / "vcpkg.json")["name"] == name, f"{name}: wrong port manifest")
    meta = read(base / "atomvm-provenance.json")
    require(meta["schema_version"] == 1, f"{name}: unknown provenance format")
    if name != COMPAT:
        origin = meta["upstream"]
        require(origin["registry"] == registry and origin["port"] == name, f"{name}: registry mismatch")
    text = (base / "portfile.cmake").read_text("utf-8")
    if name == "icu":
        body = _strip_comments(text)
        match = re.match(r"vcpkg_download_distfile\([^()]*\)\s*vcpkg_extract_source_archive\("
                         r'[^()]*?\bPATCHES\b([^()]*)\)', body)
        require(match and body.count("PATCHES") == 1, "icu: unresolved PATCHES")
        paths = _patch_list(match[1], name)
    else:
        args, paths = github_port(text, name)
        source = meta.get(name + "_source") if name != COMPAT else read(
            root / PORTS / "skia/atomvm-provenance.json")["skia_source"]
        repository = "google/dawn" if name == "dawn" else "google/skia"
        require(args["REPO"] == repository and source["repository"] == "https://github.com/" + repository
                and args["REF"] == source["ref"] and args["SHA512"].lower() == source["sha512"],
                f"{name}: REPO, REF or SHA512 differs from provenance")
    registered = meta["patches"]
    declared = [p["file"] for p in registered]
    if declared != paths:
        i = next((i for i, pair in enumerate(zip(declared, paths)) if pair[0] != pair[1]),
                 min(len(declared), len(paths)))
        raise ValueError(f"{name} PATCHES #{i+1}: expected {declared[i:i+1]}, got {paths[i:i+1]}")
    actual = {p.relative_to(base).as_posix() for p in base.rglob("*")
              if p.is_file() and (p.suffix in (".patch", ".diff") or "patches" in p.relative_to(base).parts)}
    require(len(paths) == len(actual) and set(paths) == actual,
            f"{name}: unregistered or missing files {sorted(set(paths) ^ actual)}")
    for i, record in enumerate(registered, 1):
        path = record["file"]
        require(type(record["order"]) is int and record["order"] == i
                and all(isinstance(record[k], str) and record[k].strip() for k in ("reason", "impact", "upstream")),
                f"{name} #{i} {path}: invalid order or missing rationale")
        require(digest(base / path) == record["sha256"], f"{name} #{i} {path}: patch digest mismatch")
    return meta


def _gn_selection(root, skia, inherited):
    product = [item["file"] for item in skia["patches"]]
    # A later reviewed port may supply an explicit list instead of the legacy selector.
    gn = skia.get("gn_patches")
    if gn is None:
        require(tuple(digest(root / p) for p in (GN_POLICY, GN_DRIVER)) == _GN_SELECTORS,
                "unknown GN selection policy, review its explicit patch list")
        gn = [_HEADER, *_GN_CUSTOM]
        require(set(product) - inherited == set(_GN_CUSTOM), "GN selection needs review for changed port")
    require(isinstance(gn, list) and gn and gn == [p for p in product if p in gn],
            "GN selection must be an ordered subset of the product port")
    if _REFUSAL in product:
        require(_HEADER in gn and _REFUSAL in gn and gn.index(_HEADER) < gn.index(_REFUSAL),
                "016 requires 002 before it")
    return gn


def registry_config(root):
    config = read(root / "vcpkg-configuration.json")
    _registries(config)
    registry = config["default-registry"]
    require(config.get("overlay-ports") == [PORTS] and not config.get("registries")
            and registry["repository"] == REGISTRY, "unexpected overlay or registry source")
    project = read(root / ENV)["project"]
    for k in ("reference", "baseline"):
        require(registry[k] == project["registry_" + k], f"registry {k} mismatch")
    return registry


def _inherited(snapshot, registry, skia):
    original = snapshot / "registry/ports/skia"
    inherited = {"patches/" + p.name: digest(p) for p in original.iterdir()
                 if p.is_file() and p.suffix in (".patch", ".diff")}
    require(inherited, "empty registry patch inventory")
    prefix = f"{REGISTRY}/tree/{registry['baseline']}/ports/skia/"
    declared = {}
    for item in skia["patches"]:
        file = item["file"]
        if file in inherited or item["upstream"].startswith(REGISTRY + "/"):
            require(item["upstream"] == prefix + Path(file).name, f"{file}: registry source mismatch")
            declared[file] = item["sha256"]
    require(inherited == declared, "Skia patches differ from pinned registry originals")
    # The overlay relocates inherited patches. Every other edit or extra helper
    # must be disclosed, including files not mentioned in a PATCHES argument.
    upstream = {("patches/" + name if name.endswith((".patch", ".diff")) else name): info["sha256"]
                for name, info in inventory(original).items()}
    local = {name: info["sha256"] for name, info in inventory(snapshot / "recipe" / PORTS / "skia").items()
             if name != "atomvm-provenance.json"}
    changes = {name: (upstream.get(name), local.get(name)) for name in upstream.keys() | local.keys()
               if upstream.get(name) != local.get(name)}
    reviewed = {item["path"]: (item["upstream_sha256"], item["sha256"])
                for item in skia["file_differences"]}
    require(len(reviewed) == len(skia["file_differences"]), "duplicate file difference")
    for name in changes.keys() | reviewed.keys():
        require(changes.get(name) == reviewed.get(name), f"unregistered Skia port change: {name}")
    return set(inherited)


def _profiles(root):
    env = read(root / ENV)
    manifest = read(root / "vcpkg.json")
    require(manifest["name"] == "atomvmcpp" and COMPAT not in canonical(manifest).decode(),
            "expected AtomVMCPP product manifest without GM/DM")
    require(any(isinstance(dep, dict) and dep.get("name") == "skia"
                for dep in manifest["dependencies"]), "missing Skia dependency")
    presets = read(root / "CMakePresets.json")["configurePresets"]
    result = {}
    optional = sorted(set(manifest["features"]) - {"skia-tsan"})
    for key, settings in env["profiles"].items():
        name = key.rsplit("-", 1)[0]
        preset, = [p for p in presets if p["name"] == name + "-bootstrap-debug"]
        vars_ = preset["cacheVariables"]
        triplet = vars_["VCPKG_TARGET_TRIPLET"]
        require(re.fullmatch("[a-z0-9-]+", triplet) and vars_["VCPKG_HOST_TRIPLET"] == triplet
                and (root / TRIPLETS / (triplet + ".cmake")).is_file(), f"{name}: bad triplet")
        require(name not in result, f"ambiguous profile {name}")
        result[name] = dict(host_triplet=triplet, target_triplet=triplet, constraints=settings,
                            variant="regular", features=[], optional_features=optional)
    require("linux-x64" in result and "skia-tsan" in manifest["features"], "missing TSan profile")
    result["linux-x64-tsan"] = dict(result["linux-x64"], variant="tsan", features=["skia-tsan"])
    return result


def _audit(root, meta, registry):
    """Keep historical locks separate from a new recipe pending consumer review."""
    results = {}
    for index, path in enumerate(LOCKS):
        lock = read(root / path)
        pkg, = [p for p in lock["packages"] if p["name"] == "skia"]
        require(("tsan" in pkg["features"]) == bool(index), f"{path}: unexpected Skia variant")
        matches = (lock["generated_by"]["registry"] == registry
                   and pkg["upstream"]["revision"] == meta["skia_source"]["ref"]
                   and pkg["upstream"]["archive_sha512"] == meta["skia_source"]["sha512"]
                   and pkg["patches"] == meta["patches"]
                   and pkg["source"]["port_files"] == inventory_hashes(root / PORTS, "skia"))
        results[path] = {"matches": matches, "abi": pkg["abi"], "features": pkg["features"]}
    return results


def inventory_hashes(root, name):
    return {name + "/" + key: entry["sha256"] for key, entry in inventory(root / name).items()}


def derive(snapshot, source):
    """Reconstruct every semantic lock field from a previously checked file tree."""
    root = snapshot / "recipe"
    registry = registry_config(root)
    ports = {d.name for d in (root / PORTS).iterdir()}
    require(ports == {"skia", "dawn", "icu", COMPAT}, "unexpected overlay inventory")
    metadata = {name: _port(root, name, registry) for name in sorted(ports)}
    skia = metadata["skia"]
    test_only = {p["sha256"] for p in metadata[COMPAT]["patches"]}
    require(not any(p["sha256"] in test_only for name, meta in metadata.items() if name != COMPAT
                    for p in meta["patches"]), "GM/DM-only patch in product overlay")
    inherited = _inherited(snapshot, registry, skia)
    gn = _gn_selection(root, skia, inherited)
    upstream = skia["skia_source"]
    archive = snapshot / ARCHIVE
    with archive.open("rb") as stream:
        require(hashlib.file_digest(stream, "sha512").hexdigest() == upstream["sha512"],
                "Skia archive SHA512 mismatch")
    milestone, dawn = read_archive_metadata(archive, upstream["ref"])
    require(dawn == metadata["dawn"]["dawn_source"]["ref"], "Dawn mismatch with Skia DEPS")
    require(str(milestone) == read(root / PORTS / "skia/vcpkg.json")["version"], "Skia milestone mismatch")
    patches = {name: [{"order": p["order"], "path": f"{PORTS}/{name}/" + p["file"], "sha256": p["sha256"]}
                      for p in meta["patches"]] for name, meta in metadata.items()}
    product = [p["path"] for p in patches["skia"]]
    selected = [f"{PORTS}/skia/{path}" for path in gn]
    data = dict(schema_version=1, repository=source["repository"], commit=source["commit"],
                source_sha256=sha(canonical(source)), registry=registry,
                files=inventory(snapshot), patches=patches, profiles=_profiles(root),
                audit_locks=_audit(root, skia, registry),
                selections={"product": product, "gn": selected,
                            "gm_dm": selected + [p["path"] for p in patches[COMPAT]]},
                skia_source=dict(repository=upstream["repository"], commit=upstream["ref"],
                                 milestone=milestone, archive_sha512=upstream["sha512"],
                                 archive_sha256=digest(archive), dawn_commit=dawn,
                                 archive_url=archive_url(upstream["ref"])))
    return dict(data, recipe_sha256=sha(canonical(data)))


def archive_url(commit):
    require(re.fullmatch("[0-9a-f]{40}", commit), "invalid Skia commit")
    return f"https://codeload.github.com/google/skia/tar.gz/{commit}"


def gn_lock(lock, *, tools=False):
    """Project the validated GN selection for workspace.prepare_source, never for vcpkg."""
    by_path = {item["path"]: item for port in lock["patches"].values() for item in port}
    paths = lock["selections"]["gm_dm" if tools else "gn"]
    patch_list = [{"path": path, "sha256": by_path[path]["sha256"]} for path in paths]
    recipe = f"{PORTS}/skia/portfile.cmake"
    result = dict(lock["skia_source"], recipe=recipe,
                  recipe_file_sha256=lock["files"]["recipe/" + recipe]["sha256"], patches=patch_list)
    return dict(result, recipe_sha256=recipe_digest(result))
