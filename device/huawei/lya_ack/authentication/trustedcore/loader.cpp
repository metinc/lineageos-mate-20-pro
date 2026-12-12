// SPDX-License-Identifier: Apache-2.0

#include "loader.h"

#include <android-base/logging.h>
#include <android/dlext.h>
#include <dlfcn.h>

namespace lya::trustedcore {

void* loadHal(const char* module) {
    constexpr char kLibraries[] = "/vendor/lib64/lya-trustedcore-v28";
    // Linkerconfig wires the isolated Huawei libraries directly to the bionic
    // providers. The AIDL process keeps its normal Android 17 dependencies.
    void* loader = dlopen("libdl_android.so", RTLD_NOW | RTLD_LOCAL);
    if (!loader) {
        LOG(ERROR) << "Cannot access the Android linker namespace API: " << dlerror();
        return nullptr;
    }
    using GetNamespace = android_namespace_t* (*)(const char*);
    auto getNamespace = reinterpret_cast<GetNamespace>(dlsym(loader, "android_get_exported_namespace"));
    auto* space = getNamespace ? getNamespace("lya_trustedcore") : nullptr;
    if (!space) {
        LOG(ERROR) << "The Huawei HAL linker namespace is unavailable";
        return nullptr;
    }
    const std::string path = std::string(kLibraries) + "/" + module;
    android_dlextinfo extension{};
    extension.flags = ANDROID_DLEXT_USE_NAMESPACE;
    extension.library_namespace = space;
    void* library = android_dlopen_ext(path.c_str(), RTLD_NOW | RTLD_LOCAL, &extension);
    if (!library) {
        LOG(ERROR) << "Cannot load Huawei HAL " << module << ": " << dlerror();
    }
    return library;
}

}  // namespace lya::trustedcore
