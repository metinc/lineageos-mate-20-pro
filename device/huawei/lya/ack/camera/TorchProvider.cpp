// SPDX-License-Identifier: Apache-2.0
#include <aidl/android/hardware/camera/common/Status.h>
#include <aidl/android/hardware/camera/device/BnCameraDevice.h>
#include <aidl/android/hardware/camera/provider/BnCameraProvider.h>
#include <android/binder_manager.h>
#include <android/binder_process.h>
#include <fcntl.h>
#include <log/log.h>
#include <system/camera_metadata.h>
#include <unistd.h>

#include <mutex>

#ifdef LYA_CAMERA_CAPTURE
#include <ExternalCameraDevice.h>
#include "LyaCameraZoom.h"

#include <linux/videodev2.h>
#include <sys/ioctl.h>
#include <system/camera_vendor_tags.h>
#include <cstring>
#include <glob.h>
#endif

namespace {

using namespace aidl::android::hardware::camera;
using ndk::ScopedAStatus;

constexpr char kTorchPath[] = "/sys/class/leds/white:torch/torch_mode";
constexpr char kDevice[] = "device@1.1/internal/0";

ScopedAStatus error(common::Status value) {
    return ScopedAStatus::fromServiceSpecificError(static_cast<int32_t>(value));
}

ScopedAStatus unsupported() {
    return error(common::Status::OPERATION_NOT_SUPPORTED);
}

int readTorch() {
    int fd = TEMP_FAILURE_RETRY(open(kTorchPath, O_RDONLY | O_CLOEXEC));
    if (fd < 0) return -1;
    char value;
    ssize_t count = TEMP_FAILURE_RETRY(read(fd, &value, 1));
    close(fd);
    return count == 1 && (value == '0' || value == '1') ? value - '0' : -1;
}

bool writeTorch(bool enabled) {
    int fd = TEMP_FAILURE_RETRY(open(kTorchPath, O_WRONLY | O_CLOEXEC));
    if (fd < 0) return false;
    const char value[] = {enabled ? '1' : '0', '\n'};
    ssize_t count = TEMP_FAILURE_RETRY(write(fd, value, sizeof(value)));
    close(fd);
    return count == sizeof(value) && readTorch() == static_cast<int>(enabled);
}

class TorchDevice : public device::BnCameraDevice {
  public:
    ScopedAStatus getCameraCharacteristics(device::CameraMetadata* result) override {
        std::unique_ptr<camera_metadata_t, decltype(&free_camera_metadata)> metadata(
                allocate_camera_metadata(8, 32), free_camera_metadata);
        const uint8_t facing = ANDROID_LENS_FACING_BACK;
        const uint8_t flash = ANDROID_FLASH_INFO_AVAILABLE_TRUE;
        const uint8_t level = ANDROID_INFO_SUPPORTED_HARDWARE_LEVEL_EXTERNAL;
        const int32_t orientation = 90;
        const int32_t strength = 1;
        const int32_t keys[] = {ANDROID_LENS_FACING, ANDROID_FLASH_INFO_AVAILABLE,
                                ANDROID_INFO_SUPPORTED_HARDWARE_LEVEL, ANDROID_SENSOR_ORIENTATION,
                                ANDROID_FLASH_INFO_STRENGTH_DEFAULT_LEVEL,
                                ANDROID_FLASH_INFO_STRENGTH_MAXIMUM_LEVEL,
                                ANDROID_REQUEST_AVAILABLE_CAPABILITIES};
        if (!metadata ||
            add_camera_metadata_entry(metadata.get(), keys[0], &facing, 1) ||
            add_camera_metadata_entry(metadata.get(), keys[1], &flash, 1) ||
            add_camera_metadata_entry(metadata.get(), keys[2], &level, 1) ||
            add_camera_metadata_entry(metadata.get(), keys[3], &orientation, 1) ||
            add_camera_metadata_entry(metadata.get(), keys[4], &strength, 1) ||
            add_camera_metadata_entry(metadata.get(), keys[5], &strength, 1) ||
            add_camera_metadata_entry(metadata.get(), ANDROID_REQUEST_AVAILABLE_CAPABILITIES,
                                      &flash, 0) ||
            add_camera_metadata_entry(metadata.get(), ANDROID_REQUEST_AVAILABLE_CHARACTERISTICS_KEYS,
                                      keys, std::size(keys))) {
            return error(common::Status::INTERNAL_ERROR);
        }
        auto begin = reinterpret_cast<const uint8_t*>(metadata.get());
        result->metadata.assign(begin, begin + get_camera_metadata_size(metadata.get()));
        return ScopedAStatus::ok();
    }

