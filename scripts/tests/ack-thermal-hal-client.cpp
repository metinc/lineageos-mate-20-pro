// SPDX-License-Identifier: Apache-2.0
// A real Binder client; observes emulated policy transitions without changing any sensor.
#include <aidl/android/hardware/thermal/IThermal.h>
#include <aidl/android/hardware/thermal/BnThermalChangedCallback.h>
#include <aidl/android/hardware/thermal/BnCoolingDeviceChangedCallback.h>
#include <android/binder_manager.h>
#include <android/binder_process.h>
#include <chrono>
#include <condition_variable>
#include <iostream>
#include <mutex>
#include <cassert>
namespace h = aidl::android::hardware::thermal;
struct Events {
    std::mutex mutex;
    std::condition_variable condition;
    bool hot=false, recovered=false, capped=false, uncapped=false;
};
class TemperatureCallback final : public h::BnThermalChangedCallback {
    Events& events_;
  public:
    explicit TemperatureCallback(Events& e):events_(e){}
    ndk::ScopedAStatus notifyThresholdChanged(const h::TemperatureThreshold&) override {return ndk::ScopedAStatus::ok();}
    ndk::ScopedAStatus notifyThrottling(const h::Temperature& t) override {
        std::lock_guard lock(events_.mutex);
        assert(t.type==h::TemperatureType::CPU);
        std::cout << "CALLBACK_TEMP " << t.name << " value=" << t.value << " severity=" << static_cast<int>(t.throttlingStatus) << std::endl;
        if(t.name=="cluster0") {
            if(t.throttlingStatus==h::ThrottlingSeverity::MODERATE) events_.hot=true;
            if(events_.hot && t.throttlingStatus==h::ThrottlingSeverity::NONE) events_.recovered=true;
        }
        events_.condition.notify_all();
        return ndk::ScopedAStatus::ok();
    }
};
class CoolingCallback final : public h::BnCoolingDeviceChangedCallback {
    Events& events_;
  public:
    explicit CoolingCallback(Events& e):events_(e){}
    ndk::ScopedAStatus notifyCoolingDeviceChanged(const h::CoolingDevice& c) override {
        std::lock_guard lock(events_.mutex);
        assert(c.type==h::CoolingType::GPU);
        std::cout << "CALLBACK_COOLING " << c.name << " state=" << c.value << std::endl;
        if(c.value>0) events_.capped=true;
        if(events_.capped && c.value==0) events_.uncapped=true;
        events_.condition.notify_all();
        return ndk::ScopedAStatus::ok();
    }
};
int main(int argc,char** argv) {
    ABinderProcess_setThreadPoolMaxThreadCount(2);ABinderProcess_startThreadPool();
    std::string name=std::string(h::IThermal::descriptor)+"/default";
    assert(AServiceManager_isDeclared(name.c_str()));
    auto service=h::IThermal::fromBinder(ndk::SpAIBinder(AServiceManager_checkService(name.c_str())));
    assert(service);
    int32_t version=0;std::string hash;
    assert(service->getInterfaceVersion(&version).isOk() && version==3);
    assert(service->getInterfaceHash(&hash).isOk() && hash=="4c4fc474c40b64963eb8d78b713b1095fecd72f0");
    std::vector<h::Temperature> temperatures;
    std::vector<h::CoolingDevice> devices;
    assert(service->getTemperatures(&temperatures).isOk() && temperatures.size()==4);
    assert(service->getCoolingDevices(&devices).isOk() && devices.size()==4);
    for(const auto& t:temperatures) std::cout << "TEMPERATURE " << t.name << " value=" << t.value << " severity=" << static_cast<int>(t.throttlingStatus) << '\n';
    for(const auto& d:devices) std::cout << "COOLING " << d.name << " state=" << d.value << '\n';
    if(argc==1){std::cout << "THERMAL_BINDER_QUERY_PASS\n";return 0;}
    assert(argc==2 && std::string(argv[1])=="--watch");
    Events events;
    auto temp=ndk::SharedRefBase::make<TemperatureCallback>(events);
    auto cooling=ndk::SharedRefBase::make<CoolingCallback>(events);
    assert(service->registerThermalChangedCallbackWithType(temp,h::TemperatureType::CPU).isOk());
    assert(service->registerCoolingDeviceChangedCallbackWithType(cooling,h::CoolingType::GPU).isOk());
    std::cout << "THERMAL_BINDER_WATCH_READY" << std::endl;
    bool complete;
    {
        std::unique_lock lock(events.mutex);
        complete=events.condition.wait_for(lock,std::chrono::seconds(45),[&]{return events.hot && events.recovered && events.capped && events.uncapped;});
    }
    assert(service->unregisterThermalChangedCallback(temp).isOk());
    assert(service->unregisterCoolingDeviceChangedCallback(cooling).isOk());
    std::cout << "THERMAL_BINDER_WATCH_RESULT=" << complete << std::endl;
    return complete?0:1;
}
