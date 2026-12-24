from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.assemble import assemble


class CatalogTests(unittest.TestCase):
    def test_missing_release_archives(self):
        with TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ValueError, "archive set"):
                assemble(Path(directory), {}, [])

    def test_complete_catalog_matches_bytes_and_checksums(self):
        from hashlib import sha256
        from scripts.assemble import output_files

        with TemporaryDirectory() as directory:
            root = Path(directory)
            identity, proofs = fixture(root)
            first = assemble(root, identity, proofs)
            second = assemble(root, identity, list(reversed(proofs)))
            base = "https://fixture.test/releases/download"
            outputs = output_files(first, base)
            self.assertEqual(outputs, output_files(second, base))
            archives = sorted(root.glob("*.tar.gz"))
            self.assertEqual(len(first["assets"]), 13)
            self.assertEqual(sum(len(a["targets"]) for a in first["assets"].values()), 18)
            self.assertEqual(outputs["SHA256SUMS"], "".join(
                f"{sha256(p.read_bytes()).hexdigest()}  {p.name}\n" for p in archives))
            for asset in first["assets"].values():
                self.assertIn(f"{base}/{identity['tag']}/{asset['name']}", outputs["downloads.md"])
                self.assertEqual(asset["size"], (root / asset["name"]).stat().st_size)
            for field in ("≥1", "standard\\_library=libc++", "cpu=passed", "browser/WebGL2=passed"):
                self.assertIn(field, outputs["downloads.md"])

    def test_cli_readback_detects_changed_download_table(self):
        import json
        import subprocess
        import sys

        with TemporaryDirectory() as directory:
            root = Path(directory)
            identity, proofs = fixture(root)
            for filename, value in (("identity.json", identity),
                                    ("verification.json", {"schema_version": 1, "results": proofs})):
                (root / filename).write_text(json.dumps(value), encoding="utf-8")
            output = root / "catalog"
            args = [sys.executable, "-B", "-m", "scripts.assemble", "--archives", str(root),
                    "--identity", str(root / "identity.json"), "--verification", str(root / "verification.json"),
                    "--output", str(output), "--base-url", "https://fixture.test/releases/download"]
            subprocess.run(args, check=True)
            subprocess.run([*args, "--check"], check=True)
            (output / "downloads.md").write_text("modified", encoding="utf-8")
            process = subprocess.run([*args, "--check"], capture_output=True)
            self.assertNotEqual(process.returncode, 0)
            self.assertIn(b"catalog output changed", process.stderr)

    def test_platform_backend_and_conflicting_checks(self):
        from copy import deepcopy

        with TemporaryDirectory() as directory:
            root = Path(directory)
            identity, proofs = fixture(root)
            browser = next(i for i, row in enumerate(proofs) if row["check"] == "browser")
            cpu = next(i for i, row in enumerate(proofs) if row["check"] == "cpu")
            for index, backend in ((browser, "Vulkan"), (cpu, "Metal")):
                candidate = deepcopy(proofs)
                candidate[index]["backend"] = backend
                candidate[index]["evidence"]["actual_backend"] = backend
                with self.assertRaisesRegex(ValueError, "backend"):
                    assemble(root, identity, candidate)
            rejected = {**proofs[cpu], "status": "failed", "reason": "wrong result", "backend": "CPU"}
            with self.assertRaisesRegex(ValueError, "conflicting"):
                assemble(root, identity, [*proofs, rejected])

    def test_conflicts_and_missing_verification(self):
        from copy import deepcopy

        with TemporaryDirectory() as directory:
            root = Path(directory)
            identity, proofs = fixture(root)
            for changes in (
                proofs[1:],
                [*proofs, proofs[0]],
                [{**proofs[0], "status": "skipped", "reason": "fixture"}, *proofs[1:]],
            ):
                with self.assertRaises(ValueError):
                    assemble(root, identity, changes)
            bad = deepcopy(proofs)
            bad[0]["evidence"]["target"] = "linux-arm64"
            with self.assertRaises(ValueError):
                assemble(root, identity, bad)
            with self.assertRaisesRegex(ValueError, "identity"):
                assemble(root, {**identity, "recipe_sha256": "d" * 64}, proofs)
            archive = next(root.glob("*.tar.gz"))
            with archive.open("ab") as stream:
                stream.write(b"modified")
            with self.assertRaises(ValueError):
                assemble(root, identity, proofs)


def fixture(root):
    from hashlib import sha256
    from io import BytesIO
    import json
    import runpy
    import tarfile

    helper = Path(__file__).resolve().parents[2] / "contracts/package/test_contracts.py"
    baseline, packages = runpy.run_path(str(helper))["fixture"]()
    proofs = []
    for rid, raw in packages.items():
        info = json.loads(raw)
        asset = baseline["assets"][rid]
        top = asset["name"].removesuffix(".tar.gz")
        files = {"build-info.json": raw, "README.md": b"Instructions",
                 "examples/minimal/main.cpp": b"int main() {}", "licenses/LICENSE": b"fixture license",
                 "include/skia.h": b"int market();", "lib/skia.a": b"!<arch>\n",
                 "lib/cmake/SkiaFactory/SkiaFactoryConfig.cmake": b"# fixture"}
        for record in info["targets"]:
            profile = "out/Release-" + info["target_name"]
            if len(info["targets"]) > 1:
                profile += "/" + record["target"]["id"]
            files[f"{profile}/defines.txt"] = b""
            files[f"{profile}/args.gn"] = b"is_debug=false"
        archive = root / asset["name"]
        with tarfile.open(archive, "w:gz") as tar:
            for name, content in files.items():
                item = tarfile.TarInfo(f"{top}/{name}")
                item.size = len(content)
                tar.addfile(item, BytesIO(content))
        archive_digest = sha256(archive.read_bytes()).hexdigest()
        for record in info["targets"]:
            target = record["target"]["id"]
            for check in ("structure", "link", "browser" if rid.startswith("browser-") else "cpu"):
                proof = dict(executed=1, command=["fixture"], exit_status=0, environment="fixture",
                             target=target, build_info_sha256=sha256(raw).hexdigest())
                row = dict(target=target, archive_sha256=archive_digest, check=check,
                           status="passed", evidence=proof)
                if check == "cpu":
                    proof["actual_backend"] = "cpu"
                if check in ("cpu", "browser"):
                    proof["readback"] = True
                if check == "browser":
                    row["backend"] = "WebGL2"
                    proof.update(actual_backend="WebGL2", device="fixture device", submitted=True)
                proofs.append(row)
    baseline.pop("assets")
    return baseline, proofs