    ScopedAStatus getResourceCost(common::CameraResourceCost* result) override {
        *result = {};
        return ScopedAStatus::ok();
    }

    ScopedAStatus setTorchMode(bool enabled) override {
        std::lock_guard lock(mutex_);
        if (!writeTorch(enabled)) {
            ALOGE("MP3331 torch write/readback failed");
            return error(common::Status::INTERNAL_ERROR);
        }
        if (callback_) {
            callback_->torchModeStatusChange(kDevice, enabled ? common::TorchModeStatus::AVAILABLE_ON
                                                              : common::TorchModeStatus::AVAILABLE_OFF);
        }
        return ScopedAStatus::ok();
    }

    ScopedAStatus turnOnTorchWithStrengthLevel(int32_t strength) override {
        return strength == 1 ? setTorchMode(true) : error(common::Status::ILLEGAL_ARGUMENT);
    }

    ScopedAStatus getTorchStrengthLevel(int32_t* result) override {
        if (readTorch() < 0) return error(common::Status::INTERNAL_ERROR);
        *result = 1;
        return ScopedAStatus::ok();
    }

    void setCallback(const std::shared_ptr<provider::ICameraProviderCallback>& callback) {
        std::lock_guard lock(mutex_);
        callback_ = callback;
    }

    ScopedAStatus getPhysicalCameraCharacteristics(const std::string&,
                                                     device::CameraMetadata*) override {
        return error(common::Status::ILLEGAL_ARGUMENT);
    }
    ScopedAStatus isStreamCombinationSupported(const device::StreamConfiguration&,
                                                bool* supported) override {
        *supported = false;
        return ScopedAStatus::ok();
    }
    ScopedAStatus open(const std::shared_ptr<device::ICameraDeviceCallback>&,
                        std::shared_ptr<device::ICameraDeviceSession>*) override {
        return unsupported();
    }
    ScopedAStatus openInjectionSession(const std::shared_ptr<device::ICameraDeviceCallback>&,
                                        std::shared_ptr<device::ICameraInjectionSession>*) override {
        return unsupported();
    }
    ScopedAStatus constructDefaultRequestSettings(device::RequestTemplate,
                                                  device::CameraMetadata*) override {
        return unsupported();
    }
    ScopedAStatus isStreamCombinationWithSettingsSupported(const device::StreamConfiguration& config,
                                                            bool* supported) override {
        return isStreamCombinationSupported(config, supported);
    }
    ScopedAStatus getSessionCharacteristics(const device::StreamConfiguration&,
                                            device::CameraMetadata*) override {
        return unsupported();
    }
    ScopedAStatus warmUp() override { return unsupported(); }

