// SPDX-License-Identifier: Apache-2.0
#include <array>
#include <cassert>
#include <iostream>
#include <memory>
#include <mutex>
#include <sstream>
#include <string>
#include <vector>
enum class KeyMintSecurityLevel { SOFTWARE, TRUSTED_ENVIRONMENT, STRONGBOX };
using SecurityLevel=KeyMintSecurityLevel;
namespace V4_0 { using SecurityLevel=KeyMintSecurityLevel; }
template<class T> using sp=std::shared_ptr<T>;
template<class T> using hidl_vec=std::vector<T>;
using hidl_string=std::string;
static int mode,queries,opens,defaults;
struct Hardware { SecurityLevel securityLevel; };
struct Keymaster {
    Hardware hw;
    explicit Keymaster(SecurityLevel s):hw{s} {}
    virtual ~Keymaster()=default;
    const Hardware& halVersion() const { return hw; }
};
struct Keymaster4:Keymaster {
    struct WrappedIKeymasterDevice {
        static constexpr const char* descriptor="android.hardware.keymaster@4.0::IKeymasterDevice";
        static sp<Keymaster> getService(const char* name) {
            assert(std::string(name)=="strongbox");opens++;
            if(mode==4)return {};
            return std::make_shared<Keymaster>(mode==5?SecurityLevel::TRUSTED_ENVIRONMENT:SecurityLevel::STRONGBOX);
        }
    };
    Keymaster4(sp<Keymaster> p,const char* name):Keymaster(p->halVersion().securityLevel) {
        assert(std::string(name)=="strongbox");
    }
};
struct Status { bool ok;bool isOk() const { return ok; } };
struct IServiceManager {
    static sp<IServiceManager> getService() { return mode==1?nullptr:std::make_shared<IServiceManager>(); }
    template<class F> Status listManifestByInterface(const char* descriptor,F callback) {
        assert(std::string(descriptor)==Keymaster4::WrappedIKeymasterDevice::descriptor);queries++;
        callback(mode==0?std::vector<std::string>{"default"}:std::vector<std::string>{"default","strongbox"});
        return {mode!=2};
    }
};
struct Devices {
    std::array<sp<Keymaster>,3> values;
    sp<Keymaster> operator[](SecurityLevel s) { return values[static_cast<int>(s)]; }
};
static Devices initializeKeymasters() {
    defaults++;
    return {{nullptr,std::make_shared<Keymaster>(SecurityLevel::TRUSTED_ENVIRONMENT),
             std::make_shared<Keymaster>(SecurityLevel::STRONGBOX)}};
}
static std::ostringstream logs;
#define LOG(x) logs
#include "optional-get-device.h"
int main(int argc,char** argv) {
    assert(argc==2);mode=std::stoi(argv[1]);
    auto p=getDevice(mode==6?SecurityLevel::TRUSTED_ENVIRONMENT:SecurityLevel::STRONGBOX);
    if(mode==6)assert(p&&defaults==1&&queries==0&&opens==0);
    else {
        assert(defaults==0); // The regression: no unrelated default initialization.
        if(mode==3) {
            assert(p&&p->halVersion().securityLevel==SecurityLevel::STRONGBOX&&opens==1&&queries==1);
            auto cached=getDevice(SecurityLevel::STRONGBOX);assert(cached==p&&opens==1&&queries==1);
            auto tee=getDevice(SecurityLevel::TRUSTED_ENVIRONMENT);assert(tee&&defaults==1);
        } else {
            assert(!p);
            assert(opens==(mode==4||mode==5?1:0));
        }
    }
    std::cout<<"OPTIONAL_PROVIDER_CASE_PASS "<<mode<<'\n';
}
