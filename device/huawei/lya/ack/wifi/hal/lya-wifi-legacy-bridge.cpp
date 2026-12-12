// SPDX-License-Identifier: Apache-2.0
// Experimental Android 17 adapter: never pass the new table to the older HAL.
#include <dlfcn.h>
#include <pthread.h>
#include <hardware_legacy/wifi_hal.h>

namespace {
#ifndef LYA_REFERENCE_HAL_PATH
#define LYA_REFERENCE_HAL_PATH "/vendor/lib64/lya-wifi/libwifi-hal-reference.so"
#endif
constexpr char kReferenceHal[] = LYA_REFERENCE_HAL_PATH;
pthread_once_t load_once = PTHREAD_ONCE_INIT;
void *reference;

void load_reference() {
    reference = dlopen(kReferenceHal, RTLD_NOW | RTLD_LOCAL);
}

template <typename T>
bool resolve(T *target, const char *name) {
    void *address = dlsym(reference, name);
    if (!address) return false;
    *target = reinterpret_cast<T>(address);
    return true;
}
}  // namespace

extern "C" wifi_error init_wifi_vendor_hal_func_table(wifi_hal_fn *table) {
    if (!table) return WIFI_ERROR_INVALID_ARGS;
    pthread_once(&load_once, load_reference);
    if (!reference) return WIFI_ERROR_NOT_AVAILABLE;

    // Resolve the required operations first; do not partially update the
    // caller's table if a reference symbol is absent. AIDL pre-populates all
    // other entries with unsupported stubs before calling this function.
    wifi_hal_fn candidate = *table;
    if (!resolve(&candidate.wifi_initialize, "wifi_initialize") ||
        !resolve(&candidate.wifi_wait_for_driver_ready, "wifi_wait_for_driver_ready") ||
        !resolve(&candidate.wifi_cleanup, "wifi_cleanup") ||
        !resolve(&candidate.wifi_event_loop, "wifi_event_loop") ||
        !resolve(&candidate.wifi_get_ifaces, "wifi_get_ifaces") ||
        !resolve(&candidate.wifi_get_iface_name, "wifi_get_iface_name") ||
        !resolve(&candidate.wifi_get_supported_feature_set, "wifi_get_supported_feature_set") ||
        !resolve(&candidate.wifi_get_valid_channels, "wifi_get_valid_channels") ||
        !resolve(&candidate.wifi_set_country_code, "wifi_set_country_code")) {
        return WIFI_ERROR_NOT_AVAILABLE;
    }
    *table = candidate;
    return WIFI_SUCCESS;
}
