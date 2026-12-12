#!/usr/bin/env python3
"""Compare DRM display guards/refresh with the actual working console bodies."""
import hashlib
import json
import os
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'work/kernel-ack-6.18/display-port/host-tests'
SOURCE = ROOT / 'work/kernel-ack-6.18/lya-kernel/arch/arm64/kernel/lya_screen_console.c'


def function(text, signature):
    start = text.index(signature)
    end = text.index('{', start) + 1
    depth = 1
    while depth:
        depth += (text[end] == '{') - (text[end] == '}')
        end += 1
    return text[start:end]


PRELUDE = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "lya-boot-display-core.h"
typedef uint64_t u64;
#define LYA_LOGO_START 0x36500000UL
#define LYA_LOGO_END 0x3a400000UL
#define LYA_FRAME_SIZE (1440U * 3120U * 4U)
static unsigned int rdma[1024], refresh[1024];
static void *lya_rdma=rdma, *lya_refresh=refresh;
static unsigned long lya_frame;
struct event { unsigned int op, offset, value; };
static struct event trace[16];
static unsigned int events, reads;
static void record(unsigned int op, unsigned int offset, unsigned int value) {
    assert(events<16); trace[events++]=(struct event){op,offset,value};
}
static unsigned int readl(void *p) {
    reads++;
    uintptr_t a=(uintptr_t)p, r=(uintptr_t)rdma, f=(uintptr_t)refresh;
    assert(!(a&3));
    if(a>=r&&a<r+sizeof(rdma))return rdma[(a-r)/4];
    assert(a>=f&&a<f+sizeof(refresh)); unsigned int off=a-f;
    record('r',off,refresh[off/4]); return refresh[off/4];
}
static void writel(unsigned int value, void *p) {
    uintptr_t off=(uintptr_t)p-(uintptr_t)refresh;
    assert(off==0x24||off==0x48); record('w',off,value); refresh[off/4]=value;
}
#define dsb(scope) record('b',0,0)
static unsigned int rd(void *ctx,unsigned int off) {(void)ctx;return readl((char*)rdma+off);}
static unsigned int rr(void *ctx,unsigned int off) {(void)ctx;return readl((char*)refresh+off);}
static void wr(void *ctx,unsigned int off,unsigned int value) {(void)ctx;writel(value,(char*)refresh+off);}
static void sync_io(void *ctx) {(void)ctx;record('b',0,0);}
static const struct lya_display_io io={NULL,rd,rr,wr,sync_io};
static unsigned int faults;
#define READ_ONCE(x) (x)
#define WRITE_ONCE(x,v) ((x)=(v))
#define drm_err(...) (++faults)
struct lya_boot_display { unsigned long frame; struct lya_display_io io; bool faulted, handed_off; };
struct drm_device { struct lya_boot_display *private; };
struct drm_plane { struct drm_device *dev; };
struct drm_plane_state { bool visible; };
struct drm_atomic_state { struct drm_plane_state *new; };
static unsigned int handoffs, copies, disables;
static bool change_during_handoff, change_during_copy;
static bool unplugged;
static unsigned int entered;
static bool drm_dev_enter(struct drm_device *dev,int *idx) {(void)dev;if(unplugged)return false;entered++;*idx=1;return true;}
static void drm_dev_exit(int idx) {assert(idx==1&&entered);entered--;}
static struct lya_boot_display *to_lya(struct drm_device *dev) { return dev->private; }
static struct drm_plane_state *drm_atomic_get_new_plane_state(struct drm_atomic_state *s, struct drm_plane *p) { (void)p;return s->new; }
static void lya_screen_console_stop(void) { handoffs++;record('h',0,0);if(change_during_handoff)rdma[0x60/4]+=16; }
static void drm_sysfb_plane_helper_atomic_update(struct drm_plane *p,struct drm_atomic_state *s) { (void)p;(void)s;copies++;record('c',0,0);if(change_during_copy)rdma[0x60/4]+=16; }
static void drm_sysfb_plane_helper_atomic_disable(struct drm_plane *p,struct drm_atomic_state *s) { (void)p;(void)s;disables++;record('d',0,0); }
'''

TEST = r'''
static void reset(void) {
    memset(rdma,0,sizeof(rdma)); memset(refresh,0,sizeof(refresh));
    rdma[0x1c/4]=0x28;rdma[0x64/4]=360;rdma[0x08/4]=359;
    rdma[0x0c/4]=3119;rdma[0xd4/4]=0xf001;rdma[0x60/4]=0x36500000;
    lya_frame=0;events=reads=0;memset(trace,0,sizeof(trace));
}
static unsigned int cases;
static void check(void) {
    unsigned long output=0xdeadbeef;
    bool old=lya_display_matches();
    assert(!!lya_display_valid(&io,lya_frame,&output)==old);
    assert(output==(old?rdma[0x60/4]:0xdeadbeef));assert(events==0);cases++;
}
int main(void) {
    const unsigned int registers[]={0x00,0x04,0x08,0x0c,0x1c,0x60,0x64,0xd4,0xd8};
    reset();check();
    for(unsigned int i=0;i<sizeof(registers)/sizeof(registers[0]);i++)for(unsigned int b=0;b<32;b++){
        reset();rdma[registers[i]/4]^=1U<<b;check();
    }
    const unsigned long bases[]={LYA_LOGO_START-16,LYA_LOGO_START,LYA_LOGO_START+1,
        LYA_LOGO_END-LYA_FRAME_SIZE,LYA_LOGO_END-LYA_FRAME_SIZE+16,LYA_LOGO_END};
    for(unsigned int i=0;i<sizeof(bases)/sizeof(bases[0]);i++) {
        reset();rdma[0x60/4]=bases[i];check();
        lya_frame=bases[i];check();lya_frame=LYA_LOGO_START+16;check();
    }
    for(unsigned int a=0;a<32;a++)for(unsigned int b=0;b<32;b++) {
        reset();unsigned int x=(1U<<a)^0xa5a5a5a5U,y=(1U<<b)^0x5a5a5a5aU;
        refresh[0x48/4]=x;refresh[0x24/4]=y;lya_flush_panel();
        struct event expected[16];memcpy(expected,trace,sizeof(expected));unsigned int count=events;
        events=0;memset(trace,0,sizeof(trace));refresh[0x48/4]=x;refresh[0x24/4]=y;
        lya_display_refresh(&io);assert(events==7&&events==count&&!memcmp(expected,trace,sizeof(trace)));
        assert(refresh[0x48/4]==(x|1)&&refresh[0x24/4]==(y|1));cases++;
    }
    reset();struct lya_boot_display l={.frame=LYA_LOGO_START,.io=io};
    assert(display_live(&l));rdma[0x60/4]+=16;assert(!display_live(&l)&&l.faulted&&faults==1);
    unsigned int before=reads;rdma[0x60/4]=LYA_LOGO_START;
    assert(!display_live(&l)&&reads==before&&faults==1);cases++;
    /* Actual DRM wrapper bodies: first real frame owns the handoff. */
    reset();l=(struct lya_boot_display){.frame=LYA_LOGO_START,.io=io};
    struct drm_device dev={&l};struct drm_plane plane={&dev};
    struct drm_plane_state visible={false};struct drm_atomic_state state={&visible};
    plane_disable(&plane,&state);plane_update(&plane,&state);
    assert(!handoffs&&!copies&&!disables&&!events);cases++;
    visible.visible=true;plane_update(&plane,&state);
    assert(handoffs==1&&copies==1&&l.handed_off&&trace[0].op=='h'&&trace[1].op=='c'&&events==9);cases++;
    events=0;plane_update(&plane,&state);
    assert(handoffs==1&&copies==2&&trace[0].op=='c'&&events==8);cases++;
    events=0;plane_disable(&plane,&state);assert(disables==1&&trace[0].op=='d'&&events==8);cases++;
    reset();l=(struct lya_boot_display){.frame=LYA_LOGO_START,.io=io};
    handoffs=copies=0;change_during_handoff=true;plane_update(&plane,&state);
    assert(l.faulted&&handoffs==1&&!copies&&events==1);change_during_handoff=false;cases++;
    reset();l=(struct lya_boot_display){.frame=LYA_LOGO_START,.io=io};
    handoffs=copies=0;change_during_copy=true;plane_update(&plane,&state);
    assert(l.faulted&&handoffs==1&&copies==1&&events==2);change_during_copy=false;cases++;
    before=reads;events=0;plane_update(&plane,&state);plane_disable(&plane,&state);
    assert(reads==before&&!events);cases++;
    assert(!entered);unplugged=true;l.faulted=false;
    before=reads;plane_update(&plane,&state);plane_disable(&plane,&state);
    assert(reads==before&&!events&&!entered);cases++;
    printf("ACTUAL_CONSOLE_DRM_PROTOCOL_PARITY_PASS %u cases\n",cases);
}
'''


def main():
    expected = json.loads((ROOT / 'patches/kernel-ack/series.json').read_text())['expected_files'][
        'arch/arm64/kernel/lya_screen_console.c']
    assert hashlib.sha256(SOURCE.read_bytes()).hexdigest() == expected
    source = SOURCE.read_text()
    driver = ROOT / 'device/huawei/lya/ack/display/lya-boot-display.c'
    core = driver.with_name('lya-boot-display-core.h')
    bodies = '\n'.join(function(source, name) for name in [
        'static bool lya_display_matches(', 'static void lya_flush_panel('])
    bodies += '\n' + '\n'.join(function(driver.read_text(), name) for name in [
        'static bool display_live(', 'static void plane_update(', 'static void plane_disable('])
    OUT.mkdir(parents=True, exist_ok=True)
    test = OUT / 'test.c'
    test.write_text(PRELUDE + bodies + TEST)
    exe = OUT / 'test'
    subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror',
                    '-fsanitize=address,undefined', '-I' + str(driver.parent),
                    str(test), '-o', str(exe)], check=True)
    result = subprocess.check_output([str(exe)], text=True,
                                     env={**os.environ, 'ASAN_OPTIONS': 'detect_leaks=0'})
    inputs = [SOURCE, driver, core, Path(__file__), test]
    report = dict(status='actual_console_and_drm_guard_refresh_host_parity_passed',
                  case_count=int(result.split()[-2]), stdout=result,
                  inputs={str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in inputs},
                  hardware_tested=False,
                  limits=['Actual console and DRM guard/refresh/update/disable/handoff bodies with mocked MMIO and DRM copy calls.',
                          'No DRM core allocation, modeset, pixel conversion, panel timing or hardware output exercised.'])
    (ROOT / 'reports/kernel-ack-display-protocol-tests.json').write_text(json.dumps(report, indent=2) + '\n')
    print(result, end='')


if __name__ == '__main__':
    main()
