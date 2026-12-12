#!/usr/bin/env python3
"""Compile the vendor TrustedCore kernel client and partially link the ACK loader."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import shlex
import subprocess

from elftools.elf.elffile import ELFFile
from elftools.elf.relocation import RelocationSection

from ack_unified_display_overlay import OWNER_PATHS, extend_modem_mailbox_owner
from build_ack_modem_rnic_check import ROOT, sha
from test_ack_appvcom_startup import function
from verify_ack_trustedcore_abi import HEADER as REFERENCE_WIRE_HEADER, structure, table as read_layout

SOURCES = tuple(map(Path, (
    "core/teek_client_api.c", "core/session_manager.c", "core/gp_ops.c",
    "core/mailbox_mempool.c", "core/mem.c", "core/tc_client_driver.c",
    "core/teec_daemon_auth.c", "core/cmdmonitor.c", "core/tzdebug.c",
    "core/tz_spi_notify.c", "core/installed_smc.c",
    "core/agent.c", "auth/auth_base_impl.c", "auth/client_hash_auth.c", "auth/security_auth_enhance.c",
)))
NATIVE_SOURCES = tuple(REFERENCE_WIRE_HEADER.with_name(f"lya-trustedcore-{name}.c")
                       for name in ("exchange", "exchange-native", "dispatch", "ring", "smc", "secs", "wait",
                                    "session", "crypto", "crypto-native", "auth", "shadow", "shadow-native"))
STARTUP_SOURCES = tuple(REFERENCE_WIRE_HEADER.with_name(f"lya-trustedcore-{name}.c")
                        for name in ("bootstrap", "startup", "startup-native", "cfc", "cfc-sequence"))
CLIENT_CALLS = {
    "TEEK_InitializeContext", "TEEK_FinalizeContext", "TEEK_OpenSession",
    "TEEK_CloseSession", "TEEK_InvokeCommand",
}
CLIENT_LIFECYCLE_CALLS = {
    "check_teecd_access", "tc_find_dev_file", "tc_ns_client_open", "tc_ns_client_close",
}
DAEMON_LABEL_IMPORTS = {"security_secctx_to_secid", "security_task_getlsmprop_obj"}
MONITOR_CALLS = {"cmd_monitor_log", "cmd_monitor_logend", "init_cmd_monitor", "tzdebug_init",
                 "show_cmd_bitmap", "wakeup_tc_siq", "lya_tc_exchange_log_queue",
                 "lya_tc_exchange_request_dump", "lya_tc_smc_request_dump"}
NOTIFY_CALLS = {"tc_ns_tst_cmd", "tz_spi_exit", "tz_spi_init"}
LOADER_BSP_PROVIDERS = {
    "balong_timer/timer_slice.c": ("bsp_get_slice_value",),
    "version/version_balong.c": ("bsp_get_version_info",),
    "log/bsp_om_log.c": ("bsp_print",),
    "sec_nvim/nv_base.c": ("bsp_nvm_mreset_load",),
    "loadm/modem_cold_patch.c": ("bsp_nvem_cold_patch_read", "bsp_nvem_cold_patch_write"),
    "sec_nvim/nv_emmc.c": ("nv_private_cold_patch_read", "nv_private_cold_patch_write"),
}
# nv_base and nv_emmc are already bound by the loader BSP check.
NV_PROVIDERS = (
    "nv_ctrl", "nv_comm", "nv_debug", "nv_index", "nv_partition_upgrade",
    "nv_partition_img", "nv_partition_bakup", "nv_partition_factory",
    "nv_factory_check", "nv_msg", "nv_proc", "nv_verify",
)
CONTROL_PROVIDERS = (
    "s_memory/s_memory", "sysctrl/sysctrl", "ipc/ipc_balong",
    "icc/icc_core", "icc/icc_linux", "icc/icc_debug",
    "reset/reset_balong", "sync/sync_balong", "sec_call/sec_call", "fiq/fiq_smp",
    "mem/mem_balong",
    "balong_timer/hardtimer_core", "balong_timer/hardtimer_arm", "balong_timer/softtimer_balong",
    "adp/adp_timer", "hwadp/hwadp_balong", "hwadp/hwadp_core", "hwadp/hwadp_debug",
    "pm_om/pm_om", "pm_om/pm_om_debug", "pm_om/pm_om_platform", "pm_om/pm_om_pressure",
    "pm_om/modem_log_linux", "pm_om/bsp_ring_buffer",
    "onoff/bsp_modem_boot", "onoff/power_on", "onoff/power_off", "onoff/power_exchange",
    "rfile/rfile_balong", "rfile/rfile_wire", "rfile/rfile_vfs", "rfile/adp_rfile",
    "dump/mdmap/dump_area", "dump/mdmap/dump_hook",
    "adp/adp_version", "hds/bsp_hds_ind", "hds/bsp_hds_service", "hds/bsp_hds_log",
    "diag/adp/adp_diag", "diag/comm/diag_comm", "diag/report/diag_report",
    "diag/serivce/diag_service", "diag/serivce/msp_service",
    "diag/cpm/diag_port_manager", "diag/debug/diag_system_debug",
    "diag/ppm/OmCommonPpm", "diag/ppm/OmPortSwitch", "diag/ppm/OmUsbPpm",
    "diag/ppm/OmVcomPpm",
    "udi/udi_balong", "udi/adp_udi",
    "adp/adp_usb",
    "diag/scm/scm_cnf_dst", "diag/scm/scm_cnf_src", "diag/scm/scm_common",
    "diag/scm/scm_debug", "diag/scm/scm_ind_dst", "diag/scm/scm_ind_src",
    "diag/scm/scm_init", "diag/scm/scm_rate_ctrl",
    "adp/adp_socp", "socp/socp_balong", "socp/socp_ind_delay", "socp/socp_debug",
    "socp/deflate", "socp/soft_decode/soft_cfg", "socp/soft_decode/soft_decode",
    "socp/soft_decode/hdlc", "socp/soft_decode/ring_buffer",
)
AGENT_CALLS = {"agent_init", "agent_exit", "agent_process_work", "put_agent_event",
               "tc_ns_register_agent", "tc_ns_unregister_agent",
               "tc_ns_installed_agent_io"}
STARTUP_CALLS = {"tc_ns_start_installed_exchange", "lya_tc_startup_native_init",
                 "lya_tc_startup_native_run", "lya_tc_startup_run",
                 "lya_tc_exchange_stop", "tc_ns_start_installed_service"}
CFC_MARKERS = {
    "session_manager": ("__cfc_enter_TC_NS_OpenSession", "__cfc_enter_tc_client_session_ioctl",
                        "__cfc_ret_tc_client_ioctl_succ0", "__cfc_ret_tc_client_ioctl_fail0"),
    "gp_ops": ("__cfc_enter_tc_client_call",),
    "teek_client_api": ("__cfc_enter_TEEK_OpenSession", "__cfc_ret_TEEK_OpenSession_succ0",
                        "__cfc_ret_TEEK_OpenSession_fail0"),
    "tc_client_driver": ("__cfc_enter_tc_client_ioctl",),
    "auth_base_impl": ("__cfc_send_tee_calc_task_hash_fix_val_start",
                       "__cfc_send_tee_calc_task_hash_fix_val_stop",
                       "__cfc_send_tee_calc_task_hash_rand_val_start",
                       "__cfc_send_tee_calc_task_hash_rand_val_stop"),
}
AUTH_CALLS = {
    "append_teec_token", "calc_client_auth_hash", "clean_session_secure_information",
    "do_encryption", "encrypt_login_info", "get_session_secure_params",
    "is_opensession_by_index", "load_security_enhance_info", "post_process_token",
}
AUTH_CRYPTO_IMPORTS = {
    "crypto_alloc_shash", "crypto_alloc_skcipher", "crypto_skcipher_decrypt",
    "crypto_skcipher_encrypt", "get_random_bytes", "wait_for_random_bytes",
}


def symbols(path):
    with path.open("rb") as stream:
        elf = ELFFile(stream)
        if elf["e_machine"] != "EM_AARCH64":
            raise ValueError(f"Expected AArch64 object: {path}")
        return {entry.name: entry["st_shndx"] for entry in
                elf.get_section_by_name(".symtab").iter_symbols() if entry.name}


def check_loader_bsp(build, output, linker, commands, loader_symbols):
    records = {row["source"]: row for row in commands}
    objects = []
    verified = {}
    imports = {symbol for symbol, section in loader_symbols.items() if section == "SHN_UNDEF"}
    for name, exports in LOADER_BSP_PROVIDERS.items():
        source = f"drivers/hisi/modem/drv/{name}"
        row = records[source]
        path = (build / "objects" / source).with_suffix(".o")
        if row["exit_code"] or sha(path) != row["object_sha256"]:
            raise SystemExit(f"The build needs a verified {source} object")
        provider_symbols = symbols(path)
        if name == "balong_timer/timer_slice.c":
            slice_imports = ("of_address_to_resource", "__ioremap_prot", "iounmap")
            if ("bsp_get_version_info" in provider_symbols or
                    any(provider_symbols.get(call) != "SHN_UNDEF" for call in slice_imports)):
                raise SystemExit("The slice counters must bind board registers before modem version init")
        for symbol in exports:
            if (symbol not in imports or
                    provider_symbols.get(symbol, "SHN_UNDEF") == "SHN_UNDEF"):
                raise SystemExit(f"The loader must bind {symbol} to its native modem provider")
            verified[symbol] = {"source": source, "object_sha256": sha(path),
                                "reference_source_sha256": row["original_sha256"]}
        objects.append(path)
        imports.update(symbol for symbol, section in provider_symbols.items() if section == "SHN_UNDEF")

    candidate = output / "loader-teek-with-bsp.o"
    subprocess.run([str(linker), "-r", "-o", str(candidate),
                    str(output / "loader-teek-with-cfc-rules.o"), *map(str, objects)],
                   check=True, timeout=60)
    table = symbols(candidate)
    if any(table.get(name, "SHN_UNDEF") == "SHN_UNDEF" for name in verified):
        raise SystemExit("The partial link lost a required loader BSP provider")
    if "hisi_nve_direct_access" in table:
        raise SystemExit("The loader must use private userdata for the cold-patch record")
    return {"resolved": verified, "remaining_cold_patch_calls": [],
            "combined_object_sha256": sha(candidate)}


def check_loader_nv(build, output, linker, commands, kernel_symbols):
    records = {row["source"]: row for row in commands}
    bsp = output / "loader-teek-with-bsp.o"
    sources = {}
    objects = []
    for name in NV_PROVIDERS:
        source = f"drivers/hisi/modem/drv/sec_nvim/{name}.c"
        row = records[source]
        obj = (build / "objects" / source).with_suffix(".o")
        if row["exit_code"] or sha(obj) != row["object_sha256"]:
            raise SystemExit(f"The NV partial link requires a verified {source} object")
        objects.append(obj)
        installed = ROOT / "work/kernel/source-restored" / source
        sources[source] = {
            "object_sha256": row["object_sha256"],
            "harmony_source_sha256": row["original_sha256"],
            "emui_source_sha256": sha(installed) if installed.is_file() else None,
        }

    ctrl = symbols(build / "objects/drivers/hisi/modem/drv/sec_nvim/nv_ctrl.o")
    file_imports = {"nv_private_file_open", "nv_private_file_access", "nv_private_file_remove", "kernel_read",
                    "kernel_write", "vfs_fsync", "vfs_llseek", "filp_close"}
    legacy_imports = {"bsp_open", "bsp_read", "bsp_write_sync", "bsp_lseek",
                      "bsp_tell", "bsp_close", "bsp_access", "bsp_remove"}
    if (any(ctrl.get(name) != "SHN_UNDEF" for name in file_imports) or
            any(ctrl.get(name) == "SHN_UNDEF" for name in legacy_imports)):
        raise SystemExit("NV file control must use the pinned userdata and direct VFS I/O")
    image = symbols(build / "objects/drivers/hisi/modem/drv/sec_nvim/nv_partition_img.o")
    image_imports = {"nv_private_tree_check", "nv_private_promote_backup", "nv_file_remove"}
    if (any(image.get(name) != "SHN_UNDEF" for name in image_imports) or
            any(image.get(name) == "SHN_UNDEF" for name in
                ("bsp_stat", "bsp_opendir", "bsp_readdir", "bsp_closedir",
                 "bsp_rmdir", "bsp_remove", "bsp_rename"))):
        raise SystemExit("NV image validation and recovery must use the private backing")

    candidate = output / "loader-teek-with-nv.o"
    subprocess.run([str(linker), "-r", "-o", str(candidate), str(bsp), *map(str, objects)],
                   check=True, timeout=60)
    before = symbols(bsp)
    table = symbols(candidate)
    imports = {symbol for symbol, section in table.items() if section == "SHN_UNDEF"}
    legacy_files = legacy_imports | {
        "bsp_stat", "bsp_opendir", "bsp_readdir", "bsp_closedir", "bsp_rmdir", "bsp_rename",
    }
    if imports & legacy_files or any(name.startswith("mdrv_file_") for name in imports):
        raise SystemExit("The NV partial link still depends on the legacy file adapter")
    backup = symbols(build / "objects/drivers/hisi/modem/drv/sec_nvim/nv_partition_bakup.o")
    if any(backup.get(name) != "SHN_UNDEF" for name in
           ("nv_private_mark_backup", "nv_private_file_access")):
        raise SystemExit("Backup NV writes and recovery must use the private marker")
    unresolved_nv = {name for name in imports
                     if name.startswith(("nv_", "g_nv_", "bsp_nvm_")) or name == "modemNv_ProcInit"}
    if unresolved_nv:
        raise SystemExit("Missing native NV providers: " + ", ".join(sorted(unresolved_nv)))
    resolved = [symbol for symbol, section in before.items()
                if section == "SHN_UNDEF" and table.get(symbol, "SHN_UNDEF") != "SHN_UNDEF"]
    return {
        "resolved_loader_and_bsp_imports": sorted(resolved),
        "objects": sources,
        "combined_object_sha256": sha(candidate),
        "private_file_control_imports": sorted(file_imports),
        "private_image_recovery_imports": sorted(image_imports),
        "legacy_file_adapter_imports": [],
        "imports_without_global_symbol": sorted(imports - kernel_symbols),
    }


def compile_modem_mailbox_owner(output):
    unified = ROOT / "work/lya-wifi-private-build"
    kernel = ROOT / "work/kernel-ack-6.18/keymint-kernel"
    cmd_file = unified / "drivers/soc/hisilicon/.lya-usb-voltage.o.cmd"
    saved = shlex.split(cmd_file.read_text().splitlines()[0].split(" := ", 1)[1])
    flags = [item for item in saved[:saved.index("-c")] if not item.startswith("-Wp,-MMD,")]
    files = {name: (kernel / name).read_bytes() for name in OWNER_PATHS}
    extend_modem_mailbox_owner(files)
    staged = output / "modem-mailbox-owner"
    staged.mkdir()
    for name in OWNER_PATHS[:2]:
        (staged / Path(name).name).write_bytes(files[name])
    implementation = ROOT / "device/huawei/lya/ack/usb/lya-modem-mailbox-owner.inc"
    (staged / implementation.name).write_bytes(implementation.read_bytes())
    obj = staged / "lya-usb-voltage.o"
    result = subprocess.run([*flags, "-I" + str((kernel / OWNER_PATHS[0]).parent),
                             "-c", "-o", str(obj), str(staged / Path(OWNER_PATHS[0]).name)],
                            cwd=unified, capture_output=True, text=True, timeout=60)
    (staged / "compile.log").write_text(result.stdout + result.stderr)
    result.check_returncode()
    return obj, {"object_sha256": sha(obj), "implementation_sha256": sha(implementation)}


def check_loader_control(build, output, linker, objdump, commands, kernel_symbols):
    records = {row["source"]: row for row in commands}
    providers = {}
    objects = {}
    for name in (*CONTROL_PROVIDERS, "loadm/loadm_phone", "sec_nvim/nv_base",
                 "sysboot/sysboot_balong"):
        source = f"drivers/hisi/modem/drv/{name}.c"
        row = records[source]
        obj = (build / "objects" / source).with_suffix(".o")
        if row["exit_code"] or sha(obj) != row["object_sha256"]:
            raise SystemExit(f"The modem dependency check needs verified {source}")
        objects[name] = obj
        if name in CONTROL_PROVIDERS:
            installed = ROOT / "work/kernel/source-restored" / source
            providers[source] = {
                "object_sha256": row["object_sha256"],
                "harmony_source_sha256": row["original_sha256"],
                "emui_source_sha256": sha(installed) if installed.is_file() else None,
            }

    gates = {"bsp_shared_mem_ready", "bsp_icc_ready", "nv_private_storage_ready"}
    for caller in ("loadm/loadm_phone", "sec_nvim/nv_base"):
        table = symbols(objects[caller])
        if any(table.get(name) != "SHN_UNDEF" for name in gates):
            raise SystemExit(f"{caller} needs shared DDR, ICC and private NV before startup")
    for caller in ("loadm/loadm_phone", "sec_nvim/nv_base"):
        if symbols(objects[caller]).get("bsp_reset_ready") != "SHN_UNDEF":
            raise SystemExit(f"{caller} must check native reset readiness")
    boot_mode_imports = {"of_find_node_opts_by_path", "of_property_read_string",
                         "argv_split", "argv_free", "kstrtouint"}
    phone = symbols(objects["loadm/loadm_phone"])
    if (any(phone.get(name) != "SHN_UNDEF" for name in boot_mode_imports) or
            "bsp_need_loadmodem" in phone):
        raise SystemExit("The phone loader must read the boot mode without the Huawei cmdline provider")

    stock = ROOT / "work/kernel-boot-test/stock-modules/balong_modem.ko"
    for obj in (stock, objects["sec_nvim/nv_base"]):
        text = subprocess.check_output(
            [str(objdump), "-dr", "--disassemble-symbols=bsp_nvm_kernel_init", str(obj)],
            text=True, timeout=60,
        )
        if "#0xaef, lsl #12" not in text:
            raise SystemExit(f"NV shared info offset differs from the installed 0xaef000 in {obj}")
        if obj != stock:
            if "g_mem_ctrl+0x18" not in text:
                raise SystemExit("ACK NV must load the virtual base from the shared memory provider")
            continue
        # The installed module loads g_mem_ctrl through a literal pool after the function.
        literals = {int(addr, 16) for addr in
                    re.findall(r"ldr\s+x\d+, (0x[0-9a-f]+) <bsp_nvm_kernel_init", text)}
        with stock.open("rb") as stream:
            elf = ELFFile(stream)
            function, = elf.get_section_by_name(".symtab").get_symbol_by_name("bsp_nvm_kernel_init")
            matches = False
            for section in elf.iter_sections():
                if not isinstance(section, RelocationSection) or section["sh_info"] != function["st_shndx"]:
                    continue
                symtab = elf.get_section(section["sh_link"])
                matches = any(reloc["r_offset"] in literals and
                              symtab.get_symbol(reloc["r_info_sym"]).name == "g_mem_ctrl"
                              for reloc in section.iter_relocations())
                if matches:
                    break
            if not matches:
                raise SystemExit("The installed NV initializer must reference the Balong shared-memory control")

    nv = output / "loader-teek-with-nv.o"
    candidate = output / "loader-teek-with-control.o"
    mailbox_owner, mailbox_report = compile_modem_mailbox_owner(output)
    subprocess.run([str(linker), "-r", "-o", str(candidate), str(nv),
                    str(mailbox_owner), str(objects["loadm/loadm_phone"]),
                    str(objects["sysboot/sysboot_balong"]),
                    *(str(objects[name]) for name in CONTROL_PROVIDERS)], check=True, timeout=60)
    before, after = symbols(nv), symbols(candidate)
    phone_calls = {"modem_rfile_init", "modem_nv_init", "modem_dir_init", "bsp_load_modem_images"}
    if any(phone.get(name) != "SHN_UNDEF" or after.get(name, "SHN_UNDEF") == "SHN_UNDEF"
           for name in phone_calls):
        raise SystemExit("The phone startup object must bind the file service, NV and image loader")
    boot_control_calls = {
        "sysboot/sysboot_balong": ("bsp_modem_boot_init", "his_boot_init", "his_modem_init_driver"),
        "onoff/bsp_modem_boot": ("bsp_reset_ready", "bsp_modem_power_off", "bsp_modem_power_on"),
        "onoff/power_on": ("bsp_icc_ready", "bsp_icc_event_register", "bsp_icc_read",
                           "bsp_icc_send", "bsp_drv_power_reboot", "drv_shut_down"),
    }
    for caller, calls in boot_control_calls.items():
        table = symbols(objects[caller])
        if any(table.get(name) != "SHN_UNDEF" or after.get(name, "SHN_UNDEF") == "SHN_UNDEF"
               for name in calls):
            raise SystemExit(f"{caller} must use the linked modem boot control providers")
    for caller in ("onoff/bsp_modem_boot", "onoff/power_on"):
        table = symbols(objects[caller])
        if any(table.get(name) != "SHN_UNDEF" for name in
               ("__platform_driver_probe", "platform_device_unregister")):
            raise SystemExit(f"{caller} must verify device binding and unwind failure")
    required = {"g_mem_ctrl", "bsp_shared_mem_ready", "bsp_icc_ready", "bsp_icc_debug_register",
                "bsp_icc_event_register", "bsp_icc_read", "bsp_icc_send", "bsp_ipc_sem_create",
                "bsp_reset_ready", "bsp_reset_ccore_is_reboot"}
    if any(before.get(name) != "SHN_UNDEF" or after.get(name, "SHN_UNDEF") == "SHN_UNDEF"
           for name in required):
        raise SystemExit("The loader and NV partial link did not resolve the native control providers")
    reset_exports = {"get_scbakdata13", "bsp_reset_ccpu_status_get", "bsp_sysctrl_word_byindex"}
    if any(after.get(name, "SHN_UNDEF") == "SHN_UNDEF" for name in reset_exports):
        raise SystemExit("The control partial link did not bind the reset register and ICC status")
    reset_calls = {"bsp_sync_reset", "mdrv_sync_wait", "bsp_sec_call",
                   "bsp_fiq_ready", "bsp_send_cp_fiq",
                   "lya_modem_mailbox_ready", "lya_modem_mailbox_xfer", "bsp_rfile_reset_cb"}
    reset_symbols = symbols(objects["reset/reset_balong"])
    if any(reset_symbols.get(name) != "SHN_UNDEF" or
           after.get(name, "SHN_UNDEF") == "SHN_UNDEF" for name in reset_calls):
        raise SystemExit("The control partial link did not bind the reset handshake, secure call and FIQ")
    fiq_symbols = symbols(objects["fiq/fiq_smp"])
    if fiq_symbols.get("bsp_shared_mem_ready") != "SHN_UNDEF":
        raise SystemExit("The modem FIQ provider must require shared DDR readiness")
    if (symbols(objects["sysboot/sysboot_balong"]).get("fiq_init") != "SHN_UNDEF" or
            after.get("fiq_init", "SHN_UNDEF") == "SHN_UNDEF"):
        raise SystemExit("The aggregate modem startup must use the bound FIQ initializer")
    pool_calls = {"bsp_mem_ready", "bsp_mem_ccore_reset_cb"}
    if any(reset_symbols.get(name) != "SHN_UNDEF" or
           after.get(name, "SHN_UNDEF") == "SHN_UNDEF" for name in pool_calls):
        raise SystemExit("Reset must use the linked shared DDR pool")
    timer_calls = {
        "sysboot/sysboot_balong": ("bsp_slice_init", "hi_timer_init", "bsp_softtimer_init"),
        "balong_timer/hardtimer_core": ("arm_timer_drviver_init", "bsp_adp_timer_request_irq",
                                        "bsp_adp_timer_publish"),
        "balong_timer/hardtimer_arm": ("bsp_timer_driver_register",),
        "adp/adp_timer": ("bsp_hardtimer_start", "bsp_hardtimer_int_status", "bsp_slice_getcurtime"),
        "balong_timer/softtimer_balong": (
            "bsp_hardtimer_ready", "bsp_hardtimer_config_init", "bsp_hardtimer_free",
            "bsp_get_slice_freq", "bsp_get_hrtimer_freq", "bsp_slice_getcurtime",
            "bsp_slice_getcurtime_hrt", "mdrv_timer_debug_register",
        ),
    }
    for caller, calls in timer_calls.items():
        table = symbols(objects[caller])
        if any(table.get(name) != "SHN_UNDEF" or after.get(name, "SHN_UNDEF") == "SHN_UNDEF"
               for name in calls):
            raise SystemExit(f"{caller} must use the linked modem timer providers")
    timer_resources = {
        "balong_timer/hardtimer_core": (
            "__platform_driver_probe", "devm_ioremap_resource", "of_address_to_resource", "of_irq_get",
        ),
        "adp/adp_timer": ("devm_request_threaded_irq", "__devm_add_action", "enable_irq"),
    }
    for caller, calls in timer_resources.items():
        table = symbols(objects[caller])
        if any(table.get(name) != "SHN_UNDEF" for name in calls):
            raise SystemExit(f"{caller} must use managed resources and synchronous binding")
    softtimer = symbols(objects["balong_timer/softtimer_balong"])
    if any(softtimer.get(call) != "SHN_UNDEF" for call in
           ("kthread_create_on_node", "kthread_stop", "wakeup_source_register",
            "wakeup_source_unregister", "sched_setscheduler")):
        raise SystemExit("Software timers must own worker and wake source startup and cleanup")
    hwadp_calls = {
        "sysboot/sysboot_balong": ("hwadp_init",),
        "hwadp/hwadp_balong": (
            "bsp_sysctrl_addr_phy_byindex", "bsp_hwadp_register_base_addr",
            "bsp_hwadp_register_irq_num", "bsp_hwadp_register_ddr",
        ),
        "hwadp/hwadp_debug": ("mdrv_misc_get_ip_baseaddr", "mdrv_int_get_num"),
    }
    for caller, calls in hwadp_calls.items():
        table = symbols(objects[caller])
        if any(table.get(name) != "SHN_UNDEF" or after.get(name, "SHN_UNDEF") == "SHN_UNDEF"
               for name in calls):
            raise SystemExit(f"{caller} must use the native hardware adapter")
    hwadp = symbols(objects["hwadp/hwadp_core"])
    if (any(name.startswith("bsp_vic_") for name in hwadp) or
            any(hwadp.get(name) != "SHN_UNDEF" for name in
                ("irq_get_irq_data", "request_threaded_irq", "free_irq"))):
        raise SystemExit("The hardware adapter must use Linux IRQ lifetimes")
    pm_calls = {
        "sysboot/sysboot_balong": ("bsp_pm_om_dump_init", "bsp_pm_om_log_init", "modem_log_init"),
        "ipc/ipc_balong": ("pm_om_wakeup_log", "pm_om_wakeup_stat"),
        "icc/icc_debug": ("bsp_pm_log",),
        "pm_om/pm_om": (
            "bsp_shared_mem_ready", "bsp_icc_ready", "bsp_dump_register_field",
            "bsp_ipc_spin_trylock", "pm_om_platform_init", "pm_om_debug_init",
        ),
        "pm_om/pm_om_platform": ("pm_om_ctrl_get", "bsp_modem_log_register", "modem_log_ring_buffer_get"),
        "pm_om/pm_om_debug": ("pm_om_ctrl_get",),
        "pm_om/modem_log_linux": ("bsp_ring_buffer_out", "bsp_ipc_int_connect", "bsp_ipc_int_disconnect"),
    }
    for caller, calls in pm_calls.items():
        table = symbols(objects[caller])
        if any(table.get(name) != "SHN_UNDEF" or after.get(name, "SHN_UNDEF") == "SHN_UNDEF"
               for name in calls):
            raise SystemExit(f"{caller} must use the linked modem power log providers")
    pm_log = symbols(objects["pm_om/pm_om"])
    if (pm_log.get("of_reserved_mem_lookup") != "SHN_UNDEF" or
            pm_log.get("region_intersects") != "SHN_UNDEF" or "bsp_ipc_spin_lock" in pm_log):
        raise SystemExit("The PM log requires reserved memory and bounded IPC semaphore acquisition")
    ordered = ("bsp_slice_init", "hi_timer_init", "bsp_softtimer_init", "bsp_dump_mem_init",
               "bsp_icc_init", "bsp_mem_init", "bsp_reset_init",
               "bsp_modem_boot_init", "his_boot_init", "his_modem_init_driver")
    with objects["sysboot/sysboot_balong"].open("rb") as stream:
        elf = ELFFile(stream)
        callback_order = []
        for section in elf.iter_sections():
            if not isinstance(section, RelocationSection):
                continue
            symtab = elf.get_section(section["sh_link"])
            entries = sorted((reloc["r_offset"], symtab.get_symbol(reloc["r_info_sym"]).name)
                             for reloc in section.iter_relocations())
            names = [name for _, name in entries if name in ordered]
            if names:
                callback_order.extend(names)
    if tuple(callback_order) != ordered:
        raise SystemExit("Aggregate startup must initialize timers, ICC, reset and boot control in order")
    dump_calls = {
        "sysboot/sysboot_balong": ("bsp_dump_mem_init",),
        "icc/icc_debug": ("bsp_dump_register_field", "bsp_dump_register_hook"),
        "reset/reset_balong": ("bsp_dump_register_field",),
    }
    for caller, calls in dump_calls.items():
        table = symbols(objects[caller])
        if any(table.get(name) != "SHN_UNDEF" or after.get(name, "SHN_UNDEF") == "SHN_UNDEF"
               for name in calls):
            raise SystemExit(f"{caller} must use the linked dump map")
    if (before.get("bsp_dump_register_field") != "SHN_UNDEF" or
            after.get("bsp_dump_register_field", "SHN_UNDEF") == "SHN_UNDEF"):
        raise SystemExit("The dump map must resolve the firmware loader and NV import")
    if (before.get("bsp_dump_register_hook") != "SHN_UNDEF" or
            after.get("bsp_dump_register_hook", "SHN_UNDEF") == "SHN_UNDEF"):
        raise SystemExit("The dump registry must resolve the cold-patch hook import")
    dump_hook_calls = {"__srcu_read_lock", "__srcu_read_unlock", "synchronize_srcu"}
    hook_symbols = symbols(objects["dump/mdmap/dump_hook"])
    if any(hook_symbols.get(name) != "SHN_UNDEF" for name in dump_hook_calls):
        raise SystemExit("The dump hook registry must protect callbacks through SRCU")
    stock_callback = subprocess.check_output(
        [str(objdump), "-dr", "--disassemble-symbols=dump_mdmap_callback", str(stock)],
        text=True, timeout=60,
    )
    if not re.search(r"R_AARCH64_CALL26\s+bsp_dump_hook_callback\b", stock_callback):
        raise SystemExit("The installed AP dump callback must invoke the dump hook registry")
    dump_mapping = {"of_reserved_mem_lookup", "region_intersects", "__ioremap_prot"}
    dump_symbols = symbols(objects["dump/mdmap/dump_area"])
    if any(dump_symbols.get(name) != "SHN_UNDEF" for name in dump_mapping):
        raise SystemExit("The dump map must validate its reserved, non-System-RAM window before mapping")
    for name, literals in (
        ("dump_level1_area_init", ("#0x10b00000", "#0x100000")),
        ("dump_alloc_level1_area", ("[x0, #0x114]", "[x0, #0x120]")),
        ("dump_mdmap_filed_init", ("#0xa24", "#0x6464", "#0x4e65")),
    ):
        assembly = subprocess.check_output(
            [str(objdump), "-dr", f"--disassemble-symbols={name}", str(stock)],
            text=True, timeout=60,
        )
        if any(literal not in assembly for literal in literals):
            raise SystemExit(f"The installed {name} differs from the expected LYA dump layout")
    installed_mem = subprocess.check_output(
        [str(objdump), "-dr", "--disassemble-symbols=bsp_mem_init", str(stock)],
        text=True, timeout=60,
    )
    if any(literal not in installed_mem for literal in ("#0x124 ", "#0x180 ", "#0x2c ")):
        raise SystemExit("Installed Balong pool metadata sizes differ from the ACK port")
    sync_symbols = symbols(objects["sync/sync_balong"])
    if sync_symbols.get("bsp_ipc_spin_trylock") != "SHN_UNDEF" or \
            after.get("bsp_ipc_spin_trylock", "SHN_UNDEF") == "SHN_UNDEF":
        raise SystemExit("The reset synchronization provider must use the Balong IPC hardware lock")
    secure_symbols = symbols(objects["sec_call/sec_call"])
    if any(secure_symbols.get(name) != "SHN_UNDEF" or
           after.get(name, "SHN_UNDEF") == "SHN_UNDEF" for name in CLIENT_CALLS):
        raise SystemExit("The reset secure call must use the bound TrustedCore client")
    rfile_ops = {"modem_rfile_init", "rfile_wire_opcode", "rfile_vfs_init", "bsp_rfile_reset_cb"}
    if any(after.get(name, "SHN_UNDEF") == "SHN_UNDEF" for name in rfile_ops):
        raise SystemExit("The current RFILE worker, decoder and reset callback must link together")
    rfile_worker = symbols(objects["rfile/rfile_balong"])
    if any(rfile_worker.get(name) != "SHN_UNDEF" for name in
           ("rfile_wire_opcode", "rfile_vfs_init", "bsp_icc_read", "wakeup_source_register")):
        raise SystemExit("The RFILE worker must use the bound decoder, mounted VFS and ICC provider")
    if symbols(objects["loadm/loadm_phone"]).get("modem_rfile_init") != "SHN_UNDEF":
        raise SystemExit("The phone loader must call the linked RFILE initializer")
    vfs = symbols(objects["rfile/rfile_vfs"])
    vfs_imports = {name for name, section in vfs.items() if section == "SHN_UNDEF"}
    if (not {"dentry_open", "vfs_path_lookup", "kernel_read", "kernel_write",
             "iterate_dir"}.issubset(vfs_imports) or
            any(name.startswith("sys_") or name in {"get_fs", "set_fs"} for name in vfs_imports)):
        raise SystemExit("The RFILE worker needs current VFS operations")
    version_and_hds = {
        "mdrv_ver_init": "adp/adp_version",
        "g_bsp_print_hook": "hds/bsp_hds_ind",
        "bsp_hds_init": "hds/bsp_hds_ind",
        "bsp_hds_service_init": "hds/bsp_hds_service",
        "bsp_hds_log_init": "hds/bsp_hds_log",
    }
    control_imports = {name for name, section in before.items() if section == "SHN_UNDEF"}
    for owner in ("hds/bsp_hds_ind", "hds/bsp_hds_service", "hds/bsp_hds_log",
                  "sysboot/sysboot_balong"):
        control_imports.update(name for name, section in symbols(objects[owner]).items()
                               if section == "SHN_UNDEF")
    if any(name not in control_imports or
           symbols(objects[owner]).get(name, "SHN_UNDEF") == "SHN_UNDEF" or
           after.get(name, "SHN_UNDEF") == "SHN_UNDEF"
           for name, owner in version_and_hds.items()):
        raise SystemExit("The partial link must bind the native version and HDS implementations")
    diagnostic_calls = {
        "hds/bsp_hds_ind": ("bsp_diag_report_drv_log", "mdrv_diag_report_trans"),
        "diag/adp/adp_diag": ("diag_report_drv_log", "diag_report_trans", "SCM_RegDecoderDestProc"),
        "diag/report/diag_report": ("diag_ServicePackData", "diag_transport_ready"),
        "diag/serivce/diag_service": ("diag_transport_ready",),
        "diag/comm/diag_comm": ("bsp_socp_ready", "PPM_InitPhyPort", "PPM_PortSwitchExit",
                               "scm_init", "diag_ServiceInit", "diag_report_init",
                               "msp_ServiceInit"),
        "sysboot/sysboot_balong": ("diag_init", "SCM_SoftDecodeCfgRcvTaskInit"),
    }
    for caller, calls in diagnostic_calls.items():
        table = symbols(objects[caller])
        if any(table.get(name) != "SHN_UNDEF" or after.get(name, "SHN_UNDEF") == "SHN_UNDEF"
               for name in calls):
            raise SystemExit(f"{caller} must call the linked native diagnostic transport")
    diag_init = symbols(objects["diag/comm/diag_comm"])
    if any(diag_init.get(name) != "SHN_UNDEF" for name in
           ("wakeup_source_register", "wakeup_source_unregister")):
        raise SystemExit("Diagnostic startup must use the ACK wakeup source lifecycle")
    for name, owner, downstream in (
        ("bsp_diag_report_drv_log", "diag/adp/adp_diag", "diag_report_drv_log"),
        ("mdrv_diag_report_trans", "diag/adp/adp_diag", "diag_report_trans"),
        ("diag_ServicePackData", "diag/serivce/diag_service", "diag_SrvcPackIndSend"),
    ):
        for obj in (stock, objects[owner]):
            assembly = subprocess.check_output(
                [str(objdump), "-dr", f"--disassemble-symbols={name}", str(obj)],
                text=True, timeout=60,
            )
            if not re.search(rf"R_AARCH64_(?:CALL|JUMP)26\s+{downstream}\b", assembly):
                raise SystemExit(f"{name} in {obj} must call {downstream}")
    socp_calls = {
        "sysboot/sysboot_balong": ("socp_init", "socp_debug_init", "deflate_init",
                                  "deflate_dev_init", "diag_ring_buffer_init"),
        "diag/scm/scm_common": ("modem_socp_pdev",),
        "diag/serivce/diag_service": ("mdrv_socp_get_write_buff", "mdrv_socp_write_done"),
        "adp/adp_socp": ("bsp_socp_get_write_buff", "bsp_socp_write_done"),
        "socp/socp_balong": ("bsp_socp_ind_delay_init",),
        "socp/socp_debug": ("bsp_socp_ready",),
        "socp/deflate": ("bsp_socp_ready",),
    }
    for caller, calls in socp_calls.items():
        table = symbols(objects[caller])
        if any(table.get(name) != "SHN_UNDEF" or after.get(name, "SHN_UNDEF") == "SHN_UNDEF"
               for name in calls):
            raise SystemExit(f"{caller} must call the linked SOCP provider")
    socp_object = symbols(objects["socp/socp_balong"])
    if any(socp_object.get(name) != "SHN_UNDEF" for name in
           ("__platform_driver_register", "devm_clk_get_enabled", "devm_ioremap_resource",
            "dma_set_coherent_mask", "devm_request_threaded_irq", "enable_irq", "kthread_stop")):
        raise SystemExit("SOCP needs managed hardware resources and worker failure cleanup")
    logbuf = symbols(objects["socp/socp_ind_delay"])
    logbuf_imports = {name for name, section in logbuf.items() if section == "SHN_UNDEF"}
    logbuf_dma_calls = {"dmam_alloc_attrs", "of_reserved_mem_device_init_by_idx",
                       "of_reserved_mem_device_release", "bsp_socp_set_timeout"}
    old_logbuf_calls = {"bsp_socp_get_logbuffer_addr", "bsp_socp_get_logbuffer_size",
                       "bsp_socp_get_logbuffer_time", "bsp_socp_get_logbuffer_logcfg",
                       "bsp_socp_get_mem_reserve_stru", "vmap"}
    if not logbuf_dma_calls.issubset(logbuf_imports) or old_logbuf_calls & logbuf_imports:
        raise SystemExit("SOCP must allocate its log buffer through the DMA device")
    port_calls = {
        "diag/ppm/OmCommonPpm": ("bsp_icc_ready", "PPM_PortSwtichInit",
                                 "PPM_PortSwitchExit", "PPM_UsbPortInit", "PPM_VComPortInit"),
        "diag/ppm/OmUsbPpm": ("mdrv_usb_reg_enablecb", "mdrv_usb_reg_disablecb"),
        "diag/ppm/OmPortSwitch": ("CPM_PhySendReady", "bsp_icc_event_register",
                                  "bsp_icc_event_unregister"),
    }
    for caller, calls in port_calls.items():
        table = symbols(objects[caller])
        if any(table.get(name) != "SHN_UNDEF" or after.get(name, "SHN_UNDEF") == "SHN_UNDEF"
               for name in calls):
            raise SystemExit(f"{caller} must use the linked port and ICC providers")
    enabled_port_objects = {}
    for name, required_imports in (
        ("OmCommonPpm", ("PPM_UsbPortInit", "PPM_VComPortInit")),
        ("OmUsbPpm", ("mdrv_usb_reg_enablecb", "mdrv_usb_reg_disablecb")),
        ("OmVcomPpm", ("diag_vcom_register_ops", "diag_vcom_report_om_data")),
    ):
        row = records[f"drivers/hisi/modem/drv/diag/ppm/{name}.c"]
        obj = output / f"{name}-with-backends.o"
        argv = row["argv"].copy()
        argv[argv.index("-o") + 1] = str(obj)
        argv[1:1] = ["-DCONFIG_DIAG_NETLINK=1"]
        subprocess.run(argv, cwd=ROOT / "work/lya-wifi-private-build", check=True, timeout=60)
        table = symbols(obj)
        if any(table.get(symbol) != "SHN_UNDEF" for symbol in required_imports):
            raise SystemExit(f"{name} must call native diagnostic backends when enabled")
        enabled_port_objects[name] = {"sha256": sha(obj), "imports": list(required_imports)}
    udi_calls = {
        "sysboot/sysboot_balong": ("bsp_udi_init",),
        "diag/ppm/OmCommonPpm": ("mdrv_udi_open", "mdrv_udi_close", "mdrv_udi_ioctl"),
        "udi/udi_balong": ("g_udiInitFuncTable",),
    }
    for caller, calls in udi_calls.items():
        table = symbols(objects[caller])
        if any(table.get(name) != "SHN_UNDEF" or after.get(name, "SHN_UNDEF") == "SHN_UNDEF"
               for name in calls):
            raise SystemExit(f"{caller} must use the linked UDI provider")
    acm_ops = tuple(f"bsp_acm_{name}" for name in ("open", "close", "read", "write", "ioctl"))
    acm_callbacks = ("BSP_USB_RegUdiEnableCB", "BSP_USB_RegUdiDisableCB")
    if (set(acm_ops) | set(acm_callbacks)) & after.keys():
        raise SystemExit("The unified configuration must omit unprovided ACM symbols")
    enabled_acm = {}
    for name, required_imports in (
        ("udi/adp_udi", (*acm_ops, "bsp_udi_set_open_private")),
        ("adp/adp_usb", acm_callbacks),
    ):
        row = records[f"drivers/hisi/modem/drv/{name}.c"]
        obj = output / f"{Path(name).name}-with-acm.o"
        argv = row["argv"].copy()
        argv[argv.index("-o") + 1] = str(obj)
        argv.insert(1, "-DCONFIG_BALONG_USB_ACM_BACKEND=1")
        subprocess.run(argv, cwd=ROOT / "work/lya-wifi-private-build", check=True, timeout=60)
        table = symbols(obj)
        if any(table.get(symbol) != "SHN_UNDEF" for symbol in required_imports):
            raise SystemExit(f"{name} must call the native ACM provider when enabled")
        enabled_acm[name] = {"sha256": sha(obj), "imports": list(required_imports)}
    imports = {symbol for symbol, section in after.items() if section == "SHN_UNDEF"}
    return {
        "providers": providers,
        "resolved_loader_nv_imports": sorted(required),
        "startup_readiness_imports": sorted(gates | {"bsp_reset_ready"}),
        "phone_boot_mode_imports": sorted(boot_mode_imports),
        "phone_startup_calls": sorted(phone_calls),
        "resolved_boot_control_calls": boot_control_calls,
        "resolved_modem_timer_calls": timer_calls,
        "modem_timer_resource_imports": timer_resources,
        "reset_control_definitions": sorted(reset_exports),
        "resolved_reset_imports": sorted(reset_calls | pool_calls),
        "resolved_rfile_calls": sorted(rfile_ops),
        "resolved_dump_map_calls": dump_calls,
        "dump_hook_lifetime_imports": sorted(dump_hook_calls),
        "dump_map_reservation_imports": sorted(dump_mapping),
        "resolved_version_and_hds_calls": version_and_hds,
        "resolved_diagnostic_calls": diagnostic_calls,
        "resolved_socp_calls": socp_calls,
        "socp_log_buffer_dma_imports": sorted(logbuf_dma_calls),
        "resolved_diagnostic_port_calls": port_calls,
        "diagnostic_objects_with_backend_flags": enabled_port_objects,
        "resolved_udi_calls": udi_calls,
        "diagnostic_objects_with_acm_provider": enabled_acm,
        "modem_mailbox_owner": mailbox_report,
        "aggregate_fiq_initializer": "fiq_init",
        "shared_memory_pool": {
            "aggregate_callback_order": callback_order,
            "installed_sizes": {"management_area": 0x180, "pool_record": 0x124,
                                "allocation_size_table": 0x2c},
        },
        "stock_balong_module_sha256": sha(stock),
        "shared_nv_info_offset": "0xaef000",
        "combined_object_sha256": sha(candidate),
        "imports_without_global_symbol": sorted(imports - kernel_symbols),
    }


def check_packet_link(build, output, linker, commands, kernel_symbols):
    modem = Path("drivers/hisi/modem")
    groups = {
        "oam/gu/acore/osa/": 2,
        "oam/gu/comm/osa/": 12,
        "drv/n_ipf/": 6,
        "drv/n_psam/": 4,
        "tafnew/acore/appvcom/src/": 1,
        "tafnew/acore/rnic/driver/": 5,
        "tafnew/acore/rnic/manager/src/": 7,
        "tafnew/acore/ads/src/": 8,
        "tafnew/acore/dms/src/": 5,
    }
    required = {
        "ps/comm/comm/acore/IMM/Src/IMMmemZC",
        "drv/adp/adp_reset", "drv/adp/adp_om", "drv/adp/adp_print", "drv/adp/adp_pm_om",
        "oam/lt/acore/diag/diag_api", "tafnew/common/lib/src/hi_list",
        "oam/lt/acore/diag/diag_acore_common", "oam/lt/acore/diag/diag_msgbbp",
        "drv/adp/adp_nvim", "drv/adp/adp_icc",
        "drv/sim_hotplug/hisi_sim_hotplug_spmi",
        "drv/ocp/pmic_ocp",
        "drv/ocp/pmic_dcxo",
        "drv/efuse/efuse_balong_agent", "drv/efuse/efuse_balong_ioctl",
        "ims/src/act/act_acore",
        "tafnew/acore/at/src/AtInit", "tafnew/acore/at/src/AtCmdMsgProc",
        "tafnew/acore/at/src/AtCmdPacketProc", "tafnew/acore/at/src/AtCmdSimProc",
        "tafnew/acore/at/src/ATCmdProc", "tafnew/acore/at/src/AtCtx",
        "tafnew/acore/at/src/AtInputProc", "tafnew/acore/at/src/AtOutputProc",
        "tafnew/acore/at/src/AtParseCore", "tafnew/acore/at/src/AtParseBasicCmd",
        "tafnew/acore/at/src/AtParseDCmd", "tafnew/acore/at/src/AtParsePara",
        "tafnew/acore/at/src/AtDataProc", "tafnew/acore/at/src/AtEventReport",
        "tafnew/acore/at/src/AtBasicCmd", "tafnew/acore/at/src/AtCheckFunc",
        "tafnew/acore/at/src/AtCombinecmd", "tafnew/acore/at/src/AtExtendPrivateCmd",
        "tafnew/acore/at/src/AtQueryParaCmd", "tafnew/acore/at/src/ATSndMsg",
        "tafnew/acore/at/src/AtExtendCmd", "tafnew/acore/at/src/AtSetParaCmd",
        "tafnew/acore/at/src/at_lte_common",
        "tafnew/acore/at/src/AtCmdSupsProc", "tafnew/acore/at/src/AtCmdMiscProc",
        "tafnew/acore/at/src/AtCmdImsProc",
        "tafnew/acore/tafagent/src/TafAgent", "tafnew/acore/tafagent/src/TafAgentCtx",
        "tafnew/acore/bastet/src/BastetComm", "tafnew/acore/bastet/src/BastetInit",
        "tafnew/acore/tafapi/src/Taf_Tafm_AppRemote",
        "tafnew/common/lib/src/TafApsApi", "tafnew/common/lib/src/TafDsmApi",
        "oam/gu/acore/cbtcpm/CbtCpm", "oam/gu/acore/si/PcscProc",
        "oam/gu/comm/si/pihapi", "oam/gu/comm/si/pbapi_phone", "oam/gu/comm/si/stkapi",
        "ps/comm/comm/common/FLOWCTRL/Src/Fc", "ps/comm/comm/acore/FLOWCTRL/Src/FcACore",
        "ps/comm/comm/common/IP/Src/TtfIpComm",
        "ps/comm/comm/acore/NDIS/Src/PsNdis", "ps/comm/comm/acore/NDIS/Src/Ipv4DhcpServer",
        "ps/comm/comm/common/ND/IPCOMM/Src/IpComm", "ps/comm/comm/acore/ND/NDSERVER/Src/IpNdServer",
        "ps/comm/comm/acore/PPP/Src/ppp_atcmd", "ps/comm/comm/acore/PPP/Src/ppp_input",
        "ps/comm/comm/acore/PPP/Src/ppp_init", "ps/comm/comm/acore/PPP/Src/ppp_public",
        "ps/comm/comm/acore/PPP/Src/hdlc_software", "ps/comm/comm/common/PPP/Src/ppp_rand",
        "tafnew/common/lib/src/TafStdlib", "ps/comm/comm/common/LINK/Src/TTFUtil",
    }
    objects = {}
    for row in commands:
        source = Path(os.path.normpath(row["source"]))
        if not source.is_relative_to(modem):
            continue
        source = source.relative_to(modem).with_suffix("")
        name = source.as_posix()
        if name not in required and not name.startswith(tuple(groups)):
            continue
        obj = (build / "objects" / modem / source).with_suffix(".o")
        if name in objects or row["exit_code"] or sha(obj) != row["object_sha256"]:
            raise SystemExit(f"The packet link needs one verified object for {source}")
        objects[name] = obj
    if not required.issubset(objects) or any(
        sum(name.startswith(prefix) for name in objects) != count
        for prefix, count in groups.items()
    ):
        raise SystemExit("The packet link inputs differ from the captured LYA build selection")

    base = output / "loader-teek-with-control.o"
    linked = output / "loader-teek-with-packet.o"
    subprocess.run([str(linker), "-r", "-o", str(linked), str(base),
                    *(str(path) for path in objects.values())], check=True, timeout=60)
    before = symbols(base)
    after = symbols(linked)
    requirements = {
        "startup": ("VOS_ModuleInit", "APP_VCOM_Init", "NM_CTRL_Init", "rnic_init",
                    "ADS_PlatDevInit", "ipf_pltfm_driver_init", "psam_pltfm_driver_init",
                    "bastet_modem_driver_init", "hisi_sim_hotplug_init", "act_cdev_init",
                    "pmic_modem_ocp_init", "pmic_dcxo_init", "bsp_efuse_agent_init",
                    "DMS_InitModemStatusFile", "DMS_InitGetSliceFile", "DMS_InitPorCfgFile", "DMS_NLK_Init"),
        "tafnew/acore/rnic/manager/src/RnicIfaceCfg": ("rnic_set_ps_iface_up", "rnic_set_ps_iface_down", "V_SendMsg"),
        "tafnew/acore/ads/src/AdsInit": ("mdrv_ipf_register_ops", "mdrv_sysboot_register_reset_notify", "RNIC_PidInit"),
        "tafnew/acore/ads/src/AdsDownLink": ("mdrv_ipf_get_dlrd", "mdrv_ipf_config_dlad", "VOS_SmP"),
        "tafnew/acore/ads/src/AdsUpLink": ("IMM_ZcStaticAlloc_Debug", "mdrv_ipf_config_ulbd", "V_SendMsg"),
        "tafnew/acore/dms/src/dms_core": (
            "VOS_RegisterPIDInfo", "VOS_RegisterTaskPrio", "DMS_NcmOpen",
            "mdrv_timer_get_accuracy_timestamp", "At_PidInit", "At_MsgProc",
            "mdrv_nv_readex", "TAF_STD_MemSet_s",
        ),
        "tafnew/acore/at/src/AtInit": (
            "mdrv_nv_readex", "TAF_STD_MemCpy_s", "AT_GetClientConfig",
            "AT_InitCtx", "AT_AppComEst", "At_ParseInit", "At_RegisterTLCmdTable",
        ),
        "tafnew/acore/at/src/AtCmdMsgProc": (
            "mdrv_nv_readex", "TAF_STD_MemSet_s", "VOS_GetSlice",
            "At_CmdMsgDistr", "At_FormatResultData", "At_PppReleaseIndProc",
        ),
        "tafnew/acore/at/src/AtCmdPacketProc": (
            "AT_GetModemPsCtxAddrFromClientId", "AT_CheckAppUser", "V_SendMsg",
            "AT_PS_GetCallEntity", "TAF_PS_Get_DataSwitchStatus", "TAF_PS_Get_DataRoamSwitchStatus",
        ),
        "tafnew/acore/at/src/AtCmdSimProc": (
            "AT_GetModemIdFromClient", "At_sprintf",
            "SI_PIH_CardSessionQuery", "SI_PIH_CCimiSetReq",
        ),
        "tafnew/acore/at/src/AtExtendCmd": ("AT_SetCgdcontPara", "AT_SetCgactPara"),
        "tafnew/acore/at/src/AtExtendPrivateCmd": ("AT_SetCgdnsPara",),
        "tafnew/acore/at/src/AtSetParaCmd": (
            "TAF_PS_SetPrimPdpContextInfo", "TAF_PS_SetPdpContextState", "TAF_PS_SetPdpDnsInfo",
            "mdrv_efuse_get_dieid",
        ),
        "tafnew/acore/bastet/src/BastetComm": ("RNIC_BST_GetModemInfo", "BASTET_CommRegRecvCallBack"),
        "tafnew/acore/at/src/AtDataProc": (
            "TAF_PS_CallOrig", "TAF_PS_CallEnd", "TAF_AGENT_FindCidForDial",
            "FC_ChannelMapCreate", "FC_ChannelMapDelete", "PPP_RcvAtCtrlOperEvent",
        ),
        "ps/comm/comm/acore/PPP/Src/ppp_input": (
            "PPP_HDLC_SOFT_ProcData", "AT_SendZcDataToModem",
        ),
        "ps/comm/comm/acore/PPP/Src/ppp_init": (
            "At_RcvPppReleaseInd", "PPP_DataQInit", "PPP_HDLC_UpdateCfg",
        ),
        "ps/comm/comm/acore/NDIS/Src/PsNdis": (
            "IPV4_DHCP_ProcDhcpPkt", "APP_NdServer_Pid_InitFunc", "NdSer_DhcpV6PktProc",
        ),
        "tafnew/acore/at/src/AtInputProc": ("DMS_WriteData", "At_SendData", "PPP_PullPacketEvent"),
        "tafnew/acore/at/src/AtOutputProc": ("DMS_WriteData", "AT_ParseCmdOver"),
        "tafnew/acore/at/src/AtParseCore": (
            "At_CheckUsimStatus", "At_SendCmdMsg", "atParseBasicCmd", "ParseDCmdPreProc", "atParsePara",
        ),
        "drv/adp/adp_nvim": ("bsp_nvm_dcread", "bsp_nvm_dcreadpart", "nv_readEx_factory"),
        "drv/adp/adp_icc": ("bsp_icc_event_register", "bsp_icc_read", "bsp_icc_send"),
        "drv/sim_hotplug/hisi_sim_hotplug_spmi": ("bsp_icc_ready", "bsp_icc_send"),
        "drv/ocp/pmic_ocp": ("bsp_icc_ready", "bsp_icc_send"),
        "drv/ocp/pmic_dcxo": ("nv_private_dcxo_read", "bsp_nvm_dcread"),
        "drv/efuse/efuse_balong_agent": ("bsp_icc_event_register", "bsp_icc_read", "bsp_icc_send"),
        "drv/efuse/efuse_balong_ioctl": ("nv_private_efuse_read",),
        "ims/src/act/act_acore": ("bsp_icc_ready", "bsp_icc_event_register",
                                 "bsp_icc_event_unregister", "bsp_icc_read", "bsp_icc_send"),
        "tafnew/acore/dms/src/dms_ndis": ("mdrv_udi_open", "mdrv_udi_ioctl"),
        "oam/lt/acore/diag/diag_acore_common": ("diag_BbpMsgInit", "g_stBbpTransHead"),
        "oam/lt/acore/diag/diag_msgbbp": ("V_AllocMsg", "V_SendMsg"),
        "drv/adp/adp_reset": ("bsp_reset_cb_func_register",),
        "oam/gu/comm/osa/vos_main": ("mdrv_print", "mdrv_om_register_field", "mdrv_om_system_error"),
    }
    for caller, calls in requirements.items():
        table = before if caller == "startup" else symbols(objects[caller])
        if any(table.get(name) != "SHN_UNDEF" or after.get(name, "SHN_UNDEF") == "SHN_UNDEF"
               for name in calls):
            raise SystemExit(f"Unbound modem packet path from {caller}")

    bbp = symbols(objects["oam/lt/acore/diag/diag_msgbbp"])
    if (any(bbp.get(name) != "SHN_UNDEF" for name in
            ("of_reserved_mem_lookup", "region_intersects", "kstrtouint")) or
            {"hisi_nve_direct_access", "atfd_hisi_service_access_register_smc"} & bbp.keys()):
        raise SystemExit("Unified BBP sampling must validate its reservation and omit absent providers")

    sim = symbols(objects["drv/sim_hotplug/hisi_sim_hotplug_spmi"])
    if any(sim.get(name) != "SHN_UNDEF" for name in
           ("devm_lya_pmic_sim_request_irq", "spmi_ext_register_readl", "spmi_ext_register_writel")):
        raise SystemExit("LYA SIM hot-plug must use the shared PMIC IRQ and the SPMI device")
    ocp = symbols(objects["drv/ocp/pmic_ocp"])
    if ocp.get("devm_lya_pmic_modem_ocp_request") != "SHN_UNDEF":
        raise SystemExit("Modem overcurrent notification must use the shared LYA PMIC owner")
    dcxo = symbols(objects["drv/ocp/pmic_dcxo"])
    if {"pmu_dcxo_get", "pmu_dcxo_set", "hisi_nve_direct_access"} & dcxo.keys():
        raise SystemExit("Modem DCXO must preserve the factory NVE calibration")
    efuse = (symbols(objects["drv/efuse/efuse_balong_agent"]).keys() |
             symbols(objects["drv/efuse/efuse_balong_ioctl"]).keys())
    if {"get_efuse_chipid_value", "get_efuse_dieid_value", "set_efuse_kce_value",
        "bsp_efuse_write", "bsp_efuse_sec_write"} & efuse:
        raise SystemExit("LYA modem eFuse must use read-only IDs and refuse programming")
    vos = symbols(objects["oam/gu/comm/osa/v_msg"])
    if {"DRV_MAILBOX_READMAILDATA", "DRV_MAILBOX_REGISTERRECVFUNC", "DRV_MAILBOX_SENDMAIL"} & vos.keys():
        raise SystemExit("VOS must leave the unconfigured voice DSP mailbox inactive")

    return {
        "combined_object_sha256": sha(linked),
        "object_count": len(objects),
        "resolved_calls": requirements,
        "imports_without_global_symbol": sorted(
            name for name, location in after.items()
            if location == "SHN_UNDEF" and name not in kernel_symbols
        ),
    }


def check_modem_aggregate(build, output, linker, commands, loader_source, kernel_symbols):
    modem = Path("drivers/hisi/modem")
    objects = {}
    failed = []
    for row in commands:
        source = Path(os.path.normpath(row["source"]))
        if not source.is_relative_to(modem):
            continue
        if row["exit_code"]:
            failed.append(source.as_posix())
            continue
        obj = (build / "objects" / source).with_suffix(".o")
        if source in objects or sha(obj) != row["object_sha256"]:
            raise SystemExit(f"The aggregate link needs one verified object for {source}")
        objects[source] = obj

    # The checked TrustedCore and CFC aggregate already includes the same loader.
    objects.pop(Path(loader_source))
    base = output / "loader-teek-with-cfc-rules.o"
    candidate = output / "modem-selected-aggregate.o"
    subprocess.run([str(linker), "-r", "-o", str(candidate), str(base),
                    *(str(obj) for obj in objects.values())], check=True, timeout=60)
    with candidate.open("rb") as stream:
        elf = ELFFile(stream)
        imports = {
            symbol.name for symbol in elf.get_section_by_name(".symtab").iter_symbols()
            if symbol["st_shndx"] == "SHN_UNDEF" and symbol["st_info"]["bind"] == "STB_GLOBAL"
        }
    return {
        "combined_object_sha256": sha(candidate),
        "compiled_modem_objects": len(objects) + 1,
        "modem_sources_failed_to_compile": sorted(failed),
        "strong_imports_with_unified_kernel_global_symbol": len(imports & kernel_symbols),
        "strong_imports_without_unified_kernel_global_symbol": sorted(imports - kernel_symbols),
    }


def check_cfc_markers(output, linker, objdump, combined):
    rules_report = json.loads((ROOT / "reports/kernel-ack-trustedcore-rules.json").read_text())
    rules_path = rules_report["relocatable_object"]
    rules = ROOT / rules_path
    if sha(rules) != rules_report["inputs"][rules_path]:
        raise SystemExit("The CFC rules object must match the pinned DFA")
    for owner, names in CFC_MARKERS.items():
        with (output / f"{owner}.o").open("rb") as stream:
            elf = ELFFile(stream)
            table = elf.get_section_by_name(".symtab")
            for name in names:
                marker, = table.get_symbol_by_name(name)
                if elf.get_section(marker["st_shndx"]).name != ".cfc.entries.text":
                    raise SystemExit(f"{name} must be in the owner's CFC audit section")
        if symbols(output / f"{owner}.o").get("lya_tc_cfc_record") != "SHN_UNDEF":
            raise SystemExit(f"{owner} must record its real entry through the CFC provider")
    provider = output / "lya-trustedcore-cfc.o"
    assembly = subprocess.check_output([str(objdump), "-dr", str(provider)], text=True, timeout=60)
    if not all(re.search(pattern, assembly) for pattern in
               (r"mrs\s+\w+,\s*CONTEXTIDR_EL1", r"msr\s+CONTEXTIDR_EL1,", r"\bldar\b",
                r"R_AARCH64_CALL26\s+lya_tc_cfc_sequence_run")):
        raise SystemExit("The CFC provider must record under the live sequence and ARM64 context ID")

    candidate = output / "loader-teek-with-cfc-rules.o"
    subprocess.run([str(linker), "-r", "-o", str(candidate), str(combined), str(rules)],
                   check=True, timeout=60)
    table = symbols(candidate)
    events = set(rules_report["unresolved_actual_client_markers"])
    resolved = {name for name in events if table.get(name, "SHN_UNDEF") != "SHN_UNDEF"}
    if (resolved != events or resolved != {name for names in CFC_MARKERS.values() for name in names} or
            any(table.get(name, "SHN_UNDEF") == "SHN_UNDEF" for name in
                ("lya_tc_cfc_record", "lya_tc_cfc_sequence_run", "lya_tc_cfc_bind_bootstrap"))):
        raise SystemExit("The partial link did not bind the expected CFC provider and markers")
    with candidate.open("rb") as stream:
        elf = ELFFile(stream)
        rules_relocations = elf.get_section_by_name(".rela.cfc.auditrules")
        symbol_table = elf.get_section(rules_relocations["sh_link"])
        relocated_events = set()
        for relocation in rules_relocations.iter_relocations():
            marker = symbol_table.get_symbol(relocation["r_info_sym"])
            if elf.get_section(marker["st_shndx"]).name != ".cfc.entries.text":
                raise SystemExit("CFC rule event points outside the compiled audit markers")
            relocated_events.add(marker.name)
        if relocated_events != events or rules_relocations.num_relocations() != len(events):
            raise SystemExit("The rules must reference each installed event exactly once")
    return {"resolved_client_markers": sorted(resolved),
            "remaining_client_markers": sorted(events - resolved), "rules_sha256": sha(rules)}


def check_host_fixture(compiler, source, output, name, fixture, bodies, expected):
    text = source.read_text(errors="surrogateescape")
    (output / f"{name}.inc").write_text("".join(function(text, body) for body in bodies),
                                       errors="surrogateescape")
    binary = output / name
    subprocess.run([compiler, "-std=c11", "-Wall", "-Wextra", "-Werror",
                    "-Wno-unused-parameter", "-fsanitize=address,undefined", "-I", str(output),
                    "-I", str(REFERENCE_WIRE_HEADER.parent),
                    str(fixture), "-o", str(binary)], check=True, timeout=60)
    result = subprocess.run([str(binary)], capture_output=True, text=True, timeout=30,
                            env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0"))
    if result.returncode or result.stdout.strip() != expected or result.stderr:
        raise SystemExit(f"The TrustedCore host check failed for {name}\n{result.stdout}{result.stderr}")
    return {"result": result.stdout.strip(), "fixture_sha256": sha(fixture)}


def check_mailbox_exchange(compiler, source, output):
    fixture_dir = ROOT / "scripts/tests"
    test = fixture_dir / "ack-trustedcore-exchange-test.c"
    auth_source = (source / "auth/security_auth_enhance.c").read_text()
    auth_header = (source / "teek_ns_client.h").read_text()
    session_codec = output / "installed-session-codec.inc"
    session_codec.write_text("\n".join([
        *(structure(auth_header, rf"(struct {name} \{{.*?\n\}};)")
          for name in ("encryption_head", "session_crypto_info", "session_secure_info")),
        function(auth_source, "static void set_encryption_head("),
        function(auth_source, "static int generate_encrypted_session_secure_params("),
    ]))
    shims = ROOT / "work/kernel-ack-6.18/tee-port/dispatch-tests/include"
    wait_shims = ROOT / "work/kernel-ack-6.18/tee-port/wait-tests/include"
    shadow_shims = ROOT / "work/kernel-ack-6.18/tee-port/shadow-tests/include"
    for suite, headers in (("dispatch", shims), ("wait", wait_shims), ("shadow", shadow_shims)):
        reference = ROOT / f"reports/kernel-ack-trustedcore-{suite}-tests.json"
        for name, digest in json.loads(reference.read_text())["inputs"].items():
            path = ROOT / name
            if path.is_relative_to(headers) and (not path.exists() or sha(path) != digest):
                raise SystemExit(f"Refresh the {suite} host headers with verify_ack_trustedcore_{suite}.py")
    include = output / "exchange-host-include"
    (include / "linux/sched").mkdir(parents=True)
    (include / "asm").mkdir()
    (include / "asm/barrier.h").write_text(
        "#include_next <asm/barrier.h>\n"
        "#define smp_load_acquire(p) __atomic_load_n((p), __ATOMIC_ACQUIRE)\n"
        "#define smp_store_release(p, v) __atomic_store_n((p), (v), __ATOMIC_RELEASE)\n"
        "#define dma_wmb() model_barrier(10)\n#define dma_rmb() model_barrier(11)\n")
    (include / "asm/cacheflush.h").write_text(
        "void dcache_clean_poc(unsigned long, unsigned long);\n")
    (include / "linux/atomic.h").write_text(
        '#include_next <linux/atomic.h>\n'
        + (wait_shims / "linux/atomic.h").read_text())
    (include / "linux/mutex.h").write_text(
        "#include_next <linux/mutex.h>\n#define DEFINE_MUTEX(name) struct mutex name = {0}\n")
    (include / "linux/jiffies.h").write_text(
        "#pragma once\n#include_next <linux/jiffies.h>\n#define jiffies 0UL\n"
        "#define jiffies_to_msecs(value) (value)\n"
        "#define time_before(a, b) ((long)((a) - (b)) < 0)\n"
        "#define time_after_eq(a, b) (!time_before(a, b))\n")
    (include / "linux/minmax.h").write_text(
        "static inline unsigned int min(unsigned int a, unsigned int b) { return a < b ? a : b; }\n")
    (include / "linux/string.h").write_text(
        "#include_next <linux/string.h>\nvoid memzero_explicit(void *, size_t);\n")
    (include / "linux/types.h").write_text(
        "#include_next <linux/types.h>\n#include <sys/types.h>\n")
    (include / "linux/printk.h").write_text(
        "#include <stdio.h>\n"
        "#define pr_err(...) do { if (0) fprintf(stderr, __VA_ARGS__); } while (0)\n"
        "#define pr_info_ratelimited(...) do { if (0) fprintf(stderr, __VA_ARGS__); } while (0)\n"
        "#define pr_err_ratelimited(...) do { if (0) fprintf(stderr, __VA_ARGS__); } while (0)\n")
    (include / "linux/kthread.h").write_text(
        (shadow_shims / "linux/kthread.h").read_text().replace(
            "struct task_struct { int (*fn)(void *);void *arg;int pid;bool bound,runnable; };",
            "#include <linux/sched.h>"))
    (include / "linux/sched.h").write_text(
        "#pragma once\n#include <limits.h>\n#include <sys/types.h>\n"
        "#define MAX_SCHEDULE_TIMEOUT LONG_MAX\n"
        "struct task_struct { int pid; unsigned int refs; int (*fn)(void *); void *arg; void *mm; };\n"
        "extern struct task_struct model_current;\n#define current (&model_current)\n"
        "static inline int task_pid_nr(struct task_struct *task) { return task->pid; }\n"
        "int wake_up_process(struct task_struct *); void cond_resched(void);\n")
    (include / "linux/sched/task.h").write_text(
        "#include <linux/sched.h>\n"
        "static inline void get_task_struct(struct task_struct *task) { task->refs++; }\n"
        "static inline void put_task_struct(struct task_struct *task) { task->refs--; }\n")
    binary = output / "mailbox-exchange"
    subprocess.run([compiler, "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-pthread",
                    "-fsanitize=address,undefined", "-I", str(include),
                    "-I", str(fixture_dir / "trustedcore-include"), "-I", str(shims),
                    "-I", str(wait_shims), "-I", str(shadow_shims), "-I", str(output),
                    "-I", str(REFERENCE_WIRE_HEADER.parent), str(test),
                    *(str(path) for path in NATIVE_SOURCES if path.stem != "lya-trustedcore-crypto-native"),
                    "-lcrypto", "-o", str(binary)], check=True, timeout=60)
    run = subprocess.run([str(binary)], capture_output=True, text=True, timeout=30,
                         env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0"))
    if run.returncode or run.stdout.strip() != "TRUSTEDCORE_MAILBOX_EXCHANGE_AND_NOTIFICATION_ROUTING_VERIFIED" or run.stderr:
        raise SystemExit("The TrustedCore exchange host check failed\n" + run.stdout + run.stderr)
    return {"result": run.stdout.strip(), "fixture_sha256": sha(test),
            "session_codec_sha256": sha(session_codec),
            "dispatcher_fixture_sha256": sha(fixture_dir / "ack-trustedcore-dispatch-test.c")}


def compare_firmware_abi(base, cwd, src, out):
    cmd_fields = ("cmd_id", "operation_phys", "err_origin", "event_nr", "uid",
                  "token_phys", "started")
    ring_fields = ("in", "last_out", "out")
    operation_fields = ("param_types", "params", "buffer_h_addr", "reserved")

    def layout(command, queue):
        return ",\n".join((
            f"sizeof({command})", f"sizeof({queue})",
            f"sizeof((({queue} *)0)->in) / sizeof({command})",
            *(f"__builtin_offsetof({command}, {member})" for member in cmd_fields),
            *(f"__builtin_offsetof({queue}, {member})" for member in ring_fields),
        ))

    def operation_layout(name, fields):
        return ",\n".join((f"sizeof({name})",
                           *(f"__builtin_offsetof({name}, {member})" for member in fields)))

    source = out / "trustedcore-firmware-layout.c"
    source.write_text(
        '#include "smc_smp.h"\n#include "lya-trustedcore-mailbox.h"\n'
        "const unsigned long long candidate[] = {\n"
        + layout("struct tc_ns_smc_cmd", "struct tc_ns_smc_queue")
        + "\n};\nconst unsigned long long installed_reference[] = {\n"
        + layout("struct lya_tc_command", "struct lya_tc_queue")
        + "\n};\nconst unsigned long long candidate_operation[] = {\n"
        + operation_layout("struct tc_ns_operation",
                           ("paramtypes", "params", "buffer_h_addr", "reserved"))
        + "\n};\nconst unsigned long long reference_operation[] = {\n"
        + operation_layout("struct lya_tc_operation",
                           ("param_types", "params", "buffer_h_addr", "sharemem")) + "\n};\n"
    )
    obj = source.with_suffix(".o")
    subprocess.run([*base, "-c", str(source), "-o", str(obj)],
                   cwd=cwd, check=True, timeout=60)
    names = ("command_bytes", "queue_bytes", "slots",
             *(f"command_{name}_offset" for name in cmd_fields),
             *(f"queue_{name}_offset" for name in ring_fields))
    candidate = dict(zip(names, read_layout(obj, "candidate"), strict=True))
    reference = dict(zip(names, read_layout(obj, "installed_reference"), strict=True))
    candidate_operation = read_layout(obj, "candidate_operation")
    if candidate_operation != read_layout(obj, "reference_operation"):
        raise SystemExit("The firmware operation layout does not match the installed reference")
    return {
        "candidate": candidate, "installed_reference": reference,
        "layout_matches_reference": candidate == reference,
        "matching_operation_layout": dict(zip(("bytes", *operation_fields),
                                              candidate_operation, strict=True)),
        "object_sha256": sha(obj), "reference_header_sha256": sha(REFERENCE_WIRE_HEADER),
        "vendor_queue_header_sha256": sha(src / "core/smc_smp.h"),
        "vendor_command_header_sha256": sha(src / "teek_ns_client.h"),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("modem_build", type=Path, help="full modem compile probe")
    parser.add_argument("output", type=Path, help="fresh directory under work/")
    args = parser.parse_args()
    build, out = args.modem_build.resolve(), args.output.resolve()
    if not out.is_relative_to(ROOT / "work"):
        parser.error("output must remain under work/")

    commands = json.loads((build / "commands.json").read_text())
    loader = next(r for r in commands if r["source"].endswith("/load_image.c"))
    obj = (build / "objects" / loader["source"]).with_suffix(".o")
    if loader["exit_code"] or sha(obj) != loader["object_sha256"]:
        raise SystemExit("Requires the verified ARM64 modem loader")
    loader_symbols = symbols(obj)
    if any(loader_symbols.get(call) != "SHN_UNDEF" for call in CLIENT_CALLS):
        raise SystemExit("The ARM64 loader must import the real TEEK client calls")
    if loader_symbols.get("dcache_clean_poc") != "SHN_UNDEF":
        raise SystemExit("The ARM64 loader must clean its direct firmware input buffer")

    cfg = ("CONFIG_TZDRIVER", "CONFIG_KERNEL_CLIENT", "CONFIG_CLIENT_AUTH",
           "CONFIG_AUTH_ENHANCE", "CONFIG_TEECD_AUTH", "CONFIG_HUAWEI_LYA_TC_BOOTSTRAP")
    src = build / "source/drivers/hisi/tzdriver"
    base = [arg for arg in loader["argv"][:loader["argv"].index("-c")] if "KBUILD_" not in arg]
    base += ["-I" + str(src / name) for name in ("core", "auth", "agent_rpmb/core", "ion", "tlogger", "tui")]
    base.append("-I" + str(REFERENCE_WIRE_HEADER.parent))
    for setting in cfg:
        flag = f"-D{setting}"
        if flag not in base:
            base.append(flag)
    out.mkdir(parents=True, exist_ok=False)
    cwd = ROOT / "work/lya-wifi-private-build"

    def compile_one(path):
        source = path if path.is_absolute() else src / path
        name = path.stem
        target = out / f"{name}.o"
        cmd = base + [f'-DKBUILD_BASENAME="{name}"', '-DKBUILD_MODNAME="lya_trustedcore"',
                      '-D__KBUILD_MODNAME=kmod_lya_trustedcore',
                      '-DKBUILD_MODFILE="drivers/hisi/tzdriver/lya_trustedcore"',
                      "-c", str(source), "-o", str(target)]
        result = subprocess.run(cmd, cwd=cwd, timeout=60, capture_output=True, text=True)
        log = target.with_suffix(".log")
        log.write_text(result.stdout + result.stderr)
        display_path = source.relative_to(ROOT if path.is_absolute() else build)
        return {"source": str(display_path), "source_sha256": sha(source), "command": cmd,
                "status": result.returncode, "object_sha256": sha(target) if target.exists() else None,
                "log": str(log.relative_to(ROOT))}

    sources = SOURCES + NATIVE_SOURCES + STARTUP_SOURCES
    with ThreadPoolExecutor(max_workers=24) as pool:
        rows = list(pool.map(compile_one, sources))
    (out / "compile.json").write_text(json.dumps(rows, indent=2) + "\n")
    failed = [item["log"] for item in rows if item["status"]]
    if failed:
        raise SystemExit("TrustedCore compile failed. See " + ", ".join(failed))

    linker = Path(base[0]).with_name("ld.lld")
    linked = out / "loader-teek.o"
    subprocess.run([str(linker), "-r", "-o", str(linked), str(obj),
                    *[str(out / f"{path.stem}.o") for path in sources]], check=True, timeout=60)
    table = symbols(linked)
    if any(table.get(call, "SHN_UNDEF") == "SHN_UNDEF" for call in CLIENT_CALLS):
        raise SystemExit("The partial link did not resolve all real TEEK calls")
    if any(table.get(call, "SHN_UNDEF") == "SHN_UNDEF" for call in AUTH_CALLS):
        raise SystemExit("The partial link did not resolve all TrustedCore authentication calls")
    if any(table.get(call, "SHN_UNDEF") == "SHN_UNDEF" for call in CLIENT_LIFECYCLE_CALLS):
        raise SystemExit("The partial link did not resolve all TrustedCore client lifecycle calls")
    if any(table.get(call) != "SHN_UNDEF" for call in AUTH_CRYPTO_IMPORTS):
        raise SystemExit("The TrustedCore objects must import kernel crypto and initialized randomness")
    if any(table.get(call) != "SHN_UNDEF" for call in DAEMON_LABEL_IMPORTS):
        raise SystemExit("The TrustedCore objects must import SELinux label lookup")
    if any(table.get(call, "SHN_UNDEF") == "SHN_UNDEF" for call in MONITOR_CALLS):
        raise SystemExit("The partial link did not resolve the TrustedCore command monitor calls")
    if "sigkill_pending" in table or any(table.get(call) == "SHN_UNDEF" for call in
                                         ("tc_s4_pm_suspend", "tc_s4_pm_resume")):
        raise SystemExit("The unified profile must avoid legacy signal and hibernation imports")
    if any(table.get(call, "SHN_UNDEF") == "SHN_UNDEF" for call in NOTIFY_CALLS):
        raise SystemExit("The partial link did not resolve the TrustedCore notification calls")
    if any(table.get(call, "SHN_UNDEF") == "SHN_UNDEF" for call in AGENT_CALLS):
        raise SystemExit("The partial link did not resolve the vendor TrustedCore agent calls")
    installed = symbols(out / "installed_smc.o")
    if any(installed.get(call) != "SHN_UNDEF" for call in ("tc_ns_installed_agent_io",
           "lya_tc_exchange_native_bind", "lya_tc_startup_native_init", "lya_tc_startup_native_run")):
        raise SystemExit("The installed exchange must run native startup and select the vendor agent provider")
    client = symbols(out / "tc_client_driver.o")
    if (any(client.get(call) != "SHN_UNDEF" for call in
            ("tc_ns_start_installed_exchange", "lya_tc_exchange_stop",
             "tc_ns_start_installed_service")) or
            {"smc_context_init", "smc_free_data", "init_smc_svc_thread"} & client.keys() or
            any(table.get(call, "SHN_UNDEF") == "SHN_UNDEF" for call in STARTUP_CALLS)):
        raise SystemExit("The vendor client must use the installed startup and exchange lifecycle")
    exchange_calls = {"tc_ns_submit_mailbox_command", "lya_tc_exchange_mailbox_command",
                      "lya_tc_dispatch_start", "lya_tc_dispatch_resume",
                      "smc_wakeup_ca", "smc_wakeup_broadcast",
                      "lya_tc_exchange_prepare_session", "lya_tc_exchange_complete_session",
                      "lya_tc_session_get_response", "lya_tc_session_open_params",
                      "tc_ns_submit_client_mailbox_command", "lya_tc_auth_timestamp",
                      "lya_tc_auth_checksum", "lya_tc_auth_verify",
                      "tc_ns_submit_session_params_command", "lya_tc_exchange_native_bind",
                      "smc_queue_shadow_worker", "smc_shadow_exit", "fiq_shadow_work_func",
                      "lya_tc_shadow_queue", "lya_tc_shadow_run_fiq", "lya_tc_shadow_exit"}
    if ({"tc_ns_smc", "tc_ns_smc_with_no_nr"} & table.keys() or
            any(table.get(call, "SHN_UNDEF") == "SHN_UNDEF" for call in exchange_calls)):
        raise SystemExit("The partial link did not resolve the installed mailbox exchange")
    auth = symbols(out / "security_auth_enhance.o")
    if any(auth.get(call) != "SHN_UNDEF" for call in
           ("lya_tc_session_open_params", "tc_ns_submit_session_params_command")):
        raise SystemExit("The vendor session open must use the installed session codec and mailbox")
    if symbols(out / "gp_ops.o").get("tc_ns_submit_client_mailbox_command") != "SHN_UNDEF":
        raise SystemExit("The GP client must supply the session that owns the mailbox command")
    notify = symbols(out / "tz_spi_notify.o")
    if any(notify.get(call) != "SHN_UNDEF" for call in
           ("smc_queue_shadow_worker", "smc_shadow_exit", "fiq_shadow_work_func")):
        raise SystemExit("Notification work must call the native shadow service")
    objdump = Path(base[0]).with_name("llvm-objdump")
    cfc_markers = check_cfc_markers(out, linker, objdump, linked)
    loader_bsp = check_loader_bsp(build, out, linker, commands, loader_symbols)
    cache_asm = subprocess.check_output(
        [str(objdump), "-dr", str(out / "lya-trustedcore-exchange-native.o")],
        text=True, timeout=60,
    )
    if not all(re.search(pattern, cache_asm) for pattern in
               (r"dmb\s+oshst", r"dmb\s+oshld", r"R_AARCH64_CALL26\s+dcache_clean_poc")):
        raise SystemExit("The installed exchange must emit ARM64 queue barriers and token cache clean")
    notify_lifecycle = check_host_fixture(
        base[0], src / "core/tz_spi_notify.c", out, "notify-lifecycle",
        ROOT / "scripts/tests/ack_modem_teek_notify_test.c",
        ("static irqreturn_t tc_secure_notify(", "static int trustedcore_notify_irq(",
         "int tz_spi_init(", "void tz_spi_exit(void)"),
        "TRUSTEDCORE_NOTIFY_LIFECYCLE_VERIFIED",
    )
    operation_copy = check_host_fixture(
        base[0], src / "core/gp_ops.c", out, "operation-copy",
        ROOT / "scripts/tests/ack_modem_teek_operation_test.c",
        ("static int update_for_ref_mem(",), "TRUSTEDCORE_OPERATION_COPY_VERIFIED",
    )
    installed_wire = check_host_fixture(
        base[0], src / "core/installed_smc.c", out, "installed-wire",
        ROOT / "scripts/tests/ack_modem_teek_installed_wire_test.c",
        ("static phys_addr_t command_address(", "static bool command_payload_matches(",
         "static int submit_mailbox_command(", "int tc_ns_submit_client_mailbox_command(",
         "int tc_ns_submit_session_params_command(", "int tc_ns_submit_mailbox_command("),
        "TRUSTEDCORE_INSTALLED_WIRE_VERIFIED",
    )
    mailbox_lifetime = check_host_fixture(
        base[0], src / "core/mailbox_mempool.c", out, "mailbox-lifetime",
        ROOT / "scripts/tests/ack_modem_teek_mailbox_lifetime_test.c",
        ("static int __init reserve_mailbox_backing(",
         "bool mailbox_mempool_quarantined(", "void mailbox_mempool_quarantine(",
         "int mailbox_mempool_init(", "void mailbox_mempool_destroy("),
        "TRUSTEDCORE_MAILBOX_LIFETIME_VERIFIED",
    )
    agent_mapping = check_host_fixture(
        base[0], src / "core/agent.c", out, "agent-mapping",
        ROOT / "scripts/tests/ack_modem_teek_agent_mapping_test.c",
        ("void put_agent_event(", "static int map_agent_buffer_vma(", "static int agent_buffer_mmap(",
         "static int agent_buffer_release(", "static unsigned long agent_buffer_map(",
         "static void agent_clear_request(", "static void process_send_event_response(",
         "int agent_process_work(", "static int installed_agent_verify(",
         "static int installed_shadow_agent_verify(", "static int installed_agent_handle("),
        "TRUSTEDCORE_AGENT_MAPPING_AND_REQUEST_ROUTING_VERIFIED",
    )
    agent_references = (
        ROOT / "work/kernel/source-restored/drivers/hisi/tzdriver/agent.c",
        ROOT / "work/reference/huawei-lya-harmony4/modem-reference/Code_Opensource"
               "/kernel/drivers/hisi/tzdriver/core/agent.c",
    )
    client_startup = check_host_fixture(
        base[0], src / "core/tc_client_driver.c", out, "client-startup",
        ROOT / "scripts/tests/ack_modem_teek_startup_test.c",
        ("static int tc_teeos_init(",), "TRUSTEDCORE_CLIENT_STARTUP_ORDER_VERIFIED",
    )
    installed_service = check_host_fixture(
        base[0], src / "core/installed_smc.c", out, "installed-service",
        ROOT / "scripts/tests/ack_modem_teek_service_test.c",
        ("static int installed_service_thread(", "int tc_ns_start_installed_service(",
         "void tc_ns_stop_installed_service("), "TRUSTEDCORE_SERVICE_LIFETIME_VERIFIED",
    )
    cfc_session_hash = check_host_fixture(
        base[0], src / "auth/auth_base_impl.c", out, "cfc-session-hash",
        ROOT / "scripts/tests/ack_modem_teek_cfc_hash_test.c",
        ("static int rehash_session_task(",), "TRUSTEDCORE_SESSION_CFC_HASH_VERIFIED",
    )
    cfc_reference = ROOT / "work/kernel/source-restored/drivers/hisi/tzdriver"
    cfc_reference_files = tuple(cfc_reference / name for name in
                                ("cfc.h", "rule.in", "teek_client_api.c", "tc_client_driver.c", "gp_ops.c"))
    nv_startup = check_host_fixture(
        base[0], build / "source/drivers/hisi/modem/drv/sec_nvim/nv_base.c", out, "nv-startup",
        ROOT / "scripts/tests/ack_modem_nv_worker_test.c",
        ("static u32 bsp_nvm_core_init1(",), "MODEM_NV_WORKER_PUBLICATION_VERIFIED",
    )
    service_references = (
        ROOT / "work/kernel/source-restored/drivers/hisi/tzdriver/smc_smp.c",
        ROOT / "work/kernel/source-restored/drivers/spi/spi-pl022.c",
        ROOT / "work/kernel/source-restored/drivers/spi/hisi-spi-pl022.c",
        ROOT / "work/ack-modem-reference-v1.dts",
        ROOT / "work/reference/huawei-lya-harmony4/modem-reference/Code_Opensource"
               "/kernel/drivers/hisi/tzdriver/core/smc_smp.c",
    )
    mailbox_exchange = check_mailbox_exchange(base[0], src, out)
    firmware_abi = compare_firmware_abi(base, cwd, src, out)

    system_map = cwd / "System.map"
    kernel_symbols = {fields[2] for line in system_map.read_text().splitlines()
                      if len(fields := line.split()) == 3 and fields[1].isupper()}
    loader_nv = check_loader_nv(build, out, linker, commands, kernel_symbols)
    loader_control = check_loader_control(build, out, linker, objdump, commands, kernel_symbols)
    packet_link = check_packet_link(build, out, linker, commands, kernel_symbols)
    modem_aggregate = check_modem_aggregate(build, out, linker, commands, loader["source"], kernel_symbols)
    imports = {name for name, index in table.items() if index == "SHN_UNDEF"}
    report = {
        "status": "authenticated_teek_kernel_client_objects_partially_linked",
        "compile_flags": list(cfg),
        "objects": [{k: v for k, v in item.items() if k != "command"} for item in rows],
        "loader_sha256": sha(obj),
        "combined_object_sha256": sha(linked),
        "resolved_loader_teek_calls": sorted(CLIENT_CALLS),
        "resolved_auth_calls": sorted(AUTH_CALLS),
        "resolved_client_lifecycle_calls": sorted(CLIENT_LIFECYCLE_CALLS),
        "auth_kernel_crypto_imports": sorted(AUTH_CRYPTO_IMPORTS),
        "daemon_label_imports": sorted(DAEMON_LABEL_IMPORTS),
        "resolved_monitor_calls": sorted(MONITOR_CALLS),
        "resolved_notify_calls": sorted(NOTIFY_CALLS),
        "resolved_agent_calls": sorted(AGENT_CALLS),
        "resolved_startup_calls": sorted(STARTUP_CALLS),
        "client_startup_host_check": client_startup,
        "installed_service_host_check": installed_service,
        "cfc_partial_link": cfc_markers,
        "loader_bsp_partial_link": loader_bsp,
        "loader_nv_partial_link": loader_nv,
        "loader_control_partial_link": loader_control,
        "modem_packet_partial_link": packet_link,
        "selected_modem_aggregate_partial_link": modem_aggregate,
        "nv_worker_host_check": nv_startup,
        "cfc_session_hash_host_check": cfc_session_hash,
        "cfc_reference_sha256": {str(p.relative_to(ROOT)): sha(p) for p in cfc_reference_files},
        "service_reference_sha256": {str(p.relative_to(ROOT)): sha(p) for p in service_references},
        "resolved_exchange_calls": sorted(exchange_calls),
        "arm64_shared_memory": ["dmb oshst", "dmb oshld", "dcache_clean_poc"],
        "notify_lifecycle_host_check": notify_lifecycle,
        "operation_copy_host_check": operation_copy,
        "installed_wire_host_check": installed_wire,
        "mailbox_lifetime_host_check": mailbox_lifetime,
        "agent_mapping_host_check": agent_mapping,
        "agent_reference_sha256": {str(p.relative_to(ROOT)): sha(p) for p in agent_references},
        "mailbox_exchange_host_check": mailbox_exchange,
        "firmware_abi_comparison": firmware_abi,
        "still_undefined": sorted(imports),
        "unified_system_map_comparison": {
            "sha256": sha(system_map),
            "imports_without_global_symbol": sorted(imports - kernel_symbols),
        },
        "device_tested": False,
    }
    (out / "manifest.json").write_text(json.dumps(report, indent=2) + "\n")
    print("TRUSTEDCORE_CLIENT_PARTIAL_LINK_VERIFIED")


if __name__ == "__main__":
    main()
