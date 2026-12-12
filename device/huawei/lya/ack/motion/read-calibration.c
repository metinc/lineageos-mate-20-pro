// SPDX-License-Identifier: GPL-2.0-only
#include <fcntl.h>
#include <stdint.h>
#include <sys/ioctl.h>
#include <unistd.h>

struct nve_request {
    uint32_t operation;
    uint32_t number;
    char name[8];
    uint32_t size;
    uint8_t data[104];
};

int main(int argc, char **argv) {
    (void)argv;
    struct nve_request records[] = {
        {1, 307, "gsensor", 60, {0}},
        {1, 341, "GYRO", 72, {0}},
        {1, 377, "GYTMP", 56, {0}},
    };
    if (argc != 1 || getuid() != 0)
        return 1;
    int fd = open("/dev/nve0", O_RDONLY | O_CLOEXEC);
    if (fd < 0)
        return 2;
    for (unsigned i = 0; i < sizeof(records) / sizeof(records[0]); i++) {
        if (ioctl(fd, _IOWR('M', 25, struct nve_request), &records[i]) < 0)
            return 3;
    }
    return write(STDOUT_FILENO, records, sizeof(records)) == sizeof(records) ? 0 : 4;
}
