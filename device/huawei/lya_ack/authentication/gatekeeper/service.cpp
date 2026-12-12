// SPDX-License-Identifier: Apache-2.0

#include <aidl/android/hardware/gatekeeper/BnGatekeeper.h>
#include <android-base/logging.h>
#include <android/binder_manager.h>
#include <android/binder_process.h>
#include <dlfcn.h>
#include <loader.h>
#include <endian.h>
#include <gatekeeper/password_handle.h>
#include <hardware/gatekeeper.h>
#include <hardware/hw_auth_token.h>

#include <cstdlib>
#include <cstring>
#include <limits>
#include <memory>

namespace {

namespace gk = aidl::android::hardware::gatekeeper;
namespace km = aidl::android::hardware::security::keymint;
using ndk::ScopedAStatus;
using Bytes = std::vector<uint8_t>;
using PasswordHandle = gatekeeper::password_handle_t;

constexpr char kStockModule[] = "gatekeeper.kirin980.so";
constexpr char kInstance[] = "android.hardware.gatekeeper.IGatekeeper/default";
// This stock module allocates output buffers with malloc.
using StockBuffer = std::unique_ptr<uint8_t, decltype(&std::free)>;

const uint8_t* optionalData(const Bytes& data) { return data.empty() ? nullptr : data.data(); }

bool validCredential(const Bytes& data) {
    return !data.empty() && data.size() <= std::numeric_limits<uint32_t>::max();
}

ScopedAStatus error(int32_t code = gk::IGatekeeper::ERROR_GENERAL_FAILURE) {
    return ScopedAStatus::fromServiceSpecificError(code);
}

ScopedAStatus deleteStatus(int result) { return result == 0 ? ScopedAStatus::ok() : error(); }

class Gatekeeper final : public gk::BnGatekeeper {
  public:
    explicit Gatekeeper(gatekeeper_device_t* device) : device_(device) {}

    ScopedAStatus enroll(int32_t uid, const Bytes& currentHandle, const Bytes& currentPassword,
                         const Bytes& desiredPassword,
                         gk::GatekeeperEnrollResponse* response) override {
        *response = {};
        if (uid < 0 || !validCredential(desiredPassword) ||
            currentHandle.empty() != currentPassword.empty() ||
            (!currentHandle.empty() && (currentHandle.size() != sizeof(PasswordHandle) ||
                                        !validCredential(currentPassword)))) {
            return error();
        }

        uint8_t* raw = nullptr;
        uint32_t size = 0;
        const int result =
            device_->enroll(device_, uid, optionalData(currentHandle), currentHandle.size(),
                            optionalData(currentPassword), currentPassword.size(),
                            desiredPassword.data(), desiredPassword.size(), &raw, &size);
        if (result > 0) {
            response->statusCode = ERROR_RETRY_TIMEOUT;
            response->timeoutMs = result;
            return ScopedAStatus::ok();
        }
        StockBuffer handle(raw, std::free);
        if (result < 0 || !handle || size != sizeof(PasswordHandle)) {
            return error();
        }

        PasswordHandle enrolled;
        std::memcpy(&enrolled, handle.get(), sizeof(enrolled));
        if (enrolled.user_id == 0) {
            return error();
        }
        response->statusCode = STATUS_OK;
        response->secureUserId = enrolled.user_id;
        response->data.assign(handle.get(), handle.get() + size);
        return ScopedAStatus::ok();
    }

