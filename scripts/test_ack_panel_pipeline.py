#!/usr/bin/env python3
"""Exercise the actual panel readiness gate for DPP/DBUF initialization/checks."""
from pathlib import Path
import subprocess
import tempfile
ROOT=Path(__file__).resolve().parents[1]
s=(ROOT/'device/huawei/lya/ack/display/lya-dss-panel.inc').read_text()
s=s[s.index('static int lya_panel_pipeline_ready('):s.index('static bool lya_panel_lp_offset(')]
code=r'''
#include <assert.h>
#include <stdbool.h>
#include <errno.h>
#define READ_ONCE(x) (x)
#define lockdep_assert_held(p) assert(*(p))
struct direct {int commit_lock;unsigned long long completed_drains;};
struct lya_boot_display {struct direct *direct;unsigned faulted;unsigned char *refresh;struct {struct {void *dev;}dev;}sysfb;};
struct lya_panel {struct lya_boot_display *lya;bool pipeline_window,pipeline_active,resource_drained;unsigned long long pipeline_drain;};
static bool voltage=true;static int power_error;static unsigned power_calls;
static unsigned readl(void *p){return *(unsigned*)p;}
static int lya_ldi_clock_voltage(struct lya_boot_display *l){(void)l;return voltage;}
static int lya_dss_power_clocks_pin(void *dev){(void)dev;power_calls++;return power_error;}
''' +s+r'''
int main(void){
 unsigned ldi[64]={0};struct direct d={.commit_lock=1,.completed_drains=10};
 struct lya_boot_display l={.direct=&d,.refresh=(unsigned char*)ldi};
 struct lya_panel p={.lya=&l,.resource_drained=true,.pipeline_window=true,.pipeline_drain=10};
 assert(!lya_panel_pipeline_ready(&p) && power_calls==1);
 p.pipeline_window=false;assert(lya_panel_pipeline_ready(&p)==-EIO && power_calls==1);p.pipeline_window=true;
 voltage=false;assert(lya_panel_pipeline_ready(&p)==-EIO && power_calls==1);voltage=true;
 l.faulted=true;assert(lya_panel_pipeline_ready(&p)==-EIO);l.faulted=false;
 p.resource_drained=false;assert(lya_panel_pipeline_ready(&p)==-EIO);p.resource_drained=true;
 ldi[0x24/4]=1;assert(lya_panel_pipeline_ready(&p)==-EIO);ldi[0x24/4]=0;
 p.pipeline_active=true;assert(lya_panel_pipeline_ready(&p)==-EAGAIN && power_calls==1);
 d.completed_drains++;ldi[0x24/4]=1;p.resource_drained=false;
 assert(!lya_panel_pipeline_ready(&p) && power_calls==2); /* active view after fresh drain */
 power_error=-ENODEV;assert(lya_panel_pipeline_ready(&p)==-ENODEV && power_calls==3);
}
'''
with tempfile.TemporaryDirectory() as td:
 p=Path(td);(p/'t.c').write_text(code)
 subprocess.run(['cc','-std=c11','-Wall','-Wextra','-Werror',str(p/'t.c'),'-o',str(p/'t')],check=True)
 subprocess.run([str(p/'t')],check=True)
print('ACK_PANEL_PIPELINE_HOST_PASS stopped_drained_resources_and_fresh_active_drain_required')
