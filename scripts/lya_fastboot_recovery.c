/* SPDX-License-Identifier: GPL-2.0 */
/* Pinned LYA lab helper. Sends only get-bootinfo and Huawei's recovery reboot.
 * No downloads, flashes, erases, USB resets or kernel-driver detachment.
 * Firmware dispatch consumes six bytes of "reboot"; its recovery branch
 * compares the suffix to "recovery" (without '-' or ':'). See the local
 * fastboot-recovery-path report before using this nonstandard command.
 */
#include <libusb.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static int command(libusb_device_handle *handle, unsigned char epout,
                   unsigned char epin, const char *cmd, int *unlocked)
{
    unsigned char response[65];
    int transferred = 0, rc;
    printf("TX %s\n", cmd); fflush(stdout);
    rc = libusb_bulk_transfer(handle, epout, (unsigned char *)cmd,
                             (int)strlen(cmd), &transferred, 8000);
    if (rc || transferred != (int)strlen(cmd)) {
        fprintf(stderr, "Command transfer failed: %s (%d bytes)\n",
                libusb_error_name(rc), transferred);
        return 1;
    }
    for (int i = 0; i < 16; i++) {
        rc = libusb_bulk_transfer(handle, epin, response, 64, &transferred, 8000);
        if (rc || transferred < 4) {
            fprintf(stderr, "Response unavailable: %s (%d bytes)\n",
                    libusb_error_name(rc), transferred);
            return 1;
        }
        response[transferred] = 0;
        printf("RX %s\n", response); fflush(stdout);
        if (!memcmp(response, "INFO", 4)) {
            if (unlocked && strstr((char *)response + 4, "unlocked"))
                *unlocked = 1;
            continue;
        }
        if (!memcmp(response, "OKAY", 4)) return 0;
        /* FAIL, DATA, malformed and unexpected responses stop here. */
        return 1;
    }
    fprintf(stderr, "Too many informational responses\n");
    return 1;
}

int main(int argc, char **argv)
{
    int reboot = argc == 2 && !strcmp(argv[1], "--recovery");
    if (!(argc == 2 && (!strcmp(argv[1], "--check") || reboot))) {
        fprintf(stderr, "Usage: %s --check | --recovery\n", argv[0]);
        return 2;
    }
    const char *expected_serial = getenv("LYA_REFERENCE_SERIAL");
    if (!expected_serial || !*expected_serial) {
        fprintf(stderr, "Set LYA_REFERENCE_SERIAL before opening the phone.\n");
        return 2;
    }
    libusb_context *ctx = NULL;
    libusb_device **devices = NULL;
    libusb_device_handle *handle = NULL;
    struct libusb_config_descriptor *cfg = NULL;
    int iface = -1, matches = 0, result = 1, claimed = 0;
    unsigned char epin = 0, epout = 0;
    if (libusb_init(&ctx)) return 1;
    ssize_t n = libusb_get_device_list(ctx, &devices);
    if (n < 0) goto done;
    for (ssize_t i = 0; i < n; i++) {
        struct libusb_device_descriptor desc;
        libusb_device_handle *candidate = NULL;
        unsigned char serial[128];
        if (libusb_get_device_descriptor(devices[i], &desc) ||
            desc.idVendor != 0x18d1 || desc.idProduct != 0xd00d)
            continue;
        if (libusb_open(devices[i], &candidate)) continue;
        int len = libusb_get_string_descriptor_ascii(candidate, desc.iSerialNumber,
                                                     serial, sizeof(serial)-1);
        if (len < 0) { libusb_close(candidate); continue; }
        serial[len] = 0;
        if (strcmp((char *)serial, expected_serial)) {
            libusb_close(candidate); continue;
        }
        matches++;
        if (handle) libusb_close(candidate); else handle = candidate;
    }
    if (matches != 1) {
        fprintf(stderr, "Expected exactly one pinned LYA Fastboot device; found %d\n", matches);
        goto done;
    }
    if (libusb_get_active_config_descriptor(libusb_get_device(handle), &cfg)) goto done;
    int interfaces = 0;
    for (int i = 0; i < cfg->bNumInterfaces; i++) {
        const struct libusb_interface *entry = &cfg->interface[i];
        for (int j = 0; j < entry->num_altsetting; j++) {
            const struct libusb_interface_descriptor *alt = &entry->altsetting[j];
            if (alt->bAlternateSetting || alt->bInterfaceClass != 0xff ||
                alt->bInterfaceSubClass != 0x42 || alt->bInterfaceProtocol != 3 ||
                alt->bNumEndpoints != 2) continue;
            unsigned char in = 0, out = 0;
            for (int k = 0; k < alt->bNumEndpoints; k++) {
                const struct libusb_endpoint_descriptor *ep = &alt->endpoint[k];
                if ((ep->bmAttributes & 3) != LIBUSB_TRANSFER_TYPE_BULK) continue;
                if (ep->bEndpointAddress & LIBUSB_ENDPOINT_IN) in=ep->bEndpointAddress;
                else out=ep->bEndpointAddress;
            }
            if (in && out) { interfaces++; iface=alt->bInterfaceNumber; epin=in; epout=out; }
        }
    }
    if (interfaces != 1 || libusb_claim_interface(handle, iface)) goto done;
    claimed = 1;
    int unlocked = 0;
    if (command(handle, epout, epin, "oem get-bootinfo", &unlocked) || !unlocked) goto done;
    printf("Pinned serial and unlocked state verified\n");
    result = reboot ? command(handle, epout, epin, "rebootrecovery", NULL) : 0;
done:
    if (claimed) libusb_release_interface(handle, iface);
    if (cfg) libusb_free_config_descriptor(cfg);
    if (handle) libusb_close(handle);
    if (devices) libusb_free_device_list(devices, 1);
    libusb_exit(ctx);
    return result;
}
