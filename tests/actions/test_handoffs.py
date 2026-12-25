import os
import runpy
import unittest
import zipfile
from contextlib import redirect_stdout
from copy import deepcopy
from io import BytesIO, StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from scripts import build, release, package_apple as apple
from scripts.actions import artifacts, candidate, channel, matrix, verification
from scripts.actions.common import digest, parse_ref, read, write

REF = "12/23/" + "a" * 64


class HandoffTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        env = patch.dict(
            os.environ,
            SF_WORK=temp.name,
            GITHUB_OUTPUT="",
            GITHUB_STEP_SUMMARY="",
            GITHUB_REPOSITORY="example/project",
            GITHUB_RUN_ID="12",
            GITHUB_SHA="c" * 40,
            ARTIFACT_ID="23",
            ARTIFACT_DIGEST="d" * 64,
        )
        env.start()
        self.addCleanup(env.stop)
        output = redirect_stdout(StringIO())
        output.__enter__()
        self.addCleanup(output.__exit__, None, None, None)

    def test_flat_artifacts_and_refs(self):
        for ref in ("", "0/1/" + "f" * 64, REF + "x", REF.upper(), "123/abc/def"):
            with self.assertRaises(ValueError):
                parse_ref(ref)
        for n, names in enumerate((("../other",), ("link\\name",), ("dup", "DUP"), ("/root",))):
            stream = BytesIO()
            with zipfile.ZipFile(stream, "w") as bundle:
                for name in names:
                    bundle.writestr(name, b"test")
            with self.assertRaises(ValueError):
                artifacts.unpack(stream, self.root / str(n))

    def test_lock_replay_is_selection_independent(self):
        with patch("scripts.actions.matrix.commit", return_value="c" * 40):
            matrix.plan("platform", "all", "plan", "2")
            self.assertFalse((self.root / "lock").exists())
            lock = matrix.batch("platform", 2)
            with patch.object(artifacts, "fetch", return_value=lock):
                matrix.plan("platform", "win-arm64", "package", "2", REF)
                self.assertEqual(read(self.root / "lock/batch.json"), lock)
                with self.assertRaisesRegex(ValueError, "batch differs"):
                    matrix.plan("platform", "all", "package", "1", REF)
                lock["recipe_sha256"] = "0" * 64
                with self.assertRaisesRegex(ValueError, "batch differs"):
                    matrix.plan("platform", "linux", "package", "2", REF)

    def test_partial_index_and_scope(self):
        receipt = self.root / "package/receipt.json"
        write(receipt, {"targets": ["windows-arm64"], "sha256": "b" * 64})
        artifacts.record("package", "win-arm64", receipt)
        artifacts.index("platform", "windows", REF)
        doc = read(self.root / "index/candidate-index.json")
        self.assertEqual(doc["missing"], ["win-x64"])
        self.assertEqual(artifacts.verification_rows(doc)["include"][0]["target"], "windows-arm64")
        with self.assertRaises(ValueError):
            artifacts.verification_rows(doc, "windows-x64")
        (row,) = matrix.select("ios")
        doc["packages"] = [dict(row, ref=REF)]
        self.assertEqual(len(artifacts.verification_rows(doc)["include"]), 3)
        self.assertEqual(len(artifacts.verification_rows(doc, "ios-arm64")["include"]), 1)

    def test_apple_metadata_and_catalyst_mapping(self):
        doc = {
            "AvailableLibraries": [
                {"SupportedPlatform": "ios", "SupportedArchitectures": ["arm64"]},
                {
                    "SupportedPlatform": "ios",
                    "SupportedPlatformVariant": "simulator",
                    "SupportedArchitectures": ["x86_64", "arm64"],
                },
            ]
        }
        expected = {("ios", "device"): {"arm64"}, ("ios", "simulator"): {"arm64", "x86_64"}}
        apple.check_plist(doc, expected)
        doc["AvailableLibraries"][1]["SupportedArchitectures"].pop()
        with self.assertRaisesRegex(ValueError, "slice mismatch"):
            apple.check_plist(doc, expected)
        with patch("scripts.build.host_key", return_value="macos-arm64"):
            target = {"os": "maccatalyst", "arch": "arm64", "variant": "catalyst"}
            profile = {"host": "macos-arm64", "compiler_family": "apple_clang", "target_args": {}}
            with self.assertRaisesRegex(ValueError, "macabi"):
                build.target_settings(profile, target)
            profile.update(
                triple="arm64-apple-ios15.0-macabi",
                target_args={"extra_cflags": ["--target=arm64-apple-ios15.0-macabi"]},
            )
            self.assertFalse(build.target_settings(profile, target)["ios_use_simulator"])

    def test_cache_proof_is_per_variant_and_configuration(self):
        profiles = matrix.select(kind="cache")
        self.assertEqual(len(profiles), 5)
        for row in profiles:
            self.assertEqual(matrix.select(row["key"], "cache"), [row])
        receipt = {"key": "linux-x64-tsan", "sha256": "b" * 64}
        records = [
            {
                "configuration": config,
                "backend": "Vulkan",
                "actual_backend": "Vulkan",
                "point": n,
                "manifest_sha256": receipt["sha256"],
                "profile": receipt["key"],
                "submitted": True,
                "readback": True,
                "status": "passed",
                "executed": 1,
                "exit_status": 0,
                "environment": "test",
                "device": "test",
            }
            for n in range(8, 16)
            for config in ("Debug", "Release")
        ]
        verification.check_cache(receipt, records)
        for field, value in (("profile", "linux-x64"), ("executed", 0), ("actual_backend", "CPU")):
            with self.assertRaises(ValueError):
                verification.check_cache(receipt, [dict(records[0], **{field: value}), *records[1:]])
        with self.assertRaises(ValueError):
            verification.check_cache(receipt, records[1:])

    def test_full_assembly_across_two_runs(self):
        original = self.root / "original"
        original.mkdir()
        fixture = runpy.run_path("tests/release/catalog/test_assemble.py")["fixture"]
        identity, baseline = fixture(original)
        data = {}
        rows = matrix.select()
        for n, group in enumerate((rows[:-1], rows[-1:])):
            lock = f"lock{n}"
            data[lock] = dict(identity, revision=1)
            index = {"lock": lock, "producer": identity["factory_commit"], "packages": []}
            data[f"index{n}"] = index
            for row in group:
                key = row["key"]
                name = candidate.archive_name(identity["tag"], candidate.load_platforms()[key])
                path = original / name
                sha = digest(path)
                index["packages"].append({"ref": key, "key": key, "targets": row["targets"], "sha256": sha})
                for target in row["targets"]:
                    records = [i for i in baseline if i["target"] == target]
                    build_sha = records[0]["evidence"]["build_info_sha256"]
                    for check, backend in verification.required_checks(key):
                        if check == "gpu":
                            record = deepcopy(records[0])
                            record.update(check="gpu", backend=backend)
                            record["evidence"].update(
                                actual_backend=backend, device="fixture", submitted=True, readback=True
                            )
                            records.append(record)
                    data["proof-" + target] = {"key": target, "package": key, "results": records}
                data[key] = {
                    "name": name,
                    "key": key,
                    "kind": "platform",
                    "targets": row["targets"],
                    "lock": lock,
                    "producer": identity["factory_commit"],
                    "sha256": sha,
                    "size": path.stat().st_size,
                    "build_info_sha256": build_sha,
                }

        def fetch(ref, role, directory, kind):
            if role == "package":
                directory.mkdir()
                name = data[ref]["name"]
                os.link(original / name, directory / name)
            return data[ref]

        indexes, proofs = ["index0", "index1"], [key for key in data if key.startswith("proof-")]
        self.assertEqual(len(proofs), 18)
        with (
            patch.object(artifacts, "fetch", side_effect=fetch),
            patch.object(candidate, "commit", return_value="c" * 40),
        ):
            with self.assertRaisesRegex(ValueError, "missing packages"):
                candidate.gather("platform", "", indexes[:1], proofs, self.root)
            with self.assertRaisesRegex(ValueError, "duplicate package"):
                candidate.gather("platform", "", indexes * 2, proofs, self.root)
            with self.assertRaisesRegex(ValueError, "target differences"):
                candidate.gather("platform", "", indexes, proofs[:-1], self.root)
            with self.assertRaisesRegex(ValueError, "review is missing"):
                candidate.signed({"PKG-IOS": {"state": "进行中"}}, "PKG-IOS", "a" * 64)
            with patch.object(candidate, "signed"):
                candidate.assemble_candidate("platform", "", indexes, proofs)
                out = self.root / "candidate"
                doc = read(out / "candidate.json")
                self.assertEqual(len(candidate.materialize(out, doc, {}).assets), 16)
                for path in original.iterdir():
                    self.assertEqual(digest(path), digest(out / path.name))
                (out / "downloads.md").write_text("changed")
                with self.assertRaisesRegex(ValueError, "catalog changed"):
                    candidate.materialize(out, doc, {})

    def test_github_transport_resumes_without_replacing_and_audits_bytes(self):
        import json

        files = []
        for i in (1, 2):
            path = self.root / f"asset-{i}"
            path.write_bytes(bytes([i]))
            files.append(release.Asset.from_file(path))
        item = release.Candidate("example/project", "m1-aaaaaaaaaa", "a" * 40, tuple(files))
        transport = channel.GitHub(item, "draft")
        with self.assertRaises(PermissionError):
            release.publish(transport, item, object())
        remote = []
        refs = []
        uploads = []
        bodies = {}

        def cli(*args):
            if args[0] == "api" and args[1] == "--paginate":
                data = refs if "matching-refs" in args[-1] else uploads if "/assets?" in args[-1] else remote
                return json.dumps([data])
            if args[:2] == ("release", "create"):
                remote.append(
                    {"id": 123, "tag_name": args[2], "draft": True, "body": args[-1], "target_commitish": item.commit}
                )
            elif args[:2] == ("release", "upload"):
                path = Path(args[3])
                if path.name == "asset-2" and len(bodies) == 1:
                    bodies["interrupted"] = True
                    raise OSError("transfer interrupted")
                self.assertNotIn(path.name, bodies)
                bodies[path.name] = path.read_bytes()
                uploads.append(
                    {
                        "name": path.name,
                        "size": path.stat().st_size,
                        "digest": "sha256:" + digest(path),
                        "state": "uploaded",
                    }
                )
            elif args[:3] == ("api", "--method", "PATCH"):
                remote[0].update(draft=False, immutable=True)
                refs.append({"ref": "refs/tags/" + item.tag, "object": {"sha": item.commit, "type": "commit"}})
            elif args[:2] == ("release", "download"):
                for file in files:
                    (Path(args[4]) / file.name).write_bytes(bodies[file.name])
            else:
                self.assertIn(args[1], ("verify", "verify-asset"))
            return ""

        with patch.object(channel, "gh", side_effect=cli):
            with self.assertRaisesRegex(OSError, "interrupted"):
                release.publish(transport, item, transport.permit)
            self.assertEqual(len(uploads), 1)
            good = uploads[0]["digest"]
            uploads[0]["digest"] = "sha256:" + "e" * 64
            with self.assertRaisesRegex(ValueError, "differ"):
                release.publish(transport, item, transport.permit)
            uploads[0]["digest"] = good
            self.assertEqual(release.publish(transport, item, transport.permit).status, "draft")
            approved = channel.GitHub(item, "publish")
            self.assertEqual(release.publish(approved, item, approved.permit).status, "published")
            self.assertEqual(len(uploads), 2)
            channel.audit(item)
            self.assertTrue(read(self.root / "audit.json")["verified"])
            refs[0]["object"]["sha"] = "b" * 40
            with self.assertRaisesRegex(ValueError, "unexpected release"):
                channel.audit(item)
            self.assertFalse(read(self.root / "audit.json")["verified"])

    def test_artifact_origin_and_digests(self):
        from hashlib import sha256

        stream = BytesIO()
        path = self.root / "batch.json"
        sha = write(path, {"kind": "platform", "producer": "c" * 40})
        with zipfile.ZipFile(stream, "w") as bundle:
            bundle.write(path, "batch.json")
        raw = stream.getvalue()
        ref = f"12/23/{sha}"
        run = {
            "event": "workflow_dispatch",
            "id": 12,
            "path": ".github/workflows/platform.yml",
            "run_attempt": 1,
            "head_sha": "c" * 40,
            "head_repository": {"full_name": "example/project"},
        }
        meta = {
            "id": 23,
            "expired": False,
            "workflow_run": {"id": 12, "head_sha": "c" * 40},
            "digest": "sha256:" + sha256(raw).hexdigest(),
            "name": "skia-lock-platform-12-1",
        }

        def download(*args, stdout, **kwargs):
            stdout.write(raw)

        with (
            patch.object(artifacts, "api", side_effect=lambda path: run if "runs/" in path else meta),
            patch("subprocess.run", side_effect=download),
        ):
            self.assertEqual(artifacts.fetch(ref, "lock", self.root / "good", "platform"), read(path))
            with self.assertRaisesRegex(ValueError, "lock digest mismatch"):
                artifacts.fetch(REF, "lock", self.root / "wrong", "platform")
            meta["digest"] = "sha256:" + "b" * 64
            with self.assertRaisesRegex(ValueError, "container digest"):
                artifacts.fetch(ref, "lock", self.root / "other", "platform")
            run["event"] = "pull_request"
            with self.assertRaisesRegex(ValueError, "unexpected producer"):
                artifacts.fetch(ref, "lock", self.root / "pr", "platform")
