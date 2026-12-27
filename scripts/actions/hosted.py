"""Extend the shared Skia source and module recipe for hosted platform builders."""
from pathlib import Path
import os
import subprocess

from scripts import toolchains, wasm
from scripts.targets import load_platforms
from .common import ROOT, digest, fingerprint, read, require


def expand(spec):
    common = read(ROOT / "profiles/linux-x64.json")
    pins = read(ROOT / "profiles/hosted.json")
    family = spec["family"]
    catalog = load_platforms()[spec["rid"]]
    require(family in ("apple_mobile", "macos", "windows", "browser")
            and family == catalog["toolchain_profile"], "wrong hosted recipe family")
    apple = family in ("macos", "apple_mobile")
    web = family == "browser"
    windows = family == "windows"
    if web:
        sdk = wasm.select_profile(spec["sdk"])
        require(spec["host"] == "linux-x64" and spec["target"] == sdk.target
                and set(spec["packs"]) == {"sdk", "node", "cache"}, "wrong workload for browser RID")
        for flags in (spec["target_args"]["extra_cflags"], spec["compile"], spec["link"]):
            require("-pthread" not in flags and "-msimd128" in flags and "-sSUPPORT_LONGJMP=wasm" in flags
                    and ("-sWASM_LEGACY_EXCEPTIONS=0" in flags) == (sdk.exception_mode == "standard"),
                    "incompatible WebAssembly flags")
    if apple:
        for part, target in zip(spec.get("slices", [spec]), catalog["targets"], strict=True):
            cpu = "arm64" if target["arch"] == "arm64" else "x86_64"
            suffix = {"simulator": "-simulator", "catalyst": "-macabi"}.get(target["variant"], "")
            os_name = "ios" if target["os"] == "maccatalyst" else target["os"]
            version = "11" if family == "macos" else part["minimum"]
            require(part["triple"] == f"{cpu}-apple-{os_name}{version}{suffix}"
                    and part["target_args"]["target_cpu"] == target["arch"], "wrong Apple slice or triple")
    if windows:
        require(spec["arch"] == catalog["targets"][0]["arch"] and spec["abi"]["crt"] == "/MT"
                and "/MT" in spec["target_args"]["extra_cflags"], "wrong Windows architecture or CRT")
    if not web:
        common["gn_tool"] = pins["gn"][spec["host"]]
    for field in ("sysroot", "target", "target_args", "vulkan_license"):
        common.pop(field)
    common["toolchains"]["profile"] = family
    if spec["compiler_family"] != "llvm":
        common["toolchains"].pop("llvm_version")
    args = common["common_args"]
    args.update(skia_use_vulkan=False, skia_use_vma=False, skia_use_metal=apple, skia_use_dawn=windows,
                skia_enable_graphite=not web, skia_enable_ganesh=web, skia_use_gl=web,
                skia_use_webgpu=False, skia_use_webgl=web, skia_use_piex=apple)
    features = common["features"]
    features.update(vulkan=False, vma=False, graphite=not web, ganesh=web, gl=web,
                    webgl2=web, dawn=windows, metal=apple, raw=apple)
    usage = common["usage"]
    usage.update(includes=["include/skia", "include/skia/include"], compile=spec["compile"],
                 link=spec["link"], frameworks=spec.get("frameworks", []), requires=spec["requires"])
    headers = common["headers"]
    headers["directories"].remove("include/third_party/vulkan")
    headers["excluded_directories"] += ["include/gpu/vk/", "include/gpu/graphite/vk/"]
    headers["required"].remove("include/gpu/graphite/vk/VulkanGraphiteContext.h")
    headers["excluded_directories"] = [path for path in headers["excluded_directories"]
                                       if not (apple and "/mtl/" in path or windows and "/dawn/" in path
                                               or web and "/ganesh/" in path)]
    if apple:
        headers["other"].extend(["include/ports/SkFontMgr_mac_ct.h", "include/ports/SkTypeface_mac.h"])
        features["coretext"] = True
    if windows:
        headers["other"].append("include/ports/SkTypeface_win.h")
        features["directwrite"] = True
    skip = {"SK_R32_SHIFT=16", "SK_VULKAN", "SK_ENABLE_AVX512_OPTS"}
    libraries = common["libraries"]
    common["dependencies"].pop("vulkanmemoryallocator")
    if not apple:
        skip.add("SK_CODEC_DECODES_RAW")
        for name in ("dng_sdk", "piex"):
            common["dependencies"].pop(name)
            libraries.remove("lib" + name + ".a")
    if web:
        skip.update(["SK_GRAPHITE", "SK_ENABLE_PRECOMPILE"])
    if windows:
        args.update(dawn_enable_d3d11=True, dawn_enable_d3d12=True)
        common["dependencies"].update(pins["dawn"])
        features.update(d3d11=True, d3d12=True)
        usage["includes"] += ["include/dawn"]
        usage["resources"] = ["resources/icudtl.dat"]
        keep_prefix = {"libjpeg", "libjpeg12", "libjpeg16", "libwebp", "libwebp_sse41", "libpng"}
        libraries = [(name[:-2] if name[:-2] in keep_prefix else name[3:-2]) + ".lib" for name in libraries]
    if web:
        libraries = [name[:-2] + ".wasm.a" for name in libraries]
        features.update(simd=True, threads=False)
    common["libraries"] = libraries
    usage["defines"] = [d for d in usage["defines"] if d not in skip] + spec["defines"]
    common["settings"].update(instruction_set=spec["instruction_set"], pic=apple,
                              optimization="/O2" if windows else "-O3")
    return {**common, **spec}


