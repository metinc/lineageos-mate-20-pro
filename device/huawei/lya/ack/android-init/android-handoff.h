// SPDX-License-Identifier: Apache-2.0
// Included only by the separate Android PID1 supervisor build.
#include <sys/prctl.h>
#include <sys/wait.h>
#include "android-handoff-ids.h"

static bool handoff_request(const char* path = "/tmp/lya-android17-start",
                            const char* expected = "ANDROID17_PID1_HANDOFF\n") {
    int fd = open(path, O_RDONLY | O_CLOEXEC | O_NOFOLLOW | O_NONBLOCK);
    if (fd < 0) return false;
    struct stat st = {};
    char content[64] = {};
    const size_t length = strlen(expected);
    if (length >= sizeof(content)) { close(fd); return false; }
    bool valid = !fstat(fd, &st) && S_ISREG(st.st_mode) && st.st_uid == 0 &&
        st.st_gid == 0 && st.st_nlink == 1 && (st.st_mode & 0777) == 0600 &&
        st.st_size == static_cast<off_t>(length) &&
        read(fd, content, sizeof(content)) == static_cast<ssize_t>(length) &&
        !memcmp(content, expected, length);
    close(fd);
    // Consume readable requests even when invalid; do not retry a stale marker.
    if (unlink(path)) return false;
    if (!valid) log_message("Android handoff request rejected: metadata/content");
    return valid;
}

#include <poll.h>

static bool handoff_hash(const char* path, const char* expected) {
    log_message("Android handoff verifying %s", path);
    int pipefd[2];
    if (pipe2(pipefd, O_CLOEXEC | O_NONBLOCK)) return false;
    pid_t child = fork();
    if (!child) {
        if (dup2(pipefd[1], STDOUT_FILENO) < 0) _exit(125);
        for (int fd = 3; fd < 1024; ++fd) close(fd);
        execl("/system/bin/toybox", "toybox", "sha256sum", path,
              static_cast<char*>(nullptr));
        _exit(126);
    }
    close(pipefd[1]);
    if (child < 0) { close(pipefd[0]); return false; }
    char output[512] = {};
    size_t used = 0;
    bool exited = false, eof = false, overflow = false;
    int status = 0;
    struct timespec start = {};
    bool clock_ok = clock_gettime(CLOCK_MONOTONIC, &start) == 0;
    while (clock_ok) {
        struct timespec now = {};
        if (clock_gettime(CLOCK_MONOTONIC, &now)) break;
        if (now.tv_sec - start.tv_sec >= 90) break;
        char chunk[128];
        ssize_t count = read(pipefd[0], chunk, sizeof(chunk));
        if (count > 0) {
            if (used + count >= sizeof(output)) { overflow = true; break; }
            memcpy(output + used, chunk, count);
            used += count;
        } else if (!count) eof = true;
        else if (errno != EAGAIN && errno != EINTR) break;
        if (!exited) {
            pid_t result = waitpid(child, &status, WNOHANG);
            if (result == child) exited = true;
            else if (result < 0 && errno != EINTR) break;
        }
        if (exited && eof) break;
        /* Wake on output instead of sleeping for every small file. After EOF,
         * briefly wait for process exit without spinning on a closed pipe. The
         * monotonic deadline also bounds a child that closes stdout and hangs. */
        if (eof) {
            struct timespec short_wait = {0, 1000000};
            nanosleep(&short_wait, nullptr);
        } else {
            struct pollfd ready = {pipefd[0], POLLIN, 0};
            int polled = poll(&ready, 1, 100);
            if (polled < 0 && errno != EINTR) break;
        }
    }
    close(pipefd[0]);
    if (!exited) {
        kill(child, SIGKILL);
        for (unsigned tick = 0; tick < 20; ++tick) {
            if (waitpid(child, &status, WNOHANG) == child) break;
            delay();
        }
        log_message("Android handoff hash failed or timed out");
        return false;
    }
    size_t len = strlen(path);
    return !overflow && eof && WIFEXITED(status) && !WEXITSTATUS(status) &&
        used == 64 + 2 + len + 1 && !memcmp(output, expected, 64) &&
        !memcmp(output + 64, "  ", 2) && !memcmp(output + 66, path, len) &&
        output[66 + len] == '\n';
}

static bool handoff_read_equals(const char* path, const char* expected) {
    char value[256] = {};
    return !read_text(path, value, sizeof(value)) && !strcmp(value, expected);
}

