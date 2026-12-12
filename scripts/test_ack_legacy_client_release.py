#!/usr/bin/env python3
"""Exercise actual legacy client-target release logic with controlled fence failures."""
from pathlib import Path
import subprocess, tempfile
root=Path(__file__).resolve().parents[1]
s=(root/'work/android/frameworks/native/services/surfaceflinger/DisplayHardware/LegacyFramebufferSurface.cpp').read_text()
start=s.index('void LegacyFramebufferSurface::onFrameCommitted() {')
end=s.index('\nui::Size LegacyFramebufferSurface::limitSize',start)
code=r'''
#include <cassert>
#include <cerrno>
#include <memory>
#include <utility>
using status_t=int;
constexpr int NO_ERROR=0, DMA_BUF_SYNC_WRITE=2, DMA_BUF_IOCTL_EXPORT_SYNC_FILE=123;
struct dma_buf_export_sync_file { unsigned flags; int fd; };
struct native_handle_t {int numFds;int data[1];};
template<class T> struct sp {
 std::shared_ptr<T> p; sp()=default; explicit sp(T *v):p(v){} T* operator->() const{return p.get();}
 template<class... A> static sp<T> make(A&&... a) { return sp<T>(new T(std::forward<A>(a)...)); }
 void clear(){p.reset();}
};
int scenario=0,exports=0,merges=0,added=0,released=0;
struct Fence { int fd; explicit Fence(int n):fd(n){} bool isValid() const{return fd>=0;}
 static sp<Fence> merge(const char*,sp<Fence> a,sp<Fence> b) {
  merges++;assert(a.p&&b.p&&b->fd==42);return sp<Fence>::make(scenario==3?-1:43);
 }};
struct Buffer {const native_handle_t* handle;};
struct Hwc {sp<Fence> getPresentFence(int){return sp<Fence>::make(20);}};
bool property_get_bool(const char*,bool){return scenario!=1;}
int ioctl(int fd,int op,dma_buf_export_sync_file *arg) {
 exports++;assert(fd==7 && op==DMA_BUF_IOCTL_EXPORT_SYNC_FILE && arg->flags==DMA_BUF_SYNC_WRITE);
 if(scenario==2){errno=EIO;return -1;} arg->fd=42;return 0;
}
#define TEMP_FAILURE_RETRY(x) (x)
#define LOG_ALWAYS_FATAL_IF(c,...) do {if(c) throw 1;}while(0)
#define ALOGE_IF(c,...) do {(void)(c);} while(0)
struct LegacyFramebufferSurface {
 bool mHasPendingRelease=true;Hwc mHwc;int mDisplayId=0,mPreviousBufferSlot=3;sp<Buffer> mPreviousBuffer;
 int addReleaseFence(int,sp<Buffer>,sp<Fence> f){added++;assert(f->isValid());return scenario==4?-5:0;}
 int releaseBufferLocked(int,sp<Buffer>){released++;return 0;}
 void onFrameCommitted();
};
'''+s[start:end]+r'''
int main(){
 native_handle_t h{1,{7}};
 for(scenario=0;scenario<=5;scenario++){
  exports=merges=added=released=0;LegacyFramebufferSurface x;
  x.mPreviousBuffer=sp<Buffer>::make(Buffer{scenario==5?nullptr:&h});
  bool failed=false;try{x.onFrameCommitted();}catch(int){failed=true;}
  if(scenario==0){assert(!failed && exports==1 && merges==1 && added==1 && released==1 && !x.mHasPendingRelease);}
  if(scenario==1){assert(!failed && !exports && !merges && added==1 && released==1);}
  if(scenario==2 || scenario==3 || scenario==4 || scenario==5){assert(failed && !released && x.mHasPendingRelease);}
 }
}
'''
with tempfile.TemporaryDirectory(prefix='lya-client-release-') as d:
 src=Path(d)/'test.cpp';exe=Path(d)/'test';src.write_text(code)
 subprocess.run(['c++','-std=c++20','-Wall','-Wextra','-Werror',str(src),'-o',str(exe)],check=True)
 subprocess.run([str(exe)],check=True)
print('LEGACY_CLIENT_RELEASE_SUCCESS_AND_FAIL_CLOSED_CASES_PASS')
