"""Assemble and check release metadata from local platform archives."""

import argparse
import hashlib
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import tarfile
from urllib.parse import quote

from scripts.contracts import decode, validate
from scripts.targets import archive_name, load_platforms
from tools.download import check_base_url, digest, inspect_archive, validate_installed_package

IDENTITY = {"schema_version", "tag", "factory_commit", "repository", "sha", "milestone", "recipe_sha256"}
PROJECT = Path(__file__).resolve().parents[1]
MAX_METADATA_BYTES = 48 * 1024 * 1024  # Up to three independent compile command inventories.


def _verify_coverage(rid, targets, records):
    browser = rid.startswith("browser-")
    if rid.startswith("win-"):
        gpu_backends = {"D3D11", "D3D12"}
    elif rid in {"ios", "tvos", "maccatalyst"} or rid.startswith("osx-"):
        gpu_backends = {"Metal"}
    elif not browser:
        gpu_backends = {"Vulkan"}
    else:
        gpu_backends = set()
    seen = set()
    for record in records:
        target, check = record["target"], record["check"]
        if check != "gpu":
            if (target, check) in seen:
                raise ValueError(f"{rid}: conflicting verification for {target}/{check}")
            seen.add((target, check))
        if record["status"] != "passed":
            continue
        requested = record.get("backend")
        actual = record.get("evidence", {}).get("actual_backend")
        if check == "browser" or browser and check in {"cpu", "gpu"}:
            valid = browser and check == "browser" and requested == actual == "WebGL2"
        elif check == "gpu":
            valid = requested == actual and actual in gpu_backends
        elif check == "cpu":
            valid = all(value in {None, "CPU", "cpu"} for value in (requested, actual))
        else:
            valid = requested is None and actual is None
        if not valid:
            raise ValueError(f"{rid}: invalid backend for {target}/{check}, requested {requested!r}, actual {actual!r}")
    passed = {(record["target"], record["check"]) for record in records if record["status"] == "passed"}
    required = {"structure", "link", "browser" if rid.startswith("browser-") else "cpu"}
    missing = sorted((target["id"], check) for target in targets
                     for check in required if (target["id"], check) not in passed)
    if missing:
        details = ", ".join(f"{target}/{check}" for target, check in missing)
        raise ValueError(f"{rid}: missing passing verification for {details}")


def _read_build_info(path, top):
    with tarfile.open(path, "r:gz") as tar:
        for member in tar:
            if member.name == f"{top}/build-info.json":
                if not member.isfile() or member.size > MAX_METADATA_BYTES:
                    raise ValueError(f"invalid build-info in {path.name}")
                with tar.extractfile(member) as stream:
                    return stream.read()
    raise ValueError(f"missing build-info in {path.name}")


def assemble(directory, identity, results):
    """Return the manifest after validating all archives and verification records."""
    catalog = load_platforms()
    if set(identity) != IDENTITY:
        raise ValueError("archive set requires a complete release identity")
    names = {rid: archive_name(identity["tag"], package) for rid, package in catalog.items()}
    found = {path.name for path in directory.glob("*.tar.gz")}
    if found != set(names.values()):
        raise ValueError(f"archive set mismatch, missing {sorted(set(names.values()) - found)}, "
                         f"unexpected {sorted(found - set(names.values()))}")
    validate("verification", {"schema_version": 1, "results": results})
    assets = {}
    for rid, name in names.items():
        path = directory / name
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"expected a regular archive {name}")
        archive_sha256 = digest(path)
        records = [record for record in results if record["archive_sha256"] == archive_sha256]
        top = name.removesuffix(".tar.gz")
        raw = _read_build_info(path, top)
        info = decode(raw.decode("utf-8"))
        validate("build-info", info)
        targets = [entry["target"] for entry in info["targets"]]
        asset = dict(
            name=name, size=path.stat().st_size, sha256=archive_sha256,
            build_info_sha256=hashlib.sha256(raw).hexdigest(),
            configuration="Release", targets=targets,
            abi={entry["target"]["id"]: entry["abi"] for entry in info["targets"]},
            features={entry["target"]["id"]: entry["features"] for entry in info["targets"]},
            verification=sorted(records, key=lambda record: (
                record["target"], record["check"], record.get("backend", ""))),
        )
        _verify_coverage(rid, targets, records)
        if len(targets) > 1:
            asset["xcframework"] = True
        if rid.startswith("browser-"):
            asset["emscripten"] = rid.removeprefix("browser-wasm-emscripten-")
        assets[rid] = asset
    if {record["archive_sha256"] for record in results} - {asset["sha256"] for asset in assets.values()}:
        raise ValueError("verification refers to an archive outside this release")
    manifest = {**identity, "assets": assets}
    validate("manifest", manifest)
    for rid, name in names.items():
        with TemporaryDirectory(prefix="skia-catalog-") as scratch:
            root = Path(scratch)
            path = directory / name
            top = name.removesuffix(".tar.gz")
            inspect_archive(path, top, root, extracting=True)
            validate_installed_package(manifest, rid, root / top)
            if digest(path) != assets[rid]["sha256"]:
                raise ValueError(f"archive changed while checking {name}")
    return manifest