def checked_output(*args):
    return subprocess.check_output(args, text=True, timeout=60).strip()


def freeze_sdk(item, base, files, **extra):
    base = base.resolve(strict=True)
    inventory = {str(path.resolve(strict=True).relative_to(base).as_posix()): digest(path) for path in files}
    row = dict(host=item["host"], sdk=item["sdk"], target=item["target"], path=str(base),
               files=inventory, files_sha256=fingerprint(inventory))
    return dict(item, sdk_combinations=[row], **extra)


def catalyst_roots(sdk):
    support = sdk / "System/iOSSupport"
    return {"$CATALYST_HEADERS": support / "usr/include",
            "$CATALYST_FRAMEWORKS": support / "System/Library/Frameworks"}


def apple_sdk(item):
    developer = Path("/Applications") / f"Xcode_{item['xcode']}.app/Contents/Developer"
    os.environ["DEVELOPER_DIR"] = str(developer)
    require(checked_output("xcodebuild", "-version").splitlines()[0] == "Xcode " + item["xcode"],
            "Xcode does not match the recipe")
    sdk_name = item["sdk_name"]
    def xcrun(*args):
        return checked_output("xcrun", "--sdk", sdk_name, *args)

    sdk = Path(xcrun("--show-sdk-path")).resolve(strict=True)
    require(sdk.is_relative_to(developer.resolve()) and xcrun("--show-sdk-version") == item["sdk"],
            f"unexpected SDK for {item['target']}: {sdk}")
    if item["rid"] == "maccatalyst":
        support = sdk / "System/iOSSupport"
        require((support / "System/Library/Frameworks/UIKit.framework").is_dir(),
                "selected macOS SDK does not supply Mac Catalyst UIKit")
        item["extra_roots"] = {key: str(value) for key, value in catalyst_roots(sdk).items()}
        item["target_args"] = {**item["target_args"], "extra_cflags": [
            flag.replace("$SDK/", str(sdk) + "/") for flag in item["target_args"]["extra_cflags"]]}
    paths = {key: Path(xcrun("--find", exe)) for key, exe in
             (("cc", "clang"), ("cxx", "clang++"), ("ar", "libtool"))}
    files = [sdk / "SDKSettings.plist", sdk / "usr/include/stdlib.h", *paths.values()]
    tools = {k: dict(path=str(path), sha256=digest(path), version=checked_output(path, "--version").splitlines()[0]
                     if k != "ar" else xcrun("--show-sdk-build-version")) for k, path in paths.items()}
    return freeze_sdk(item, developer, files, sdk_root=str(sdk), native_tools=tools,
                      build_env={"DEVELOPER_DIR": str(developer), "SDKROOT": str(sdk)})


def prepare(item, root, cache):
    require(toolchains.host_key() == item["host"], "unexpected builder architecture")
    if item["family"] in ("macos", "apple_mobile"):
        return apple_sdk(item)
    if item["family"] == "browser":
        from .web_sdk import prepare_web
        return prepare_web(item, root, cache)
    from .windows_sdk import prepare_windows
    return prepare_windows(item, root, cache)