static pid_t handoff_start_watchdog() {
    int pipefd[2];
    if (pipe2(pipefd, O_CLOEXEC | O_NONBLOCK)) return -1;
    pid_t child=fork();
    if (!child) {
        if (dup2(pipefd[1],3)<0 || fcntl(3,F_SETFD,0)<0) _exit(125);
        for (int fd=4;fd<1024;++fd) close(fd);
        execl("/sbin/lya-android-return-watchdog","lya-android-return-watchdog",static_cast<char*>(nullptr));
        _exit(126);
    }
    close(pipefd[1]);
    if (child<0) { close(pipefd[0]); return -1; }
    for (unsigned tick=0;tick<30;++tick) {
        char ready=0;
        if (read(pipefd[0],&ready,1)==1 && ready=='R') {
            int status=0;
            if (waitpid(child,&status,WNOHANG)!=0) { close(pipefd[0]); return -1; }
            close(pipefd[0]);
            log_message("Android return watchdog ready; pid=%d",child);
            return child;
        }
        int status=0;
        if (waitpid(child,&status,WNOHANG)==child) { close(pipefd[0]); return -1; }
        delay();
    }
    close(pipefd[0]);
    kill(child,SIGKILL);
    log_message("Android handoff rejected: return watchdog not ready");
    return -1;
}

static bool handoff_release_diagnostic_gadget() {
    // FunctionFS instance names are global. Unbinding alone leaves "adb"
    // owned by lya_ack, preventing Android from creating g1/functions/ffs.adb.
    if (unlink("/sys/kernel/config/usb_gadget/lya_ack/configs/c.1/ffs.adb")) {
        log_message("Android handoff: unlink diagnostic function: %s", strerror(errno));
        return false;
    }
    const char* paths[] = {
        "/sys/kernel/config/usb_gadget/lya_ack/functions/ffs.adb",
        "/sys/kernel/config/usb_gadget/lya_ack/configs/c.1/strings/0x409",
        "/sys/kernel/config/usb_gadget/lya_ack/configs/c.1",
        "/sys/kernel/config/usb_gadget/lya_ack/strings/0x409",
        "/sys/kernel/config/usb_gadget/lya_ack",
    };
    for (const char* path : paths) {
        if (rmdir(path)) {
            log_message("Android handoff: remove %s: %s", path, strerror(errno));
            return false;
        }
    }
    log_message("Android handoff diagnostic gadget released; FunctionFS name available");
    return true;
}

