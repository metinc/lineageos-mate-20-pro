#!/usr/bin/env python3
"""Exercise the actual allocator pin-and-unlock path with concurrent buffers."""
from pathlib import Path
import subprocess
import tempfile
root=Path(__file__).resolve().parents[1]
p=root/'work/android/external/minigbm/cros_gralloc/cros_gralloc_driver.cc'
s=p.read_text();a=s.index('int32_t cros_gralloc_driver::with_cpu_buffer(');b=s.index('\nint32_t cros_gralloc_driver::get_backing_store(',a)
code=r'''
#include <cassert>
#include <atomic>
#include <condition_variable>
#include <functional>
#include <map>
#include <memory>
#include <mutex>
#include <thread>
#include <cerrno>
#include <cstdint>
#define GRALLOC_USAGE_SW_READ_MASK 1
#define GRALLOC_USAGE_SW_WRITE_MASK 2
#define DRV_MAX_PLANES 4
struct handle { int usage; int id; };
using buffer_handle_t=handle*;
static handle* cros_gralloc_convert_handle(buffer_handle_t h){return h;}
struct rectangle {};
struct cros_gralloc_buffer {
 int refs=1,id; bool locked=false;
 int increase_refcount(){return ++refs;} int decrease_refcount(){return --refs;}
 int get_id(){return id;}
 int32_t lock(const rectangle*,uint32_t,uint8_t**) {locked=true;return 0;}
 int32_t unlock(){locked=false;return 0;}
 int32_t invalidate(){return 0;} int32_t flush(){return 0;}
};
static int cros_gralloc_sync_wait(int,bool){return 0;}
struct cros_gralloc_driver {
 std::mutex mutex_;bool is_running_with_software_rendering_=false;
 std::map<int,std::unique_ptr<cros_gralloc_buffer>> buffers_;
 cros_gralloc_buffer* get_buffer(handle *h){auto it=buffers_.find(h->id);return it==buffers_.end()?nullptr:it->second.get();}
 int32_t with_cpu_buffer(buffer_handle_t,bool,const std::function<int32_t(cros_gralloc_buffer*)>&);
 int32_t lock(buffer_handle_t,int32_t,bool,const rectangle*,uint32_t,uint8_t**);
 int32_t unlock(buffer_handle_t,int32_t*);int32_t invalidate(buffer_handle_t);int32_t flush(buffer_handle_t);
};
''' + s[a:b] + r'''
int main(){
 cros_gralloc_driver d; handle a{1,1},b{1,2},bad{0,1};
 d.buffers_.emplace(1,std::make_unique<cros_gralloc_buffer>());d.buffers_[1]->id=1;
 d.buffers_.emplace(2,std::make_unique<cros_gralloc_buffer>());d.buffers_[2]->id=2;
 std::mutex m;std::condition_variable cv;bool entered=false,finish=false;
 std::thread t([&]{assert(d.with_cpu_buffer(&a,true,[&](cros_gralloc_buffer *p){
  std::unique_lock<std::mutex> l(m);entered=true;cv.notify_one();cv.wait(l,[&]{return finish;});assert(p->id==1);return 17;})==17);});
 {std::unique_lock<std::mutex> l(m);cv.wait(l,[&]{return entered;});}
 // A second buffer must remain usable while the first CPU operation waits.
 int32_t fence=9;assert(d.unlock(&b,&fence)==0 && fence==-1);
 uint8_t *out[4]={};rectangle r;assert(d.lock(&bad,-1,false,&r,1,out)==-EINVAL);
 // Last registered reference may disappear while the operation is pinned.
 {std::lock_guard<std::mutex> l(d.mutex_);assert(d.buffers_[1]->decrease_refcount()==1);}
 {std::lock_guard<std::mutex> l(m);finish=true;}cv.notify_one();t.join();
 assert(d.buffers_.count(1)==0 && d.buffers_.count(2)==1);
 assert(d.flush(nullptr)==-EINVAL);return 0;
}
'''
buffer=(root/'work/android/external/minigbm/cros_gralloc/cros_gralloc_buffer.cc').read_text()
for name in ('lock(', 'unlock()', 'invalidate()', 'flush()'):
    start=buffer.index('int32_t cros_gralloc_buffer::'+name)
    assert 'std::lock_guard<std::mutex> guard(cpu_mutex_);' in buffer[start:buffer.index('\n}',start)]
with tempfile.TemporaryDirectory(prefix='lya-cpu-lock-') as tmp:
    c=Path(tmp)/'test.cc';exe=Path(tmp)/'test';c.write_text(code)
    subprocess.run(['c++','-std=c++17','-Wall','-Wextra','-Werror','-pthread',str(c),'-o',str(exe)],check=True)
    subprocess.run([str(exe)],check=True,timeout=10)
print('MINIGBM_CPU_PIN_AND_INDEPENDENT_BUFFER_PROGRESS_PASSED')
