// SPDX-License-Identifier: Apache-2.0
// Included by the standalone supervisor after the matched handoff helpers.
static void try_standalone_boot(pid_t adbd) {
    static bool attempted = false;
    if (attempted) return;
    attempted = true;

    char boot[64] = {};
    if (getpid() != 1 || getuid() || getgid() || prctl(PR_GET_SECCOMP) != 0 ||
        !handoff_read_equals("/proc/sys/kernel/tainted", "0") ||
        read_text("/proc/sys/kernel/random/boot_id", boot, sizeof(boot))) {
        log_message("Standalone boot rejected: PID1 or kernel state");
        return;
    }

    int status = 0;
    pid_t setup = fork();
    if (!setup) {
        // Run in PID1's mount namespace. Keep native USB available on failure.
        execl("/system/bin/toybox", "toybox", "timeout", "-k", "5", "150",
              "/system/bin/sh", "/sbin/lya-standalone-setup", boot,
              static_cast<char*>(nullptr));
        _exit(126);
    }
    if (setup < 0 || TEMP_FAILURE_RETRY(waitpid(setup, &status, 0)) != setup ||
        !WIFEXITED(status) || WEXITSTATUS(status)) {
        log_message("Standalone setup failed (status=%d)", status);
        return;
    }
    if (lya_gpu_android_handoff_ready()) maybe_android_handoff(adbd);
    log_message("Standalone handoff did not complete");
}
