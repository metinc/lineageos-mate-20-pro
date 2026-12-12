// SPDX-License-Identifier: Apache-2.0
#include "Thermal.h"
#include <android/binder_manager.h>
#include <android/binder_process.h>
#include <iostream>
int main() {
    try {
        ABinderProcess_setThreadPoolMaxThreadCount(2);
        auto service = ndk::SharedRefBase::make<lya::Thermal>();
        const std::string instance = std::string(lya::hal::IThermal::descriptor) + "/default";
        if (AServiceManager_addService(service->asBinder().get(), instance.c_str()) != STATUS_OK) return 1;
        ABinderProcess_joinThreadPool();
    } catch (const std::exception& e) {std::cerr << e.what() << '\n'; return 1;}
    return 1;
}