static void maybe_android_handoff(pid_t adbd) {
    if (!handoff_request()) return;
    if (getpid() != 1 || getuid() || getgid() || prctl(PR_GET_SECCOMP) != 0 ||
        !handoff_read_equals("/proc/sys/kernel/tainted", "0") ||
        !handoff_read_equals("/sys/class/block/sdd/ro", "1") ||
        !handoff_read_equals("/sys/class/block/sdd40/ro", "1") ||
        !handoff_read_equals("/sys/class/block/sdd42/ro", "1") ||
        !handoff_read_equals("/sys/class/block/sdd67/ro", "1") ||
        !handoff_read_equals("/sys/class/block/loop0/ro", "1") ||
        !handoff_read_equals("/sys/class/block/loop0/loop/backing_file",
            "/mnt/lya-a17-stage/unencrypted/lya-ack/system.img")) {
        log_message("Android handoff rejected: PID1/filter/block/loop state");
        return;
    }
    struct stat st = {};
    if (lstat("/sbin/lya-android-first-stage", &st) || !S_ISREG(st.st_mode) ||
        st.st_uid || st.st_gid || st.st_nlink != 1 || (st.st_mode & 0022) ||
        st.st_size != LYA_FIRST_STAGE_BYTES) {
        log_message("Android handoff rejected: first-stage file metadata");
        return;
    }
    // No block writes occur here. The authenticated caller must restore first.
    const struct { const char *path, *sha; } checks[] = {
        {"/dev/sdd40", LYA_REFERENCE_KERNEL_SHA},
        {"/dev/sdd42", LYA_REFERENCE_RAMDISK_SHA},
        {"/sbin/lya-android-first-stage", LYA_FIRST_STAGE_SHA},
        {"/sbin/lya-android-return-watchdog", LYA_RETURN_WATCHDOG_SHA},
        {"/first_stage_ramdisk/fstab.lya", LYA_FIRST_STAGE_FSTAB_SHA},
        {"/mnt/lya-a17-system/system/bin/init", LYA_ANDROID_INIT_SHA},
        {"/mnt/lya-a17-system/system/bin/bootstrap/linker64", LYA_ANDROID_LINKER_SHA},
        {"/mnt/lya-a17-system/system/build.prop", LYA_ANDROID_PROPERTIES_SHA},
        {"/mnt/lya-a17-system/system/etc/task_profiles/cgroups_28.json", LYA_ANDROID_CGROUPS28_SHA},
        {"/mnt/lya-a17-system/system/etc/init/hw/init.lya-ack.rc", LYA_ANDROID_ENTRY_RC_SHA},
        {"/mnt/lya-a17-system/system/etc/init/hw/init.lya-ack-platform.rc", LYA_ANDROID_PLATFORM_RC_SHA},
        {"/mnt/lya-a17-system/system/etc/fstab.lya", LYA_FIRST_STAGE_FSTAB_SHA},
        {"/mnt/lya-a17-system/system/bin/rw-system.sh", LYA_ANDROID_LEGACY_RW_SHA},
        {"/mnt/lya-a17-system/system/etc/init/init.lya-ack-bootlog.rc", LYA_ANDROID_BOOTLOG_RC_SHA},
        {"/mnt/lya-a17-system/system/system_ext/etc/selinux/system_ext_sepolicy.cil", LYA_ANDROID_SYSTEM_EXT_POLICY_SHA},
        {"/mnt/lya-a17-system/system/etc/init/init.lya-ack-usb.rc", LYA_ANDROID_USB_RC_SHA},
        {"/mnt/lya-a17-system/system/product/etc/security/adb_keys", LYA_ANDROID_ADB_KEYS_SHA},
        {"/mnt/lya-a17-system/system/apex/com.android.adbd.lya_early.apex", LYA_ANDROID_EARLY_ADBD_APEX_SHA},
    };
    for (const auto& check : checks) {
        if (!handoff_hash(check.path, check.sha)) {
            log_message("Android handoff rejected: hash mismatch %s", check.path);
            return;
        }
    }
    // Direct umount preserves the loop binding, unlike toybox umount's default.
    if (umount("/mnt/lya-a17-system") ||
        !handoff_read_equals("/sys/class/block/loop0/ro", "1")) {
        log_message("Android handoff rejected: inspection mount cleanup");
        return;
    }
    pid_t watchdog=handoff_start_watchdog();
    if (watchdog<0) return;
    if (gadget_write("UDC", "\n")) {
        log_message("Android handoff rejected: gadget unbind");
        kill(watchdog,SIGKILL);
        return;
    }
    stop_child(adbd);
    if (umount(ffs_path)) {
        log_message("Android handoff stopped: FunctionFS cleanup failed");
        for (;;) delay();
    }
    if (!handoff_release_diagnostic_gadget()) {
        log_message("Android handoff stopped: diagnostic gadget cleanup failed");
        for (;;) delay(); // The already armed watchdog restores the reference route.
    }
    // FirstStageMain covers /mnt with tmpfs. Hide the backing mount first:
    // loop0's open file pins the read-only F2FS mount until loop teardown.
    // Otherwise SwitchRoot sees an unreachable old /mnt/lya-a17-stage mount.
    if (umount2("/mnt/lya-a17-stage", MNT_DETACH) ||
        !handoff_read_equals("/sys/class/block/loop0/ro", "1") ||
        !handoff_read_equals("/sys/class/block/loop0/size", "7307264") ||
        !handoff_read_equals("/sys/class/block/loop0/loop/backing_file",
                             "/unencrypted/lya-ack/system.img")) {
        log_message("Android handoff stopped: backing mount detach/loop state");
        for (;;) delay(); // Armed watchdog returns to the verified reference.
    }
    log_message("Android handoff backing mount detached; read-only loop retained");
    // FirstStageMain owns these mounts; restore its expected initial state.
    const char* cleanup_mounts[]={"/sys/kernel/config", "/sys/fs/selinux", "/sys", "/proc"};
    for (const char* path : cleanup_mounts) {
        if (umount(path)) {
            log_message("Android handoff stopped: unmount %s failed: %s",path,strerror(errno));
            for (;;) delay(); // Armed return watchdog retains the reference route.
        }
    }
    log_message("ANDROID17 PID1 HANDOFF: reference verified; exec first-stage init");
    clearenv();
    setenv("PATH", "/system/bin:/system/xbin", 1);
    for (int fd = 3; fd < 1024; ++fd) close(fd);
    execl("/sbin/lya-android-first-stage", "/init", static_cast<char*>(nullptr));
    dprintf(STDERR_FILENO, "LYA Android17 first-stage exec failed: %s\n", strerror(errno));
    // Never exit PID1; the reference kernel is already installed for a restart.
    for (;;) delay();
}