  private:
    std::mutex mutex_;
    std::shared_ptr<provider::ICameraProviderCallback> callback_;
};

#ifdef LYA_CAMERA_CAPTURE
using ::android::hardware::camera::device::implementation::ExternalCameraDevice;
using ::android::hardware::camera::external::common::ExternalCameraConfig;

constexpr char kFrontDevice[] = "device@1.1/internal/1";

constexpr char kHuaweiCaptureMetadata[] = "com.huawei.capture.metadata";
constexpr uint32_t kHuaweiIsoState = 0x80000001;
constexpr char kHuaweiCapabilities[] = "com.huawei.device.capabilities";

constexpr struct {
    uint32_t id;
    const char* section;
    const char* name;
    int type;
} kHuaweiTags[] = {
    {lya::camera::kZoomRatio, kHuaweiCaptureMetadata, "zoomRatio", TYPE_FLOAT},
    // Register the optional result key so Huawei clients can receive an absent value.
    {kHuaweiIsoState, kHuaweiCaptureMetadata, "isoState", TYPE_INT32},
    {lya::camera::kZoomCapability, kHuaweiCapabilities, "zoomCapability", TYPE_INT32},
    {lya::camera::kOpticalZoomThreshold, kHuaweiCapabilities, "opticalZoomThreshold", TYPE_BYTE},
};

const vendor_tag_ops_t kHuaweiTagOps = {
    .get_tag_count = [](const vendor_tag_ops_t*) { return static_cast<int>(std::size(kHuaweiTags)); },
    .get_all_tags = [](const vendor_tag_ops_t*, uint32_t* ids) {
        for (const auto& tag : kHuaweiTags) *ids++ = tag.id;
    },
    .get_section_name = [](const vendor_tag_ops_t*, uint32_t id) -> const char* {
        for (const auto& tag : kHuaweiTags) if (tag.id == id) return tag.section;
        return nullptr;
    },
    .get_tag_name = [](const vendor_tag_ops_t*, uint32_t id) -> const char* {
        for (const auto& tag : kHuaweiTags) if (tag.id == id) return tag.name;
        return nullptr;
    },
    .get_tag_type = [](const vendor_tag_ops_t*, uint32_t id) {
        for (const auto& tag : kHuaweiTags) if (tag.id == id) return tag.type;
        return -1;
    },
    .reserved = {},
};

bool supportsOpticalZoom(const std::string& path) {
    int fd = TEMP_FAILURE_RETRY(open(path.c_str(), O_RDWR | O_CLOEXEC));
    if (fd < 0) return false;
    v4l2_input wide{};
    wide.index = lya::camera::kWideInput;
    v4l2_input tele{};
    tele.index = lya::camera::kTeleInput;
    const bool supported = ioctl(fd, VIDIOC_ENUMINPUT, &wide) == 0 &&
                           ioctl(fd, VIDIOC_ENUMINPUT, &tele) == 0;
    close(fd);
    return supported;
}

std::string findCaptureNode(const char* cardName) {
    glob_t nodes{};
    std::string result;
    if (glob("/dev/video*", 0, nullptr, &nodes) == 0) {
        for (size_t i = 0; i < nodes.gl_pathc; i++) {
            const char* path = nodes.gl_pathv[i];
            const int fd = TEMP_FAILURE_RETRY(open(path, O_RDONLY | O_CLOEXEC));
            if (fd < 0) continue;
            v4l2_capability cap{};
            const int status = TEMP_FAILURE_RETRY(ioctl(fd, VIDIOC_QUERYCAP, &cap));
            close(fd);
            if (status == 0 &&
                std::strncmp(reinterpret_cast<const char*>(cap.driver),
                             "lya-hisp200", sizeof(cap.driver)) == 0 &&
                std::strncmp(reinterpret_cast<const char*>(cap.card),
                             cardName, sizeof(cap.card)) == 0) {
                result = path;
                break;
            }
        }
    }
    globfree(&nodes);
    return result;
}

const ExternalCameraConfig& rearCameraConfig(bool opticalZoom) {
    static const auto base = [] {
        auto cfg = ExternalCameraConfig::loadFromCfg();
        cfg.cameraIdOffset = 0;
        cfg.orientation = 90;
        cfg.fpsLimits = {{{1440, 1080}, 30.0}};
        cfg.maxVideoSize = {1440, 1080};
        return cfg;
    }();
    static const auto optical = [] {
        auto cfg = base;
        cfg.opticalZoom = true;
        return cfg;
    }();
    return opticalZoom ? optical : base;
}

const ExternalCameraConfig& frontCameraConfig() {
    static const auto config = [] {
        auto cfg = rearCameraConfig(false);
        cfg.frontFacing = true;
        cfg.orientation = 270;
        cfg.fpsLimits = {{{1280, 960}, 24.0}};
        cfg.maxVideoSize = {1280, 960};
        return cfg;
    }();
    return config;
}

class RearCameraDevice : public ExternalCameraDevice {
  public:
    RearCameraDevice(const std::string& path, const std::shared_ptr<TorchDevice>& torch)
        : ExternalCameraDevice(path, rearCameraConfig(supportsOpticalZoom(path))), torch_(torch) {}

    ScopedAStatus open(const std::shared_ptr<device::ICameraDeviceCallback>& callback,
                       std::shared_ptr<device::ICameraDeviceSession>* session) override {
        if (readTorch() == 1 && !writeTorch(false)) return error(common::Status::INTERNAL_ERROR);
        return ExternalCameraDevice::open(callback, session);
    }

    ScopedAStatus setTorchMode(bool enabled) override { return torch_->setTorchMode(enabled); }
    ScopedAStatus turnOnTorchWithStrengthLevel(int32_t strength) override {
        return torch_->turnOnTorchWithStrengthLevel(strength);
    }
    ScopedAStatus getTorchStrengthLevel(int32_t* strength) override {
        return torch_->getTorchStrengthLevel(strength);
    }

