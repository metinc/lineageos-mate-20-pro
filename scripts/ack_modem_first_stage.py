"""Relink the matched Android first stage with the LYA modem mount hook."""
from pathlib import Path
import re
import shlex
import shutil
import subprocess

from prepare_ack_persistent_data import replace, sha


def build_first_stage(android, out, source_headers, spec, expected_binary, *,
                      radio_extension=False, telephony_overlay=False):
    module = "init_first_stage/android_ramdisk_arm64_armv8-a"
    modules = android / "out/gapps/soong/.intermediates/system/core/init" / module
    product = android / "out/gapps/soong/build.lineage_lya_ack_mali_gapps"
    compile_flags = "m.init_first_stage_android_ramdisk_arm64_armv8-a.cFlags1"
    source_path = android / "system/core/init/first_stage_init.cpp"
    root = android.parents[1]
    if sha(source_path) != spec["source_inputs"][str(source_path.relative_to(root))]:
        raise ValueError("Android first-stage source changed")
    if (modules / "init").read_bytes() != expected_binary:
        raise ValueError("First-stage build output differs from the matched archive")

    variables = {}
    with product.with_name(product.name + ".ninja").open() as ninja:
        for line in ninja:
            if line.startswith("rule "):
                break
            key, separator, value = line.rstrip("\n").partition(" = ")
            if separator and key.startswith("g.android.soong.cc.config."):
                variables[key] = value

    link = {}
    with product.with_name(product.name + ".4.ninja").open() as ninja:
        for line in ninja:
            if line.startswith(compile_flags + " = "):
                variables[compile_flags] = line.partition(" = ")[2].strip()
            if line.lstrip().endswith(f"{module}/unstripped/init: $\n"):
                for binding in ninja:
                    if not binding.strip():
                        break
                    key, separator, value = binding.strip().partition(" = ")
                    if separator and key in {"crtBegin", "crtEnd", "ldCmd", "ldFlags"}:
                        link[key] = value
                break
    if len(link) != 4 or compile_flags not in variables:
        raise ValueError("Android first-stage compile or link recipe missing")

    def expand(text):
        return re.sub(r"\$\{([^}]+)\}", lambda match: expand(variables[match[1]]), text)

    out.mkdir()
    headers = [source_headers / name for name in (
        "modem-tree-first-stage.h", "modem-tree-mounts.h", "lya-modem-mount-paths.h")]
    if radio_extension:
        headers.extend(source_headers / name for name in (
            "radio-extension-first-stage.h", "radio-extension-mounts.h"))
    for header in headers:
        shutil.copyfile(header, out / header.name)
    source = out / source_path.name
    body = replace(source_path.read_text(), '#include "first_stage_init.h"',
                   '#include "first_stage_init.h"\n#include "modem-tree-first-stage.h"')
    if radio_extension:
        body = replace(body, '#include "modem-tree-first-stage.h"',
                       '#include "modem-tree-first-stage.h"\n#include "radio-extension-first-stage.h"')
    marker = '    struct stat new_root_info{};\n'
    body = replace(body, marker,
                   "    // Keep modem mounts detached while DoFirstStageMount switches root.\n"
                   "    if (argc == 2 && strcmp(argv[1], lya_modem::first_stage_arg) == 0 &&\n"
                   "        lya_attach_modem_trees()) {\n"
                   '        PLOG(FATAL) << "Failed to attach LYA modem mounts after first-stage mount";\n'
                   "    }\n\n" + marker)
    if radio_extension:
        body = replace(body, marker,
                       "    if (argc == 2 && strcmp(argv[1], lya_modem::first_stage_arg) == 0 &&\n"
                       "        lya_attach_radio_extension()) {\n"
                       '        PLOG(FATAL) << "Failed to attach LYA radio system extension";\n'
                       "    }\n\n" + marker)
    source.write_text(body)

    obj = out / "first_stage_init.o"
    compiler = expand(link["ldCmd"])
    compile_cmd = [compiler, "-c", *shlex.split(expand(variables[compile_flags])),
                   "-iquote", str(source_path.parent), str(source), "-o", str(obj)]
    if telephony_overlay:
        compile_cmd.insert(2, "-DLYA_RADIO_TELEPHONY_OVERLAY")
    original_rsp = modules / "unstripped/init.rsp"
    rsp = out / "init.rsp"
    original_obj = modules / "obj/system/core/init/first_stage_init.o"
    rsp.write_text(replace(original_rsp.read_text(), str(original_obj.relative_to(android)), str(obj)))
    unstripped = out / "init.unstripped"
    link_cmd = [compiler, expand(link["crtBegin"]), "@" + str(rsp), expand(link["crtEnd"]),
                "-o", str(unstripped), *shlex.split(expand(link["ldFlags"]))]
    binary = out / "init"
    strip = android / "build/soong/scripts/strip.sh"
    tools = android / "prebuilts/build-tools/linux-x86/bin"
    strip_env = {
        "CLANG_BIN": str(android / Path(compiler).parent),
        "CREATE_MINIDEBUGINFO": str(tools / "create_minidebuginfo"),
        "XZ": str(tools / "xz"),
    }
    strip_cmd = ["env", *[f"{key}={value}" for key, value in strip_env.items()],
                 str(strip), "--keep-mini-debug-info", "-i", str(unstripped),
                 "-o", str(binary), "-d", str(binary.with_suffix(".d"))]
    commands = [compile_cmd, link_cmd, strip_cmd]
    for command in commands:
        subprocess.run(command, cwd=android, check=True, timeout=90)

    inputs = [Path(__file__), source_path, original_rsp, modules / "init", strip, *headers]
    return binary, commands, {str(path.relative_to(root)): sha(path) for path in inputs}
