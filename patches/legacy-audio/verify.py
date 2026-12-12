#!/usr/bin/env python3
"""Check the audio4 candidate in temporary copies; never edit Android sources.

This is source consistency checking, NOT a Soong/C++ build or a runtime test.
Git checkouts use their pinned HEAD as baseline, while inspected working files
must equal either that baseline or the exact reviewed patch result.
The C preprocessor checks version-conditional branches with includes removed.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent


def command(args, **kwargs):
    return subprocess.run(args, text=True, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, check=True, **kwargs).stdout


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def module(text, name):
    match = re.search(r'\bname:\s*"' + re.escape(name) + r'"', text)
    if not match:
        raise ValueError(f"Missing module: {name}")
    start = text.rfind("{", 0, match.start())
    depth = 1
    for end in range(start + 1, len(text)):
        depth += (text[end] == "{") - (text[end] == "}")
        if not depth:
            return text[start:end + 1]
    raise ValueError(f"Unterminated module: {name}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-dir", type=Path, default=HERE.parents[1] / "work/android")
    for project in ("av", "base", "interfaces"):
        parser.add_argument("--" + project, type=Path, help="Override this source project")
    args = parser.parse_args()
    pins = json.loads((HERE / "inputs.json").read_text())
    report = {"static_pass": False, "build_verified": False, "runtime_verified": False,
              "flash_ready": False, "source_mutations": 0, "checks": []}

    def check(name, condition, detail):
        report["checks"].append({"name": name, "passed": bool(condition), "detail": detail})
        if not condition:
            raise ValueError(name + ": " + str(detail))

    try:
        with tempfile.TemporaryDirectory(prefix="mate20-audio-check-") as temporary:
            copies = {}
            for name, pin in pins["projects"].items():
                source = getattr(args, name) or args.source_dir / pin["path"]
                source = source.resolve(strict=True)
                git_checkout = (source / ".git").exists()
                if git_checkout:
                    head = command(["git", "-C", str(source), "rev-parse", "HEAD"]).strip()
                    check(name + "_revision", head == pin["revision"], head)
                copy = Path(temporary) / name
                copies[name] = copy
                for relative, expected in pin["files_sha256"].items():
                    original = source / relative
                    baseline = (command(["git", "-C", str(source), "show", "HEAD:" + relative]).encode()
                                if git_checkout else original.read_bytes())
                    if hashlib.sha256(baseline).hexdigest() != expected:
                        raise ValueError(f"Pinned input changed: {original}")
                    target = copy / relative
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(baseline)
                check(name + "_input_hashes", True,
                      {"files": len(pin["files_sha256"]), "baseline": "git HEAD" if git_checkout else "snapshot files"})
                if "patch" in pin:
                    patch = HERE / pin["patch"]
                    check(name + "_patch_hash", sha(patch) == pin["patch_sha256"], str(patch))
                    command(["git", "init", "-q", str(copy)])
                    command(["git", "-C", str(copy), "apply", "--check", str(patch)])
                    command(["git", "-C", str(copy), "apply", str(patch)])
                    command(["git", "-C", str(copy), "apply", "--reverse", "--check", str(patch)])
                    check(name + "_apply_and_reverse_check", True, "temporary snapshot only")
                changed = []
                for relative, original_hash in pin["files_sha256"].items():
                    actual = sha(source / relative)
                    patched = sha(copy / relative)
                    if actual not in (original_hash, patched):
                        raise ValueError(f"Unreviewed working-tree edit: {source / relative}")
                    if actual != original_hash:
                        changed.append(relative)
                check(name + "_working_files_match_reviewed_state", True,
                      {"files_with_reviewed_changes": changed})

            av, base, hardware = (copies[key] for key in ("av", "base", "interfaces"))
            library = av / "media/libaudiohal"
            impl = library / "impl"
            native = (library / "FactoryHal.cpp").read_text()
            array = re.search(r'std::array<AudioHalVersionInfo, (\d+)> sAudioHALVersions = \{(.*?)\};',
                              native, re.S)
            native_versions = re.findall(r'Type::(AIDL|HIDL), (\d+), (\d+)', array[2])
            java = (base / "media/java/android/media/AudioHalVersionInfo.java").read_text()
            java_list = re.search(r'\bVERSIONS\s*=\s*List.of\((.*?)\);', java, re.S)[1]
            java_versions = re.findall(r'(AIDL|HIDL)_(\d+)_(\d+)', java_list)
            check("native_java_versions", len(native_versions) == int(array[1]) and
                  native_versions == java_versions and native_versions[-1] == ("HIDL", "4", "0"),
                  native_versions)

            module_text = module((impl / "Android.bp").read_text(), "libaudiohal@4.0")
            expected = ["android.hardware.audio" + suffix + "@4.0" + util
                        for suffix in (".common", ".effect", "") for util in ("", "-util")]
            dependencies = re.findall(r'"(android.hardware.audio[^\"]*)"', module_text)
            hardware_bp = "\n".join(path.read_text() for path in hardware.rglob("Android.bp"))
            names = set(re.findall(r'\bname:\s*"([^\"]+)"', hardware_bp))
            check("six_hidl4_dependencies", set(dependencies) == set(expected) and
                  set(expected).issubset(names), dependencies)
            required = re.search(r'\brequired:\s*\[(.*?)\]', (library / "Android.bp").read_text(), re.S)[1]
            check("audio4_install_and_sources", '"libaudiohal@4.0"' in required and
                  all(token in module_text for token in (
                      '"libaudiohal_default"', '"libaudiohal_hidl_default"',
                      '":audio_core_hal_client_sources"', '":audio_effect_hidl_hal_client_sources"',
                      '"EffectsFactoryHalEntry.cpp"', '"-DMAJOR_VERSION=4"', '"-DMINOR_VERSION=0"')),
                  "Current client source groups, both factory entrypoints, HIDL defaults")

            audits = [
                ("DeviceHalHidl.cpp", ["mDevice", "mPrimaryDevice"],
                 ["audio/4.0/IDevice.hal", "audio/4.0/IPrimaryDevice.hal"]),
                ("DevicesFactoryHalHidl.cpp", ["factory"], ["audio/4.0/IDevicesFactory.hal"]),
                ("StreamHalHidl.cpp", ["mStream"],
                 ["audio/4.0/IStream.hal", "audio/4.0/IStreamIn.hal", "audio/4.0/IStreamOut.hal"]),
                ("EffectsFactoryHalHidl.cpp", ["mEffectsFactory"], ["audio/effect/4.0/IEffectsFactory.hal"]),
                ("EffectHalHidl.cpp", ["mEffect"], ["audio/effect/4.0/IEffect.hal"]),
            ]
            for filename, receivers, contracts in audits:
                code = (impl / filename).read_text()
                code = re.sub(r'^\s*#\s*include[^\n]*', "", code, flags=re.M)
                active = command(["cpp", "-E", "-P", "-x", "c++", "-DMAJOR_VERSION=4",
                                  "-DMINOR_VERSION=0", "-"], input=code)
                if filename == "DevicesFactoryHalHidl.cpp":
                    # The notification listener also has a local variable named factory.
                    active = active[active.index("status_t DevicesFactoryHalHidl::openDevice("):
                                    active.index("status_t DevicesFactoryHalHidl::setCallbackOnce(")]
                calls = set(re.findall(r'\b(?:' + "|".join(receivers) + r')->(\w+)\s*\(', active))
                declarations = "\n".join((hardware / path).read_text() for path in contracts)
                declarations = re.sub(r'/\*.*?\*/|//[^\n]*', "", declarations, flags=re.S)
                methods = set(re.findall(r'\b(\w+)\s*\(', declarations))
                methods |= {"debug", "ping", "linkToDeath", "getDebugInfo", "interfaceChain"}  # IBase
                check("v4_method_names_" + filename, not calls - methods,
                      {"calls": sorted(calls), "undeclared": sorted(calls - methods),
                       "signatures_and_types_compiled": False})
            report["static_pass"] = True
            report["limitations"] = ["No Soong graph or C++ type/signature compilation",
                                     "No hardware audio service connection or playback",
                                     "No SELinux, audio policy XML, Bluetooth, call or effects validation"]
    except (ValueError, OSError, subprocess.CalledProcessError, AttributeError, TypeError) as exc:
        report["error"] = str(exc)
    print(json.dumps(report, indent=2) + "\n", end="")
    return 0 if report["static_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
