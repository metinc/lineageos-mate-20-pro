// SPDX-License-Identifier: Apache-2.0

#include <android-base/logging.h>
#include <android/binder_manager.h>
#include <android/binder_process.h>
#include <keymasterV4_1/Keymaster3.h>
#include <km_compat.h>

#include <algorithm>
#include <cstdlib>
#include <string>

namespace {

namespace km = aidl::android::hardware::security::keymint;
namespace legacy = android::hardware::keymaster::V4_1;
using android::sp;
using Bytes = std::vector<uint8_t>;

constexpr char kInstance[] = "android.hardware.security.keymint.IKeyMintDevice/default";

ScopedAStatus failure(km::ErrorCode code) {
    return ScopedAStatus::fromServiceSpecificError(static_cast<int32_t>(code));
}

bool requiresHardwareEnforcement(km::Tag tag) {
    switch (tag) {
        case km::Tag::USER_SECURE_ID:
        case km::Tag::USER_AUTH_TYPE:
        case km::Tag::AUTH_TIMEOUT:
        case km::Tag::MAX_USES_PER_BOOT:
        case km::Tag::ROLLBACK_RESISTANCE:
        case km::Tag::BOOTLOADER_ONLY:
            return true;
        default:
            return false;
    }
}

bool hasUnsupportedAuthorization(const std::vector<KeyParameter>& params) {
    return std::any_of(params.begin(), params.end(), [](const KeyParameter& param) {
        switch (param.tag) {
            case km::Tag::EARLY_BOOT_ONLY:
            case km::Tag::TRUSTED_USER_PRESENCE_REQUIRED:
            case km::Tag::TRUSTED_CONFIRMATION_REQUIRED:
            case km::Tag::UNLOCKED_DEVICE_REQUIRED:
            case km::Tag::IDENTITY_CREDENTIAL_KEY:
            case km::Tag::DEVICE_UNIQUE_ATTESTATION:
            case km::Tag::STORAGE_KEY:
                return true;
            default:
                return false;
        }
    });
}

std::vector<KeyParameter> huaweiCreationParameters(const std::vector<KeyParameter>& params,
                                                   km::Algorithm affectedAlgorithm) {
    const auto algorithm = std::find_if(params.begin(), params.end(), [](const KeyParameter& param) {
        return param.tag == km::Tag::ALGORITHM;
    });
    using AlgorithmValue = km::KeyParameterValue::Tag;
    if (algorithm == params.end() || algorithm->value.getTag() != AlgorithmValue::algorithm ||
        algorithm->value.get<AlgorithmValue::algorithm>() != affectedAlgorithm) {
        return params;
    }

    // Keystore2 supplies this metadata for AIDL KeyMint and stores its own creation date.
    // Huawei Keymaster 3.0 rejects it on AES import and HMAC generation.
    auto legacyParams = params;
    legacyParams.erase(std::remove_if(legacyParams.begin(), legacyParams.end(),
                                      [](const KeyParameter& param) {
                                          return param.tag == km::Tag::CREATION_DATETIME;
                                      }),
                       legacyParams.end());
    return legacyParams;
}

class HuaweiKeyMint final : public KeyMintDevice {
  public:
    explicit HuaweiKeyMint(sp<legacy::support::Keymaster> device)
        : KeyMintDevice(std::move(device), km::SecurityLevel::TRUSTED_ENVIRONMENT) {}

    ScopedAStatus generateKey(const std::vector<KeyParameter>& params,
                              const std::optional<AttestationKey>& attestationKey,
                              KeyCreationResult* result) override {
        if (hasUnsupportedAuthorization(params)) {
            return failure(km::ErrorCode::UNSUPPORTED_TAG);
        }
        if (attestationKey) {
            return failure(km::ErrorCode::UNIMPLEMENTED);
        }
        auto legacyParams = huaweiCreationParameters(params, km::Algorithm::HMAC);
        return validateCreation(KeyMintDevice::generateKey(legacyParams, attestationKey, result),
                                params, result);
    }