    ScopedAStatus verify(int32_t uid, int64_t challenge, const Bytes& enrolledHandle,
                         const Bytes& password, gk::GatekeeperVerifyResponse* response) override {
        *response = {};
        if (uid < 0 || enrolledHandle.size() != sizeof(PasswordHandle) ||
            !validCredential(password)) {
            return error();
        }

        uint8_t* raw = nullptr;
        uint32_t size = 0;
        bool reenroll = false;
        const int result =
            device_->verify(device_, uid, challenge, enrolledHandle.data(), enrolledHandle.size(),
                            password.data(), password.size(), &raw, &size, &reenroll);
        if (result > 0) {
            response->statusCode = ERROR_RETRY_TIMEOUT;
            response->timeoutMs = result;
            return ScopedAStatus::ok();
        }
        StockBuffer token(raw, std::free);
        if (result < 0 || !token || size != sizeof(hw_auth_token_t)) {
            return error();
        }

        hw_auth_token_t hardwareToken;
        std::memcpy(&hardwareToken, token.get(), sizeof(hardwareToken));
        const auto type = be32toh(hardwareToken.authenticator_type);
        PasswordHandle handle;
        std::memcpy(&handle, enrolledHandle.data(), sizeof(handle));
        if (hardwareToken.version != HW_AUTH_TOKEN_VERSION ||
            hardwareToken.challenge != static_cast<uint64_t>(challenge) ||
            hardwareToken.user_id == 0 || hardwareToken.user_id != handle.user_id ||
            type != HW_AUTH_PASSWORD) {
            return error();
        }

        auto& auth = response->hardwareAuthToken;
        auth.challenge = hardwareToken.challenge;
        auth.userId = hardwareToken.user_id;
        auth.authenticatorId = hardwareToken.authenticator_id;
        auth.authenticatorType = static_cast<km::HardwareAuthenticatorType>(type);
        auth.timestamp.milliSeconds = be64toh(hardwareToken.timestamp);
        auth.mac.assign(hardwareToken.hmac, hardwareToken.hmac + sizeof(hardwareToken.hmac));
        response->statusCode = reenroll ? STATUS_REENROLL : STATUS_OK;
        return ScopedAStatus::ok();
    }

    ScopedAStatus deleteUser(int32_t uid) override {
        if (uid < 0) {
            return error();
        }
        if (!device_->delete_user) {
            return error(ERROR_NOT_IMPLEMENTED);
        }
        return deleteStatus(device_->delete_user(device_, uid));
    }

    ScopedAStatus deleteAllUsers() override {
        if (!device_->delete_all_users) {
            return error(ERROR_NOT_IMPLEMENTED);
        }
        return deleteStatus(device_->delete_all_users(device_));
    }

  private:
    gatekeeper_device_t* const device_;
};

}  // namespace

int main() {
    void* library = lya::trustedcore::loadHal(kStockModule);
    if (!library) {
        return EXIT_FAILURE;
    }
    const auto* module =
        static_cast<const hw_module_t*>(dlsym(library, HAL_MODULE_INFO_SYM_AS_STR));
    if (!module || module->tag != HARDWARE_MODULE_TAG ||
        module->module_api_version != GATEKEEPER_MODULE_API_VERSION_0_1 || !module->id ||
        std::strcmp(module->id, GATEKEEPER_HARDWARE_MODULE_ID) != 0 || !module->methods ||
        !module->methods->open) {
        LOG(ERROR) << "Invalid Huawei Gatekeeper module";
        dlclose(library);
        return EXIT_FAILURE;
    }

    gatekeeper_device_t* device = nullptr;
    const int result = gatekeeper_open(module, &device);
    if (result != 0 || !device || !device->common.close || !device->enroll || !device->verify) {
        LOG(ERROR) << "Cannot open Huawei TrustedCore Gatekeeper: " << result;
        if (result == 0 && device && device->common.close) {
            gatekeeper_close(device);
        }
        dlclose(library);
        return EXIT_FAILURE;
    }

    // The EMUI module shares one TrustedCore context across calls.
    ABinderProcess_setThreadPoolMaxThreadCount(0);
    auto service = ndk::SharedRefBase::make<Gatekeeper>(device);
    if (AServiceManager_addService(service->asBinder().get(), kInstance) == STATUS_OK) {
        ABinderProcess_joinThreadPool();
    } else {
        LOG(ERROR) << "Cannot register Huawei AIDL Gatekeeper";
    }

    gatekeeper_close(device);
    dlclose(library);
    return EXIT_FAILURE;
}
