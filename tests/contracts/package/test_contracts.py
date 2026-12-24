import json
import unittest

from scripts.contracts import decode, validate


def evidence(target="linux-x64", **extras):
    return dict(target=target, executed=1, command=["check"], exit_status=0, environment="fixture",
                build_info_sha256="c"*64, **extras)


class RejectionTests(unittest.TestCase):
    def test_def_03_2_reject_duplicate(self):
        with self.assertRaisesRegex(ValueError, "duplicate"):
            decode('{"schema_version":1,"schema_version":2}')

    def test_def_03_3_gpu_requires_actual_render(self):
        entry = dict(target="linux-x64", archive_sha256="a"*64, backend="Vulkan",
                     check="gpu", status="passed", evidence=evidence())
        with self.assertRaises(ValueError):
            validate("verification", dict(schema_version=1, results=[entry]))


def fixture():
    from hashlib import sha256
    from scripts.targets import archive_name, load_platforms

    manifest = dict(schema_version=1, tag="m160-8545bf8ac9", sha="8545bf8ac9"+"a"*30,
                    factory_commit="b"*64, recipe_sha256="c"*64, repository="google/skia",
                    milestone=160, assets={})
    packages = {}
    for rid, package in load_platforms().items():
        records = []
        for item in package["targets"]:
            target = {**item, "minimum": "1", "triple": "fixture-target", "toolchain": {"compiler": "fixture"}}
            if rid.startswith("browser-"):
                target["toolchain"] = {"emscripten": rid.rsplit("-", 1)[1]}
            records.append(dict(target=target, abi=dict(standard_library="libc++", mode="fixture",
                                                        exceptions=False, rtti=False, **({"crt": "/MD"} if rid.startswith("win-") else {})),
                                features={"graphite": True},
                                build=dict(gn={}, compile={"cxx": ["-O2", "-O3"]}, archive=[], link=None,
                                           overrides={"lib/example.a": {"compile": {"cxx": ["-O0"]}}},
                                           configuration="Release", optimization="O3", instruction_set="fixture",
                                           pic=True, lto=False, sanitizers=[]),
                                usage=dict(includes=["include"], defines=[], compile=[], libraries=["lib/skia.a"],
                                           frameworks=[], link=[], resources=[], requires=["fixture SDK"])))
        info = {key: manifest[key] for key in ("schema_version", "tag", "sha", "factory_commit", "recipe_sha256")}
        info.update(repository=manifest["repository"], rid=rid, target_name=package["target_name"], targets=records, patches=[], dependencies=[])
        raw = json.dumps(info).encode()
        packages[rid] = raw
        asset = dict(name=archive_name(manifest["tag"], package), size=123, sha256="a"*64,
                     build_info_sha256=sha256(raw).hexdigest(), targets=[r["target"] for r in records],
                     features={r["target"]["id"]: r["features"] for r in records},
                     abi={r["target"]["id"]: r["abi"] for r in records},
                     configuration="Release", verification=[])
        if len(records) > 1:
            asset["xcframework"] = True
        if rid.startswith("browser-"):
            asset["emscripten"] = rid.rsplit("-", 1)[1]
        manifest["assets"][rid] = asset
    return manifest, packages


class PackageTests(unittest.TestCase):
    def test_gpu_backend_evidence_is_independent(self):
        common = dict(target="windows-x64", archive_sha256="a"*64, check="gpu", status="passed")
        results = [dict(common, backend=backend, evidence=evidence(target="windows-x64", actual_backend=backend,
                        device="fixture GPU", submitted=True, readback=True))
                   for backend in ("D3D11", "D3D12")]
        validate("verification", dict(schema_version=1, results=results))
        results[0]["evidence"]["actual_backend"] = "CPU"
        with self.assertRaisesRegex(ValueError, "render"):
            validate("verification", dict(schema_version=1, results=results))


    def test_def_03_1_validate_all_package_shapes(self):
        from scripts.contracts import validate_asset

        manifest, packages = fixture()
        for rid, raw in packages.items():
            with self.subTest(rid=rid):
                validate_asset(manifest, rid, raw)
                self.assertEqual(decode(json.dumps(decode(raw.decode()))), decode(raw.decode()))

    def test_def_03_2_invalid_fields_and_paths(self):
        _, packages = fixture()
        for field, value in [("schema_version", 2), ("recipe_sha256", "short")]:
            doc = json.loads(packages["linux-x64"])
            doc[field] = value
            with self.assertRaises(ValueError):
                validate("build-info", doc)
        for path in ("/etc/library", "lib/../library", r"lib\library"):
            doc = json.loads(packages["linux-x64"])
            doc["targets"][0]["usage"]["libraries"] = [path]
            with self.assertRaises(ValueError):
                validate("build-info", doc)

    def test_def_03_3_reject_wrong_slice_or_archive(self):
        for target, digest, proof in (("ios-simulator-arm64", "a"*64, "c"*64),
                                     ("linux-x64", "f"*64, "c"*64),
                                     ("linux-x64", "a"*64, "f"*64)):
            manifest, _ = fixture()
            manifest["assets"]["linux-x64"]["verification"] = [
                dict(target=target, archive_sha256=digest, check="link", status="passed",
                     evidence={**evidence(target=target), "build_info_sha256": proof})]
            with self.assertRaises(ValueError):
                validate("manifest", manifest)

    def test_def_03_4_preserve_order_and_separate_private_flags(self):
        _, packages = fixture()
        doc = decode(packages["ios"].decode())
        restored = decode(json.dumps(doc))
        self.assertEqual(restored["targets"][0]["build"]["compile"]["cxx"], ["-O2", "-O3"])
        self.assertEqual(restored["targets"][0]["build"]["overrides"]["lib/example.a"]["compile"]["cxx"], ["-O0"])
        for key, value in (("abi", None), ("usage", {**doc["targets"][0]["usage"], "compile": ["-O3"]})):
            candidate = decode(json.dumps(doc))
            candidate["targets"][0][key] = value
            with self.assertRaises(ValueError):
                validate("build-info", candidate)

    def test_rejects_missing_or_incompatible_consumer_inputs(self):
        _, packages = fixture()
        for rid, group, field, value in (
            ("win-x64", "abi", "crt", "/MDd"),
            ("browser-wasm-emscripten-6.0.3", "target", "toolchain", {"emscripten": "3.1.56"}),
            ("linux-x64", "target", "toolchain", {}),
            ("linux-x64", "usage", "includes", []),
            ("linux-x64", "usage", "compile", ["/O2"]),
            ("linux-x64", "usage", "compile", ["-Ofast"]),
            ("linux-x64", "build", "overrides", {"../lib": {}}),
            ("linux-x64", "build", "overrides", {"lib/a": {"compile": {"cxx": ["-I/home/test"]}}}),
        ):
            with self.subTest(rid=rid, field=field, value=value):
                candidate = json.loads(packages[rid])
                candidate["targets"][0][group][field] = value
                with self.assertRaises(ValueError):
                    validate("build-info", candidate)

    def test_rejects_borrowed_or_contradictory_evidence(self):
        entry = dict(target="ios-arm64", archive_sha256="a"*64, check="cpu", status="passed")
        for changes in (
            {"evidence": evidence("ios-simulator-arm64", readback=True)},
            {"evidence": evidence("ios-arm64")},
            {"status": "skipped", "reason": "no device", "evidence": evidence("ios-arm64", readback=True)},
            {"reason": "did not execute", "evidence": evidence("ios-arm64", readback=True)},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                validate("verification", dict(schema_version=1, results=[{**entry, **changes}]))