  private:
    std::shared_ptr<TorchDevice> torch_;
};
#endif

class TorchProvider : public provider::BnCameraProvider {
  public:
    TorchProvider() {
#ifdef LYA_CAMERA_CAPTURE
        const auto path = findCaptureNode("LYA IMX600 rear");
        if (!path.empty()) {
            auto camera = ndk::SharedRefBase::make<RearCameraDevice>(path, torch_);
            if (!camera->isInitFailed()) device_ = std::move(camera);
        }
        const auto frontPath = findCaptureNode("LYA IMX576 front");
        if (!frontPath.empty()) {
            auto camera = ndk::SharedRefBase::make<ExternalCameraDevice>(frontPath, frontCameraConfig());
            if (!camera->isInitFailed()) front_ = std::move(camera);
        }
#else
        device_ = torch_;
#endif
    }

#ifdef LYA_CAMERA_CAPTURE
    bool ready() const { return device_ && front_; }
#endif

    ScopedAStatus setCallback(
            const std::shared_ptr<provider::ICameraProviderCallback>& callback) override {
        if (!callback) return error(common::Status::ILLEGAL_ARGUMENT);
        torch_->setCallback(callback);
        return ScopedAStatus::ok();
    }
    ScopedAStatus getVendorTags(std::vector<common::VendorTagSection>* result) override {
        result->clear();
#ifdef LYA_CAMERA_CAPTURE
        for (const char* name : {kHuaweiCaptureMetadata, kHuaweiCapabilities}) {
            common::VendorTagSection section;
            section.sectionName = name;
            for (const auto& tag : kHuaweiTags) {
                if (tag.section != name) continue;
                common::VendorTag entry;
                entry.tagId = static_cast<int32_t>(tag.id);
                entry.tagName = tag.name;
                entry.tagType = static_cast<common::CameraMetadataType>(tag.type);
                section.tags.push_back(std::move(entry));
            }
            result->push_back(std::move(section));
        }
#endif
        return ScopedAStatus::ok();
    }
    ScopedAStatus getCameraIdList(std::vector<std::string>* result) override {
        *result = {kDevice};
#ifdef LYA_CAMERA_CAPTURE
        if (front_) result->push_back(kFrontDevice);
#endif
        return ScopedAStatus::ok();
    }
    ScopedAStatus getCameraDeviceInterface(const std::string& name,
                                          std::shared_ptr<device::ICameraDevice>* result) override {
        if (name == kDevice) {
            *result = device_;
#ifdef LYA_CAMERA_CAPTURE
        } else if (name == kFrontDevice && front_) {
            *result = front_;
#endif
        } else {
            return error(common::Status::ILLEGAL_ARGUMENT);
        }
        return ScopedAStatus::ok();
    }
    ScopedAStatus notifyDeviceStateChange(int64_t) override { return ScopedAStatus::ok(); }
    ScopedAStatus getConcurrentCameraIds(
            std::vector<provider::ConcurrentCameraIdCombination>* result) override {
        result->clear();
        return ScopedAStatus::ok();
    }
    ScopedAStatus isConcurrentStreamCombinationSupported(
            const std::vector<provider::CameraIdAndStreamCombination>&, bool* result) override {
        *result = false;
        return ScopedAStatus::ok();
    }

  private:
    std::shared_ptr<TorchDevice> torch_ = ndk::SharedRefBase::make<TorchDevice>();
    std::shared_ptr<device::ICameraDevice> device_;
#ifdef LYA_CAMERA_CAPTURE
    std::shared_ptr<device::ICameraDevice> front_;
#endif
};

}  // namespace

int main() {
#ifdef LYA_CAMERA_CAPTURE
    if (set_camera_metadata_vendor_ops(&kHuaweiTagOps) != 0) return 1;
#endif
    if (!writeTorch(false)) {
        ALOGE("MP3331 torch unavailable at provider startup");
        return 1;
    }
    ABinderProcess_setThreadPoolMaxThreadCount(2);
    auto service = ndk::SharedRefBase::make<TorchProvider>();
#ifdef LYA_CAMERA_CAPTURE
    if (!service->ready()) {
        ALOGE("HISP200 camera devices unavailable at provider startup");
        return 1;
    }
#endif
    const std::string instance = std::string(TorchProvider::descriptor) + "/internal/0";
    if (AServiceManager_addService(service->asBinder().get(), instance.c_str()) != STATUS_OK)
        return 1;
    ABinderProcess_joinThreadPool();
    return 1;
}
