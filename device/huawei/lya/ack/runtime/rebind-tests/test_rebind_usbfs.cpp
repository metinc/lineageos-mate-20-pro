// SPDX-License-Identifier: Apache-2.0
// Guest-only USB host test for dummy_hcd. NEVER included in the phone initramfs.
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <linux/usbdevice_fs.h>
#include <openssl/pem.h>
#include <openssl/rsa.h>
#include <openssl/digest.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <time.h>
#include <unistd.h>

static constexpr uint32_t CNXN = 0x4e584e43, AUTH = 0x48545541, OPEN = 0x4e45504f;
static constexpr uint32_t OKAY = 0x59414b4f, WRTE = 0x45545257, CLSE = 0x45534c43;
static int usb = -1, kmsg = -1, kernel_events = -1;
static unsigned endpoint_in, endpoint_out, adb_interface;
static void report(const char* message) {
    dprintf(2, "LYA_USB_TEST %s\n", message);
    if (kmsg >= 0) dprintf(kmsg, "<5>LYA_USB_TEST %s\n", message);
}
[[noreturn]] static void fail(const char* reason) {
    char text[256];
    snprintf(text, sizeof(text), "FAIL %s errno=%d (%s)", reason, errno, strerror(errno));
    report(text);
    _exit(1);
}
static void ensure(bool condition, const char* reason) { if (!condition) fail(reason); }
static void delay() { struct timespec t = {0, 100000000}; nanosleep(&t, nullptr); }
static bool read_file(const char* path, char* out, size_t size) {
    int fd = open(path, O_RDONLY | O_CLOEXEC);
    if (fd < 0) return false;
    ssize_t count = read(fd, out, size - 1);
    close(fd);
    if (count < 0) return false;
    out[count] = 0;
    while (count && (out[count-1] == '\n' || out[count-1] == '\r')) out[--count] = 0;
    return true;
}
// Observe completion, rather than treating a still-present usbfs address as ready.
// This reads the real supervisor's cumulative readback-confirmed bind counter.
static void wait_rebind(unsigned expected) {
    bool observed = false;
    unsigned stable = 0;
    for (unsigned tick = 0; tick < 200; ++tick) {
        char event[8192];
        while (true) {
            ssize_t count = read(kernel_events, event, sizeof(event) - 1);
            if (count < 0 && errno == EAGAIN) break;
            ensure(count > 0, "read kernel rebind completion event");
            event[count] = 0;
            const char* marker = strstr(event, "FunctionFS UDC binding restored; reconnect=");
            if (marker) {
                marker += strlen("FunctionFS UDC binding restored; reconnect=");
                unsigned counter = static_cast<unsigned>(strtoul(marker, nullptr, 10));
                ensure(counter <= expected, "unexpected additional supervisor rebind");
                if (counter == expected) observed = true;
            }
        }
        char ready[32], bound[64], state[64];
        bool configured = observed &&
            read_file("/sys/kernel/config/usb_gadget/lya_ack/functions/ffs.adb/ready", ready, sizeof(ready)) &&
            !strcmp(ready, "1") &&
            read_file("/sys/kernel/config/usb_gadget/lya_ack/UDC", bound, sizeof(bound)) &&
            !strcmp(bound, "dummy_udc.0") &&
            read_file("/sys/class/udc/dummy_udc.0/state", state, sizeof(state)) &&
            !strcmp(state, "configured");
        stable = configured ? stable + 1 : 0;
        if (stable == 10) {
            char message[128];
            snprintf(message, sizeof(message), "REBIND_COMPLETED %u real-counter stable-configured-1000ms", expected);
            report(message);
            return;
        }
        delay();
    }
    fail("20s budget waiting for observed rebind and stable configured transport");
}
static int find_device() {
    DIR* devices = opendir("/sys/bus/usb/devices");
    if (!devices) return -1;
    int result = -1;
    while (struct dirent* ent = readdir(devices)) {
        char path[512], value[128];
        snprintf(path, sizeof(path), "/sys/bus/usb/devices/%s/idVendor", ent->d_name);
        if (!read_file(path, value, sizeof(value)) || strcmp(value, "18d1")) continue;
        snprintf(path, sizeof(path), "/sys/bus/usb/devices/%s/idProduct", ent->d_name);
        if (!read_file(path, value, sizeof(value)) || strcmp(value, "4ee7")) continue;
        snprintf(path, sizeof(path), "/sys/bus/usb/devices/%s/serial", ent->d_name);
        if (!read_file(path, value, sizeof(value)) || strcmp(value, LYA_DIAGNOSTIC_SERIAL)) continue;
        snprintf(path, sizeof(path), "/sys/bus/usb/devices/%s/busnum", ent->d_name);
        if (!read_file(path, value, sizeof(value))) continue;
        int bus = atoi(value);
        snprintf(path, sizeof(path), "/sys/bus/usb/devices/%s/devnum", ent->d_name);
        if (!read_file(path, value, sizeof(value))) continue;
        int dev = atoi(value);
        snprintf(path, sizeof(path), "/sys/bus/usb/devices/%s/descriptors", ent->d_name);
        int desc = open(path, O_RDONLY | O_CLOEXEC);
        if (desc < 0) continue;
        unsigned char descriptors[4096];
        ssize_t length = read(desc, descriptors, sizeof(descriptors));
        close(desc);
        endpoint_in = endpoint_out = 0;
        bool adb = false;
        for (ssize_t offset = 0; length >= 2 && offset < length - 1;) {
            unsigned size = descriptors[offset];
            if (size < 2 || size > static_cast<unsigned>(length - offset)) break;
            const unsigned char* d = descriptors + offset;
            if (d[1] == 4 && size >= 9) {
                adb = d[5] == 255 && d[6] == 66 && d[7] == 1 && d[3] == 0;
                if (adb) adb_interface = d[2];
            } else if (adb && d[1] == 5 && size >= 7 && (d[3] & 3) == 2) {
                if (d[2] & 0x80) endpoint_in = d[2];
                else endpoint_out = d[2];
            }
            offset += size;
        }
        if (!endpoint_in || !endpoint_out) continue;
        snprintf(path, sizeof(path), "/dev/bus/usb/%03d/%03d", bus, dev);
        result = open(path, O_RDWR | O_CLOEXEC);
        if (result >= 0) break;
    }
    closedir(devices);
    return result;
}
static void bulk(unsigned endpoint, void* data, unsigned size) {
    struct usbdevfs_bulktransfer transfer = {};
    transfer.ep = endpoint;
    transfer.len = size;
    transfer.timeout = 10000;
    transfer.data = data;
    int count = ioctl(usb, USBDEVFS_BULK, &transfer);
    ensure(count == static_cast<int>(size), "USB bulk length or timeout");
}
struct Header { uint32_t command, arg0, arg1, length, checksum, magic; };
static_assert(sizeof(Header) == 24);
struct Packet { Header header; unsigned char payload[4096]; };
static uint32_t checksum(const void* data, size_t size) {
    uint32_t sum = 0;
    for (size_t i = 0; i < size; ++i) sum += static_cast<const unsigned char*>(data)[i];
    return sum;
}
static void send(uint32_t command, uint32_t arg0, uint32_t arg1, const void* data, size_t size) {
    ensure(size <= 4096, "oversize host message");
    Header header = {command, arg0, arg1, static_cast<uint32_t>(size), checksum(data, size), command ^ ~0u};
    // ADB USB writes header and payload separately, never a stream-coalesced transfer.
    bulk(endpoint_out, &header, sizeof(header));
    if (size) bulk(endpoint_out, const_cast<void*>(data), size);
}
static Packet receive() {
    Packet p = {};
    bulk(endpoint_in, &p.header, sizeof(p.header));
    ensure(p.header.magic == (p.header.command ^ ~0u) && p.header.length <= sizeof(p.payload), "ADB header");
    if (p.header.length) bulk(endpoint_in, p.payload, p.header.length);
    ensure(p.header.checksum == checksum(p.payload, p.header.length), "ADB checksum");
    return p;
}
static void signature(const Packet& challenge, const char* key_path) {
    ensure(challenge.header.command == AUTH && challenge.header.arg0 == 1 && challenge.header.length == 20,
           "expected AUTH token, not an unauthenticated CNXN");
    BIO* bio = BIO_new_file(key_path, "r");
    ensure(bio, "open disposable test key");
    EVP_PKEY* key = PEM_read_bio_PrivateKey(bio, nullptr, nullptr, nullptr);
    BIO_free(bio);
    ensure(key, "parse disposable test key");
    RSA* rsa = EVP_PKEY_get1_RSA(key);
    ensure(rsa && RSA_size(rsa) == 256, "test RSA-2048");
    unsigned char sig[256];
    unsigned length = 0;
    ensure(RSA_sign(NID_sha1, challenge.payload, 20, sig, &length, rsa) && length == sizeof(sig), "RSA sign");
    RSA_free(rsa);
    EVP_PKEY_free(key);
    send(AUTH, 2, 0, sig, length);
}
static void exercise_session(unsigned round) {
    char stage[128];
    snprintf(stage, sizeof(stage), "REBIND_ROUND %u START", round); report(stage);
    kmsg = open("/dev/kmsg", O_WRONLY | O_CLOEXEC);
    char udc[64];
    ensure(read_file("/etc/lya-udc", udc, sizeof(udc)) && !strcmp(udc, "dummy_udc.0"), "dummy-only UDC gate");
    for (int i = 0; i < 200 && usb < 0; ++i) { usb = find_device(); if (usb < 0) delay(); }
    ensure(usb >= 0, "enumerated diagnostic USB device");
    int interface = adb_interface;
    ensure(!ioctl(usb, USBDEVFS_CLAIMINTERFACE, &interface), "claim ADB interface");
    report("USB enumerated and interface claimed");
    const char banner[] = "host::features=shell_v2;";
    send(CNXN, 0x01000000, 4096, banner, sizeof(banner));
    Packet p = receive();
    ensure(p.header.command == AUTH && p.header.arg0 == 1 && p.header.length == 20, "authentication required");
    unsigned char bad[256] = {};
    send(AUTH, 2, 0, bad, sizeof(bad));
    p = receive();
    ensure(p.header.command == AUTH && p.header.arg0 == 1, "invalid signature rejected");
    report("invalid RSA signature rejected");
    signature(p, "/test/untrusted.pem");
    p = receive();
    ensure(p.header.command == AUTH && p.header.arg0 == 1, "unknown host signature rejected");
    report("valid signature from untrusted disposable key rejected");
    signature(p, "/test/trusted.pem");
    p = receive();
    ensure(p.header.command == CNXN, "trusted signature accepted");
    report("trusted disposable key authenticated by unchanged adbd");
    snprintf(stage, sizeof(stage), "REBIND_ROUND %u AUTHENTICATED", round); report(stage);
    const char command[] = "shell,v2,raw:id; cat /proc/self/attr/current; /system/bin/lya-property-test --verify; /system/bin/lya-socket-probe --inherited; printf ACK_USB_SHELL_OK";
    send(OPEN, 1, 0, command, sizeof(command));
    p = receive();
    ensure(p.header.command == OKAY && p.header.arg1 == 1, "authenticated shell opened");
    uint32_t remote = p.header.arg0;
    unsigned char framed[65536] = {};
    size_t used = 0;
    bool closed = false;
    for (int i = 0; i < 100; ++i) {
        p = receive();
        ensure(p.header.arg0 == remote && p.header.arg1 == 1, "shell stream IDs");
        if (p.header.command == CLSE) {
            send(CLSE, 1, remote, nullptr, 0);
            closed = true;
            break;
        }
        ensure(p.header.command == WRTE && used + p.header.length <= sizeof(framed), "shell write bounded");
        memcpy(framed + used, p.payload, p.header.length);
        used += p.header.length;
        send(OKAY, 1, remote, nullptr, 0);
    }
    ensure(closed, "shell stream closed");
    char output[65536] = {};
    size_t output_used = 0, offset = 0;
    bool exit_ok = false;
    while (offset < used) {
        ensure(used - offset >= 5, "complete shell-v2 header");
        unsigned stream = framed[offset];
        uint32_t length;
        memcpy(&length, framed + offset + 1, sizeof(length));
        offset += 5;
        ensure(length <= used - offset, "complete shell-v2 payload");
        if (stream == 1 || stream == 2) {
            ensure(output_used + length < sizeof(output), "shell output bounded");
            memcpy(output + output_used, framed + offset, length);
            output_used += length;
        } else if (stream == 3) exit_ok = length == 1 && framed[offset] == 0;
        else fail("unexpected shell-v2 stream");
        offset += length;
    }
    // SELinux procattr/current includes its terminating NUL in a read().
    // Preserve later shell output for textual evidence instead of truncating it.
    for (size_t i = 0; i < output_used; ++i) if (!output[i]) output[i] = '\n';
    report(output);
    ensure(exit_ok && strstr(output, "uid=0(root)") && strstr(output, "kernel") &&
           strstr(output, "LYA_PROPERTIES_ACTUAL_RECOVERY_LIBC_OK") &&
           strstr(output, "LYA_SOCKET_FILTER_EXEC_INHERITANCE_OK") && strstr(output, "ACK_USB_SHELL_OK"),
           "root shell, real initial SELinux SID, secure properties and clean exit");
    snprintf(stage, sizeof(stage), "REBIND_ROUND %u ROOT_SHELL", round); report(stage);
    if (round < 6) {
        report("REBIND_REQUEST USBDEVFS_RESET host reconnect");
        if (kernel_events < 0) {
            kernel_events = open("/dev/kmsg", O_RDONLY | O_NONBLOCK | O_CLOEXEC);
            ensure(kernel_events >= 0, "open actual kernel event stream");
        }
        ensure(lseek(kernel_events, 0, SEEK_END) >= 0, "start reset event window");
        ensure(!ioctl(usb, USBDEVFS_RESET, nullptr), "dummy host USB reset");
        snprintf(stage, sizeof(stage), "REBIND_RESET_SUCCEEDED %u", round); report(stage);
        close(usb); usb = -1;
        wait_rebind(round);
    } else {
        ensure(!ioctl(usb, USBDEVFS_RELEASEINTERFACE, &interface), "release interface");
        close(usb); usb = -1;
        report("PASS USBFS/FunctionFS descriptors+enumeration RSA-invalid/unknown-rejected trusted-auth root-shell getcon properties inherited-socket-filter");
        report("REBIND_TEST PASS six authenticated sessions five host USB resets");
    }
    close(kmsg); kmsg = -1;
}
int main() {
    for (unsigned round = 1; round <= 6; ++round) exercise_session(round);
    return 0;
}
