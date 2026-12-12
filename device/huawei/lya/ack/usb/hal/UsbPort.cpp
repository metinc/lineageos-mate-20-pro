// SPDX-License-Identifier: Apache-2.0
// Report the peripheral-only ACK port using its managed USB source and UDC.
#include <aidl/android/hardware/usb/BnUsb.h>
#include <android/binder_manager.h>
#include <android/binder_process.h>
#include <cutils/uevent.h>
#include <errno.h>
#include <fcntl.h>
#include <unistd.h>

#include <chrono>
#include <mutex>
#include <string_view>
#include <thread>

namespace aidl::android::hardware::usb {
namespace {

constexpr char kPort[] = "lya-usb";
constexpr char kState[] =
        "/sys/devices/platform/ff200000.hisi_usb/ff100000.dwc3/udc/ff100000.dwc3/state";
constexpr char kSource[] = "/sys/devices/platform/battery-power/power_supply/lya-usb/usb_type";
using ndk::ScopedAStatus;
using namespace std::chrono_literals;

std::string_view readAttribute(const char* path, char (&buffer)[128]) {
    int fd = open(path, O_RDONLY | O_CLOEXEC);
    if (fd < 0) return {};
    ssize_t length = TEMP_FAILURE_RETRY(read(fd, buffer, sizeof(buffer)));
    close(fd);
    if (length <= 0) return {};
    return {buffer, static_cast<size_t>(length)};
}

bool isDataPortConnected() {
    char buffer[128];
    const auto source = readAttribute(kSource, buffer);
    if (source.find("[SDP]") != std::string_view::npos ||
        source.find("[CDP]") != std::string_view::npos) {
        return true;
    }
    if (source.find("[DCP]") != std::string_view::npos) return false;

    const auto state = readAttribute(kState, buffer);
    return state == "default\n" || state == "addressed\n" ||
           state == "configured\n" || state == "suspended\n";
}

bool isPortEvent(std::string_view fields) {
    while (!fields.empty()) {
        const auto end = fields.find('\0');
        if (end == std::string_view::npos) break;
        const auto field = fields.substr(0, end);
        if (field == "POWER_SUPPLY_NAME=lya-usb" || field == "SUBSYSTEM=android_usb" ||
            field == "SUBSYSTEM=udc") {
            return true;
        }
        fields.remove_prefix(end + 1);
    }
    return false;
}

class UsbPort final : public BnUsb {
public:
    ScopedAStatus setCallback(const std::shared_ptr<IUsbCallback>& callback) override {
        std::lock_guard lock(mutex_);
        callback_ = callback;
        publish();
        return ScopedAStatus::ok();
    }

    ScopedAStatus queryPortStatus(int64_t transaction) override {
        std::lock_guard lock(mutex_);
        publish();
        if (callback_) {
            callback_->notifyQueryPortStatus(kPort, Status::SUCCESS, transaction);
        }
        return ScopedAStatus::ok();
    }

    ScopedAStatus switchRole(const std::string& port, const PortRole& role,
                             int64_t transaction) override {
        return reject(&IUsbCallback::notifyRoleSwitchStatus, port, transaction, role);
    }

    ScopedAStatus enableUsbData(const std::string& port, bool enable,
                                int64_t transaction) override {
        return reject(&IUsbCallback::notifyEnableUsbDataStatus, port, transaction, enable);
    }

    ScopedAStatus enableUsbDataWhileDocked(const std::string& port,
                                           int64_t transaction) override {
        return reject(&IUsbCallback::notifyEnableUsbDataWhileDockedStatus, port, transaction);
    }

    ScopedAStatus enableContaminantPresenceDetection(const std::string& port, bool enable,
                                                      int64_t transaction) override {
        return reject(&IUsbCallback::notifyContaminantEnabledStatus, port, transaction, enable);
    }

    ScopedAStatus limitPowerTransfer(const std::string& port, bool limit,
                                    int64_t transaction) override {
        return reject(&IUsbCallback::notifyLimitPowerTransferStatus, port, transaction, limit);
    }

    ScopedAStatus resetUsbPort(const std::string& port, int64_t transaction) override {
        return reject(&IUsbCallback::notifyResetUsbPortStatus, port, transaction);
    }

    void monitor() {
        for (;;) {
            int fd = uevent_open_socket(16384, true);
            setConnected(isDataPortConnected());
            if (fd >= 0) {
                monitorEvents(fd);
                close(fd);
            }
            std::this_thread::sleep_for(1s);
        }
    }

private:
    template <typename Method, typename... Args>
    ScopedAStatus reject(Method method, const std::string& port, int64_t transaction,
                         const Args&... args) {
        std::lock_guard lock(mutex_);
        if (callback_) {
            const auto status = port == kPort ? Status::NOT_SUPPORTED : Status::INVALID_ARGUMENT;
            (callback_.get()->*method)(port, args..., status, transaction);
        }
        return ScopedAStatus::ok();
    }

    void monitorEvents(int fd) {
        char buffer[4096];
        for (;;) {
            const ssize_t length = uevent_kernel_multicast_recv(fd, buffer, sizeof(buffer));
            if (length > 0) {
                if (isPortEvent({buffer, static_cast<size_t>(length)})) {
                    setConnected(isDataPortConnected());
                }
            } else if (length < 0 && errno == ENOBUFS) {
                setConnected(isDataPortConnected());
            } else if (length == 0 || errno != EIO) {
                return;
            }
        }
    }

    void setConnected(bool connected) {
        std::lock_guard lock(mutex_);
        if (connected_ != connected) {
            connected_ = connected;
            publish();
        }
    }

    void publish() const {
        if (!callback_) return;
        PortStatus port;
        port.portName = kPort;
        port.supportedModes = {PortMode::UFP};
        if (connected_) {
            port.currentMode = PortMode::UFP;
            port.currentDataRole = PortDataRole::DEVICE;
            port.currentPowerRole = PortPowerRole::SINK;
            port.usbDataStatus = {UsbDataStatus::ENABLED};
            port.powerBrickStatus = PowerBrickStatus::NOT_CONNECTED;
        }
        callback_->notifyPortStatusChange({port}, Status::SUCCESS);
    }

    std::mutex mutex_;
    bool connected_ = false;
    std::shared_ptr<IUsbCallback> callback_;
};

}  // namespace
}  // namespace aidl::android::hardware::usb

int main() {
    using namespace aidl::android::hardware::usb;
    auto service = ndk::SharedRefBase::make<UsbPort>();
    ABinderProcess_setThreadPoolMaxThreadCount(0);
    const auto instance = std::string(IUsb::descriptor) + "/default";
    if (AServiceManager_addService(service->asBinder().get(), instance.c_str()) != STATUS_OK) {
        return 1;
    }
    std::thread([service] { service->monitor(); }).detach();
    ABinderProcess_joinThreadPool();
    return 1;
}