    ScopedAStatus importKey(const std::vector<KeyParameter>& params, KeyFormat format,
                            const Bytes& key, const std::optional<AttestationKey>& attestationKey,
                            KeyCreationResult* result) override {
        if (hasUnsupportedAuthorization(params)) {
            return failure(km::ErrorCode::UNSUPPORTED_TAG);
        }
        if (attestationKey) {
            return failure(km::ErrorCode::UNIMPLEMENTED);
        }
        auto legacyParams = huaweiCreationParameters(params, km::Algorithm::AES);
        return validateCreation(
            KeyMintDevice::importKey(legacyParams, format, key, attestationKey, result), params,
            result);
    }

    ScopedAStatus earlyBootEnded() override { return failure(km::ErrorCode::UNIMPLEMENTED); }

    ScopedAStatus deviceLocked(bool, const std::optional<TimeStampToken>&) override {
        return failure(km::ErrorCode::UNIMPLEMENTED);
    }

    ScopedAStatus convertStorageKeyToEphemeral(const Bytes&, Bytes*) override {
        return failure(km::ErrorCode::UNIMPLEMENTED);
    }

  private:
    ScopedAStatus validateCreation(ScopedAStatus status, const std::vector<KeyParameter>& params,
                                   KeyCreationResult* result) {
        if (!status.isOk()) {
            return status;
        }
        const auto& characteristics = result->keyCharacteristics;
        const auto tee = std::find_if(
            characteristics.begin(), characteristics.end(), [](const KeyCharacteristics& entry) {
                return entry.securityLevel == km::SecurityLevel::TRUSTED_ENVIRONMENT;
            });
        if (!result->keyBlob.empty() && tee != characteristics.end() &&
            hasHardwareAuthorizations(tee->authorizations, params)) {
            return status;
        }
        if (!result->keyBlob.empty()) {
            auto cleanup = deleteKey(result->keyBlob);
            if (!cleanup.isOk()) {
                LOG(WARNING) << "Huawei Keymaster could not delete a rejected key";
            }
        }
        *result = {};
        return failure(km::ErrorCode::UNSUPPORTED_TAG);
    }

    static bool hasHardwareAuthorizations(const std::vector<KeyParameter>& enforced,
                                          const std::vector<KeyParameter>& requested) {
        const bool hasAlgorithm =
            std::any_of(enforced.begin(), enforced.end(),
                        [](const KeyParameter& param) { return param.tag == km::Tag::ALGORITHM; });
        return hasAlgorithm &&
               std::all_of(requested.begin(), requested.end(), [&](const KeyParameter& param) {
                   return !requiresHardwareEnforcement(param.tag) ||
                          std::find(enforced.begin(), enforced.end(), param) != enforced.end();
               });
    }
};

}  // namespace

int main() {
    auto keymaster = legacy::support::IKeymaster3Device::tryGetService(std::string("default"));
    if (!keymaster || !keymaster->isRemote()) {
        LOG(ERROR) << "Huawei Keymaster HwBinder service is unavailable";
        return EXIT_FAILURE;
    }
    auto backend = sp<legacy::support::Keymaster3>::make(keymaster, "default");
    if (backend->halVersion().securityLevel != legacy::SecurityLevel::TRUSTED_ENVIRONMENT) {
        LOG(ERROR) << "Huawei Keymaster did not report a trusted environment";
        return EXIT_FAILURE;
    }

    // Serialise requests from Keystore.
    ABinderProcess_setThreadPoolMaxThreadCount(0);
    auto service = ndk::SharedRefBase::make<HuaweiKeyMint>(std::move(backend));
    if (AServiceManager_addService(service->asBinder().get(), kInstance) != STATUS_OK) {
        LOG(ERROR) << "Cannot register Huawei KeyMint";
        return EXIT_FAILURE;
    }
    ABinderProcess_joinThreadPool();
    return EXIT_FAILURE;
}
