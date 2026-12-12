// SPDX-License-Identifier: Apache-2.0
// Included only in an explicitly built native GPU diagnostic supervisor.
#include <linux/reboot.h>
#include <sys/syscall.h>

static pid_t lya_gpu_diagnostic_watchdog = -1;
static bool lya_gpu_diagnostic_started = false;

#ifdef LYA_GPU_ANDROID_HANDOFF
static bool lya_gpu_android_handoff_ready() {
    int status = 0;
    if (!lya_gpu_diagnostic_started || lya_gpu_diagnostic_watchdog <= 0 ||
        waitpid(lya_gpu_diagnostic_watchdog, &status, WNOHANG) != 0 ||
        !handoff_read_equals("/sys/module/lya_gpu_diag_gate/parameters/armed", "Y") ||
        access("/proc/device-tree/boot-display@e8650000/huawei,experimental-dss-recycle", F_OK))
        return false;
#ifdef LYA_KBASE_ANDROID_HANDOFF
    struct stat gpu_node;
    if (stat("/dev/mali0", &gpu_node) || !S_ISCHR(gpu_node.st_mode))
        return false;
    const char* gpu_driver = "../../../bus/platform/drivers/mali";
#else
    const char* gpu_driver = "../../../bus/platform/drivers/panfrost";
#endif
    const char* const drivers[][2] = {
        {"/sys/bus/platform/devices/lya-gpu-power/driver", "../../../bus/platform/drivers/lya-gpu-resources"},
        {"/sys/bus/platform/devices/e82c0000.gpu/driver", gpu_driver},
        {"/sys/bus/platform/devices/e8612000.dss-irq/driver", "../../../bus/platform/drivers/lya-dss-irq"},
        {"/sys/bus/platform/devices/e8650000.boot-display/driver", "../../../bus/platform/drivers/lya-boot-display"},
    };
    for (const auto& driver : drivers) {
        char target[128] = {};
        ssize_t count = readlink(driver[0], target, sizeof(target) - 1);
        if (count < 0 || static_cast<size_t>(count) != strlen(driver[1]) ||
            memcmp(target, driver[1], static_cast<size_t>(count)))
            return false;
    }
    return true;
}
#endif

static void maybe_lya_gpu_diagnostic_arm() {
    if (lya_gpu_diagnostic_started) {
        int status = 0;
        pid_t state = waitpid(lya_gpu_diagnostic_watchdog, &status, WNOHANG);
        if (state == 0 || (state < 0 && errno == EINTR)) return;
        log_message("GPU diagnostic watchdog exited; requesting recovery reboot");
        sync();
        syscall(SYS_reboot, LINUX_REBOOT_MAGIC1, LINUX_REBOOT_MAGIC2,
                LINUX_REBOOT_CMD_RESTART2, "recovery");
        for (;;) delay();
    }
    if (!handoff_request("/tmp/lya-gpu-diagnostic-arm", "LYA_GPU_DIAGNOSTIC_ARM\n")) return;
    const char* parameter = "/sys/module/lya_gpu_diag_gate/parameters/armed";
    if (getpid() != 1 || getuid() || getgid() || prctl(PR_GET_SECCOMP) != 0 ||
        !handoff_read_equals("/proc/sys/kernel/tainted", "0") ||
        !handoff_read_equals("/sys/class/block/sdd/ro", "1") ||
        !handoff_read_equals("/sys/class/block/sdd40/ro", "1") ||
        !handoff_read_equals("/sys/class/block/sdd42/ro", "1") ||
        !handoff_read_equals(parameter, "N") ||
        !handoff_hash("/dev/sdd40", LYA_REFERENCE_KERNEL_SHA) ||
        !handoff_hash("/dev/sdd42", LYA_REFERENCE_RAMDISK_SHA) ||
        !handoff_hash("/sbin/lya-android-return-watchdog", LYA_RETURN_WATCHDOG_SHA)) {
        log_message("GPU diagnostic rejected: recovery, read-only or gate check failed");
        return;
    }
    pid_t watchdog = handoff_start_watchdog();
    if (watchdog < 0) return;
    lya_gpu_diagnostic_watchdog = watchdog;
    lya_gpu_diagnostic_started = true; // Keep the watchdog even on later failure.
    int status = 0;
    if (waitpid(watchdog, &status, WNOHANG) != 0 ||
        write_text(parameter, "1\n") || !handoff_read_equals(parameter, "Y")) {
        log_message("GPU diagnostic gate could not be armed; watchdog remains active");
        return;
    }
    log_message("GPU diagnostic armed after verified recovery and watchdog; requesting probes");
    const char* probes[] = {"lya-gpu-power\n", "e8612000.dss-irq\n"};
    for (const char* name : probes)
        if (write_text("/sys/bus/platform/drivers_probe", name))
            log_message("GPU diagnostic probe request failed: %s", name);
}
