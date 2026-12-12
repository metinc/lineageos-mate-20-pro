#include <android/log.h>
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

#define LOG_TAG "lya-wifi-init"
#define STATE_SIZE 32
#define DT_STATUS(node) "/sys/firmware/devicetree/base/" node "/status"
#define HI1103_FW(name) "/vendor/firmware/hi1103/pilot/" name

static int report_error(const char *path)
{
    __android_log_print(ANDROID_LOG_ERROR, LOG_TAG, "%s: %s", path, strerror(errno));
    return -1;
}

static int read_state(const char *path, char state[STATE_SIZE])
{
    int fd = open(path, O_RDONLY | O_CLOEXEC);
    if (fd < 0)
        return report_error(path);

    ssize_t length = TEMP_FAILURE_RETRY(read(fd, state, STATE_SIZE - 1));
    if (length < 0)
        report_error(path);
    close(fd);
    if (length < 0)
        return -1;

    if (length > 0 && state[length - 1] == '\n')
        --length;
    state[length] = '\0';
    return 0;
}

static int start_driver(const char *path)
{
    char state[STATE_SIZE];
    if (read_state(path, state) < 0)
        return -1;
    if (!strcmp(state, "running"))
        return 0;
    if (strcmp(state, "uninit")) {
        __android_log_print(ANDROID_LOG_ERROR, LOG_TAG, "%s: unexpected state %s", path, state);
        return -1;
    }

    int fd = open(path, O_WRONLY | O_CLOEXEC);
    if (fd < 0)
        return report_error(path);
    const char command[] = "init\n";
    ssize_t length = TEMP_FAILURE_RETRY(write(fd, command, sizeof(command) - 1));
    if (length < 0)
        report_error(path);
    close(fd);
    if (length < 0)
        return -1;
    if (length != sizeof(command) - 1) {
        __android_log_print(ANDROID_LOG_ERROR, LOG_TAG, "%s: incomplete init command", path);
        return -1;
    }

    if (read_state(path, state) < 0)
        return -1;
    if (strcmp(state, "running")) {
        __android_log_print(ANDROID_LOG_ERROR, LOG_TAG, "%s: init returned %s", path, state);
        return -1;
    }
    return 0;
}

int main(void)
{
    // The Huawei driver can match disabled DT nodes. Check them before either init.
    const char *const statuses[] = {
        DT_STATUS("hi110x"), DT_STATUS("hisi_wifi"), DT_STATUS("hisi_bfgx"),
        DT_STATUS("hisi_cust_cfg"), DT_STATUS("pcie@f4000000"),
        DT_STATUS("lya-pcie-clocks"), DT_STATUS("wifi-pmu32kb"),
        DT_STATUS("wifi-gpio-clocks"), DT_STATUS("gpio@fff0e000"),
        DT_STATUS("gpio@fff00000"), DT_STATUS("gpio@fff01000"),
        DT_STATUS("gpio@fff02000"), DT_STATUS("pinctrl@fff11050"),
        DT_STATUS("pinctrl@fff110d4"),
    };
    const char *const inputs[] = {
        "/vendor/etc/cfg_laya_lx9_vb.ini", HI1103_FW("wifi_cfg"),
        HI1103_FW("bfgx_and_wifi_cfg"), HI1103_FW("bfgx_cfg"),
        HI1103_FW("WL_ITCM.bin"), HI1103_FW("PLAT_RAM_EXCEPTION.bin"),
        HI1103_FW("VECTORS.bin"), HI1103_FW("RAM_VECTOR.bin"),
    };
    for (size_t i = 0; i < sizeof(statuses) / sizeof(statuses[0]); ++i) {
        char state[STATE_SIZE];
        if (read_state(statuses[i], state) < 0)
            return 1;
        if (strcmp(state, "ok") && strcmp(state, "okay")) {
            __android_log_print(ANDROID_LOG_ERROR, LOG_TAG, "%s: expected enabled node, got %s",
                                statuses[i], state);
            return 1;
        }
    }
    for (size_t i = 0; i < sizeof(inputs) / sizeof(inputs[0]); ++i) {
        if (access(inputs[i], R_OK) < 0) {
            report_error(inputs[i]);
            return 1;
        }
    }
    // The kernel validates its device-specific NVE input before platform init.
    if (start_driver("/sys/hisys/boot/plat") < 0)
        return 1;
    return start_driver("/sys/hisys/boot/wifi") < 0;
}
