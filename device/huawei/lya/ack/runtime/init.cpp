// SPDX-License-Identifier: Apache-2.0
// Minimal RAM-only diagnostic PID1. Never mounts device storage or reboots.
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/stat.h>
#include <sys/statfs.h>
#include <sys/types.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>
#include <selinux/selinux.h>
#include "socket_filter.h"

int lya_create_properties(const char* path);
int lya_check_properties();
static constexpr const char* gadget = "/sys/kernel/config/usb_gadget/lya_ack";
static constexpr const char* ffs_path = "/dev/usb-ffs/adb";
static constexpr unsigned long functionfs_magic = 0x0a647361;
static volatile sig_atomic_t stop_requested;
static int log_fd = -1;

static void log_message(const char* format, ...) {
    char text[512];
    va_list args;
    va_start(args, format);
    vsnprintf(text, sizeof(text), format, args);
    va_end(args);
    dprintf(STDERR_FILENO, "LYA_USB_INIT %s\n", text);
    if (log_fd >= 0) dprintf(log_fd, "<5>LYA_USB_INIT %s\n", text);
}
static void signal_stop(int) { stop_requested = 1; }
static void delay() { struct timespec t = {0, 100000000}; nanosleep(&t, nullptr); }
static int directory(const char* name, mode_t mode = 0755) {
    if (!mkdir(name, mode)) return 0;
    struct stat st;
    if (errno == EEXIST && !lstat(name, &st) && S_ISDIR(st.st_mode)) return 0;
    log_message("mkdir %s failed: %s", name, strerror(errno));
    return -1;
}
static int write_text(const char* path, const char* value) {
    int fd = open(path, O_WRONLY | O_CLOEXEC | O_NOFOLLOW);
    if (fd < 0) { log_message("open for write %s: %s", path, strerror(errno)); return -1; }
    const size_t length = strlen(value);
    ssize_t count = write(fd, value, length);
    int saved = errno;
    close(fd);
    errno = saved;
    if (count == static_cast<ssize_t>(length)) return 0;
    log_message("write %s: count=%zd expected=%zu error=%s", path, count, length, strerror(errno));
    return -1;
}
static int read_text(const char* path, char* text, size_t size) {
    int fd = open(path, O_RDONLY | O_CLOEXEC | O_NOFOLLOW);
    if (fd < 0) return -1;
    ssize_t count = read(fd, text, size - 1);
    close(fd);
    if (count < 0 || static_cast<size_t>(count) >= size - 1) return -1;
    text[count] = 0;
    while (count && (text[count - 1] == '\n' || text[count - 1] == '\r')) text[--count] = 0;
    return 0;
}
static int gadget_write(const char* tail, const char* value) {
    char path[256];
    snprintf(path, sizeof(path), "%s/%s", gadget, tail);
    return write_text(path, value);
}
static int gadget_directory(const char* tail) {
    char path[256];
    snprintf(path, sizeof(path), "%s/%s", gadget, tail);
    return directory(path);
}
static bool live(pid_t child) {
    int status;
    pid_t result;
    bool found = true;
    while ((result = waitpid(-1, &status, WNOHANG)) > 0) {
        log_message("reaped pid=%d status=%d", result, status);
        if (result == child) found = false;
    }
    return found && !kill(child, 0);
}
static void stop_child(pid_t child) {
    if (child <= 0) return;
    kill(child, SIGTERM);
    for (int i = 0; i < 20 && live(child); ++i) delay();
    if (live(child)) kill(child, SIGKILL);
    while (waitpid(child, nullptr, 0) < 0 && errno == EINTR) {}
}
static bool keys_valid() {
    struct stat st;
    return !lstat("/adb_keys", &st) && S_ISREG(st.st_mode) && st.st_uid == 0 &&
           st.st_gid == 0 && !(st.st_mode & 0222) && st.st_size >= 700 && st.st_size <= 4096;
}
static bool ffs_mounted() {
    struct statfs st;
    struct stat ep;
    return !statfs(ffs_path, &st) && static_cast<unsigned long>(st.f_type) == functionfs_magic &&
           !lstat("/dev/usb-ffs/adb/ep0", &ep) && S_ISREG(ep.st_mode);
}
static bool ready(pid_t child) {
    char value[16];
    struct stat ep;
    return live(child) && ffs_mounted() &&
        !read_text("/sys/kernel/config/usb_gadget/lya_ack/functions/ffs.adb/ready", value, sizeof(value)) &&
        !strcmp(value, "1") &&
        !lstat("/dev/usb-ffs/adb/ep1", &ep) && S_ISREG(ep.st_mode) &&
        !lstat("/dev/usb-ffs/adb/ep2", &ep) && S_ISREG(ep.st_mode);
}
static pid_t launch_adbd() {
    if (lya_check_properties() || !keys_valid() || !ffs_mounted()) return -1;
    pid_t child = fork();
    if (child != 0) return child;
    // No inherited listener/control socket, user environment or property override.
    for (int fd = 3; fd < 1024; ++fd) close(fd);
    clearenv();
    setenv("PATH", "/system/bin", 1);
    setenv("HOME", "/", 1);
    setenv("TMPDIR", "/tmp", 1);
    setenv("LD_LIBRARY_PATH", "/system/lib64", 1);
    setenv("ADB_TRACE", "auth,usb", 1);
    if (lya_install_socket_filter()) {
        dprintf(2, "LYA_USB_INIT refusing adbd: socket filter failed: %s\n", strerror(errno));
        _exit(125);
    }
    execl("/system/bin/adbd", "adbd", static_cast<char*>(nullptr));
    _exit(126);
}
static int configure_gadget() {
    if (directory(gadget) || gadget_write("idVendor", "0x18d1") ||
        gadget_write("idProduct", "0x4ee7") || gadget_write("bcdUSB", "0x0200") ||
        gadget_write("bcdDevice", "0x0100") || gadget_write("max_speed", "high-speed") ||
        gadget_directory("strings/0x409") ||
        gadget_write("strings/0x409/serialnumber", LYA_DIAGNOSTIC_SERIAL) ||
        gadget_write("strings/0x409/manufacturer", "LYA ACK diagnostic project") ||
        gadget_write("strings/0x409/product", "Mate 20 Pro ACK authenticated diagnostic ADB") ||
        gadget_directory("configs/c.1") || gadget_write("configs/c.1/MaxPower", "100") ||
        gadget_directory("configs/c.1/strings/0x409") ||
        gadget_write("configs/c.1/strings/0x409/configuration", "Authenticated ADB only") ||
        gadget_directory("functions/ffs.adb")) return -1;
    // configfs resolves its target with kern_path() relative to caller cwd;
    // unlike an ordinary filesystem link, a relative-to-link target is wrong.
    if (symlink("/sys/kernel/config/usb_gadget/lya_ack/functions/ffs.adb",
                "/sys/kernel/config/usb_gadget/lya_ack/configs/c.1/ffs.adb")) {
        log_message("link FunctionFS function: %s", strerror(errno));
        return -1;
    }
    return 0;
}
static int find_udc(char* name, size_t length) {
    // This profile must expose exactly the Kirin USB controller. No first-entry heuristic.
    char expected[128];
    if (read_text("/etc/lya-udc", expected, sizeof(expected)) || !*expected || strchr(expected, '/') ||
        !strcmp(expected, ".") || !strcmp(expected, "..")) return -1;
    DIR* directory = opendir("/sys/class/udc");
    if (!directory) return 0;
    int count = 0;
    bool matched = false;
    while (struct dirent* ent = readdir(directory)) {
        if (!strcmp(ent->d_name, ".") || !strcmp(ent->d_name, "..")) continue;
        ++count;
        if (!strcmp(ent->d_name, expected)) matched = true;
    }
    closedir(directory);
    if (!count) return 0;
    if (count != 1 || !matched || strlen(expected) >= length) return -1;
    strcpy(name, expected);
    return 1;
}
#include "rebind.h"

