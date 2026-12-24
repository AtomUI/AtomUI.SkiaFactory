import unittest

from scripts.wasm import select_profile


class BrowserTests(unittest.TestCase):
    def test_selects_legacy(self):
        self.assertEqual(select_profile("10.0.100").exception_mode, "legacy")

    def test_distinct_toolchains_and_render_result(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from types import SimpleNamespace

        from scripts.verify import Identity
        from scripts.wasm import run_probe

        with TemporaryDirectory() as name:
            root = Path(name)
            caches = set()
            for sdk in ("10.0.100", "11.0.100"):
                profile = select_profile(sdk)
                commands = []

                def execute(command, **kwargs):
                    commands.append(command)
                    cwd = kwargs["cwd"]
                    output = command[command.index("-o") + 1]
                    (cwd / output).write_bytes(b"fixture")
                    if output.endswith(".html"):
                        (cwd / "probe.wasm").write_bytes(b"\x00asm\x01\x00\x00\x00")
                        (cwd / "probe.js").write_bytes(b"fixture")
                    caches.add(kwargs["env"]["EM_CACHE"])
                    return SimpleNamespace(returncode=0)

                def browser(page):
                    self.assertEqual(page.parent.name, profile.target)
                    return dict(stdout="SKIA_PROBE WebGL2 ff0000ff fixture GPU",
                                environment="fixture browser", command=["probe.html"], exit_status=0)

                sdk_path = configured_sdk(root / sdk)

                def version(exe, env):
                    self.assertFalse("GITHUB_TOKEN" in env, "unexpected credential field")
                    if exe.name.startswith("emcc"):
                        Path(env["EM_CACHE"]).mkdir()
                    return f"emcc (Emscripten) {profile.version} (hash)"

                from unittest.mock import patch
                with patch.dict("os.environ", {"GITHUB_TOKEN": "private-value"}):
                    result = run_probe(profile, sdk_path, root / "out",
                                   Identity(profile.target, "a"*64, "b"*64), browser=browser,
                                   execute=execute,
                                   probe_version=version)
                self.assertEqual(result["status"], "passed")
                self.assertIn("-msimd128", commands[-1])
                self.assertEqual("-sWASM_LEGACY_EXCEPTIONS=0" in commands[-1],
                                 profile.exception_mode == "standard")
                self.assertIn("-sSUPPORT_LONGJMP=wasm", commands[0])
                self.assertIn("-fwasm-exceptions", commands[1])
            self.assertEqual(len(caches), 2)

    def test_missing_outputs_and_foreign_sdk_config(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from types import SimpleNamespace

        from scripts.verify import Identity
        from scripts.wasm import plan, run_probe

        profile = select_profile("11.0.100")
        with TemporaryDirectory() as name:
            root = Path(name)
            sdk = configured_sdk(root / "sdk")
            probe_version = lambda exe, env: "emcc (Emscripten) 6.0.3"
            result = run_probe(profile, sdk, root / "out", Identity(profile.target, "a"*64, "b"*64),
                               browser=lambda page: self.fail("browser ran without probe outputs"),
                               probe_version=probe_version,
                               execute=lambda *a, **kw: SimpleNamespace(returncode=0))
            self.assertEqual(result["status"], "failed")
            self.assertIn("jump.o", result["reason"])
            config = sdk / ".emscripten"
            config.write_text(config.read_text().replace(str(sdk / "upstream/bin"),
                                                         str(root / "different-sdk/bin")),
                              encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "LLVM_ROOT"):
                plan(profile, sdk, root / "other-out",
                     probe_version=lambda *a: self.fail("compiler ran with foreign config"))

    def test_rejects_tool_runtime_and_failed_readback(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from scripts.verify import Identity
        from scripts.wasm import check_object, link_failure, plan, validate_readback

        profile = select_profile("11.0.100")
        with TemporaryDirectory() as name:
            root = Path(name)
            with self.assertRaisesRegex(ValueError, "expected Emscripten"):
                plan(profile, configured_sdk(root / "sdk"), root / "out",
                     probe_version=lambda exe, env: "emcc (Emscripten) 3.1.56")
        fields = dict(path="runtime.a", emscripten=profile.version, architecture="wasm32",
                      threads=False, simd=True, exception_mode=profile.exception_mode)
        check_object(profile, fields)
        for key, value in (("emscripten", "3.1.56"), ("threads", True), ("simd", False),
                           ("exception_mode", "legacy")):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, key):
                check_object(profile, {**fields, key: value})
        self.assertIn("setjmp", link_failure("wasm-ld: error: undefined symbol: __wasm_longjmp"))
        result = validate_readback(profile, Identity(profile.target, "a"*64, "b"*64),
                                   dict(status="ok", backend="WebGL2", rgba="00000000", device="fixture"),
                                   environment="fixture browser", command=["probe.html"], exit_status=0)
        self.assertEqual(result["status"], "failed")
        self.assertNotIn("evidence", result)



def configured_sdk(root):
    root.mkdir()
    config = root / ".emscripten"
    config.write_text("".join(f"{name} = {str(root / relative)!r}\n" for name, relative in
                              (("LLVM_ROOT", "upstream/bin"), ("BINARYEN_ROOT", "upstream"),
                               ("NODE_JS", "node/bin/node"))), encoding="utf-8")
    return root