def _cell(value):
    return re.sub(r"([\\|`*_[\]<>])", r"\\\1", str(value)).replace("\n", " ").replace("\r", " ")


def download_table(manifest, base_url):
    check_base_url(base_url)
    release = base_url.rstrip("/") + "/" + quote(manifest["tag"])
    lines = [
        "# Skia " + manifest["tag"], "",
        "下载对应目标的归档，用 SHA256SUMS 核对摘要后解压。接入及首次绘制步骤见归档根目录的 README.md。",
        "", "[SHA256SUMS](" + release + "/SHA256SUMS) · [manifest.json](" + release + "/manifest.json)", "",
        "| RID | 文件 | 字节数 | SHA-256 | 目标与最低环境 | ABI 与工具链 | 功能 | 实测范围 |",
        "| --- | --- | ---: | --- | --- | --- | --- | --- |",
    ]
    for rid, asset in sorted(manifest["assets"].items()):
        environments, abis, features, tested = [], [], [], []
        for target in asset["targets"]:
            ident = target["id"]
            environments.append(f"{ident} ({target['os']} {target['arch']}, {target['variant']}, ≥{target['minimum']})")
            abi = {**asset["abi"][ident], **target["toolchain"]}
            abis.append(ident + " " + ", ".join(f"{key}={value}" for key, value in sorted(abi.items())))
            features.append(ident + " " + (", ".join(sorted(k for k, on in asset["features"][ident].items() if on)) or "无"))
            observations = [f"{record['check']}{'/' + record['backend'] if 'backend' in record else ''}={record['status']}"
                            for record in asset["verification"] if record["target"] == ident]
            tested.append(ident + " " + ", ".join(observations))
        name = asset["name"]
        values = [_cell(rid), f"[{name}]({release}/{quote(name)})", str(asset["size"]), asset["sha256"]]
        values.extend("<br>".join(map(_cell, group)) for group in (environments, abis, features, tested))
        lines.append("| " + " | ".join(values) + " |")
    return "\n".join(lines) + "\n"


def output_files(manifest, base_url):
    return {
        "manifest.json": json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        "SHA256SUMS": "".join(f"{asset['sha256']}  {asset['name']}\n"
                              for asset in sorted(manifest["assets"].values(), key=lambda asset: asset["name"])),
        "downloads.md": download_table(manifest, base_url),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archives", type=Path, required=True)
    parser.add_argument("--identity", type=Path, required=True)
    parser.add_argument("--verification", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--base-url", required=True, help="release download base ending in /releases/download")
    parser.add_argument("--check", action="store_true", help="recompute metadata and compare existing outputs")
    args = parser.parse_args()
    try:
        output = args.output.resolve()
        if output.is_relative_to(PROJECT):
            raise ValueError("catalog outputs must be outside the worktree")
        identity = decode(args.identity.read_text(encoding="utf-8"))
        verification = decode(args.verification.read_text(encoding="utf-8"))
        validate("verification", verification)
        manifest = assemble(args.archives, identity, verification["results"])
        files = output_files(manifest, args.base_url)
        if args.check:
            for name, content in files.items():
                if (output / name).read_bytes() != content.encode("utf-8"):
                    raise ValueError(f"catalog output changed: {name}")
        else:
            if output.exists():
                raise ValueError("catalog output already exists")
            with TemporaryDirectory(dir=output.parent, prefix=".skia-catalog-") as temp:
                staged = Path(temp) / "output"
                staged.mkdir()
                for name, content in files.items():
                    (staged / name).write_bytes(content.encode("utf-8"))
                staged.rename(output)
    except (OSError, ValueError, TypeError, KeyError, tarfile.TarError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