static void idle(const char* why) {
    log_message("STOPPED: %s; no reboot, no storage mounts, no fallback transport", why);
    unsigned tick = 0;
    for (;;) {
        while (waitpid(-1, nullptr, WNOHANG) > 0) {}
        if (!(tick++ % 300)) log_message("diagnostic alive; %s", why);
        delay();
    }
}
int main() {
    if (getpid() != 1 || getuid() || getgid()) return 1;
    umask(022);
    struct sigaction action = {};
    action.sa_handler = signal_stop;
    sigaction(SIGTERM, &action, nullptr);
    sigaction(SIGINT, &action, nullptr);
    if (directory("/dev") || mount("devtmpfs", "/dev", "devtmpfs", MS_NOSUID, "mode=0755") ||
        directory("/proc") || mount("proc", "/proc", "proc", MS_NOSUID | MS_NODEV | MS_NOEXEC, nullptr) ||
        directory("/sys") || mount("sysfs", "/sys", "sysfs", MS_NOSUID | MS_NODEV | MS_NOEXEC, nullptr))
        idle("base mounts failed");
    log_fd = open("/dev/kmsg", O_WRONLY | O_CLOEXEC);
    log_message("PID1 started; authenticated root USB shell only; serial " LYA_DIAGNOSTIC_SERIAL);
    if (directory("/dev/pts") || mount("devpts", "/dev/pts", "devpts", MS_NOSUID | MS_NOEXEC,
        "newinstance,ptmxmode=0666,mode=0620,gid=2000") ||
        (unlink("/dev/ptmx") && errno != ENOENT) || symlink("pts/ptmx", "/dev/ptmx") ||
        directory("/dev/socket", 0755) || directory("/dev/usb-ffs") || directory(ffs_path) ||
        directory("/tmp", 01777) || directory("/sys/kernel/config") ||
        mount("configfs", "/sys/kernel/config", "configfs", MS_NOSUID | MS_NODEV | MS_NOEXEC, nullptr))
        idle("runtime mounts failed");
    if (directory("/sys/fs/selinux") ||
        mount("selinuxfs", "/sys/fs/selinux", "selinuxfs", MS_NOSUID | MS_NODEV | MS_NOEXEC, nullptr))
        idle("SELinux filesystem unavailable; recovery shell needs genuine process context");
    // libselinux's constructor ran before PID1 mounted proc/sysfs. Publish the
    // successfully mounted real filesystem using its normal initialization API.
    set_selinuxmnt("/sys/fs/selinux");
    char* context = nullptr;
    if (is_selinux_enabled() <= 0 || getcon(&context) || !context || !*context)
        idle("recovery libselinux getcon failed; refusing unusable shell service");
    log_message("genuine SELinux process context=%s; PID1 loads no policy", context);
    freecon(context);
    if (!keys_valid() || lya_create_properties("/dev/__properties__") || lya_check_properties())
        idle("public key or actual libc property verification failed");
    log_message("property reader verified auth=1 recovery_auth=1 explicit_root=1; immutable public key staged");
    if (configure_gadget()) idle("configfs gadget setup failed");
    for (unsigned attempt = 1; attempt <= 3 && !stop_requested; ++attempt) {
        if (mount("adb", ffs_path, "functionfs", MS_NOSUID | MS_NODEV | MS_NOEXEC, "uid=0,gid=0"))
            idle("FunctionFS mount failed");
        pid_t child = launch_adbd();
        if (child <= 0) idle("adbd preflight failed");
        bool descriptors = false;
        for (unsigned t = 0; t < 300 && !stop_requested && live(child); ++t) {
            if (ready(child)) { descriptors = true; break; }
            delay();
        }
        if (descriptors) {
            log_message("FunctionFS descriptors and strings ready; adbd pid=%d attempt=%u", child, attempt);
            char udc[128];
            bool bound = false;
            for (unsigned t = 0; t < 1200 && !stop_requested && live(child); ++t) {
                int found = find_udc(udc, sizeof(udc));
                if (found < 0) break;
                if (found > 0 && ready(child)) {
                    if (!gadget_write("UDC", udc)) {
                        bound = true;
                        log_message("UDC bound: %s; waiting for host RSA authentication", udc);
#ifdef LYA_DUMMY_USB_TEST
                        // Compiled only in an explicitly marked disposable-key QEMU artifact.
                        pid_t test = fork();
                        if (!test) {
                            execl("/system/bin/lya-usb-test", "lya-usb-test", static_cast<char*>(nullptr));
                            _exit(127);
                        }
#endif
                    }
                    break;
                }
                if (!(t % 100)) log_message("waiting for expected UDC, no controller writes from PID1");
                delay();
            }
            if (bound) {
                unsigned t = 0;
                RebindState rebind;
                while (!stop_requested && live(child)) {
                    int binding = supervise_binding(child, udc, &rebind);
                    if (binding == -2) idle("unknown UDC ownership; leaving controller untouched");
                    if (binding < 0) break;
                    if (!(t++ % 100)) {
                        char state[64] = {}, path[256];
                        snprintf(path, sizeof(path), "/sys/class/udc/%s/state", udc);
                        read_text(path, state, sizeof(state));
                        log_message("adbd supervised; UDC=%s", state);
                    }
                    delay();
                }
            }
        } else log_message("adbd failed before descriptors became ready");
        // Stop transfers before stopping a live daemon. A bind failure is already unbound.
        gadget_write("UDC", "\n");
        stop_child(child);
        if (umount(ffs_path)) idle("FunctionFS cleanup failed");
    }
    idle("supervision stopped after signal or three attempts");
}
