#!/usr/bin/env python3
"""Exercise the real opt-in D2 register observer with mocked MMIO."""
from pathlib import Path
import re
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = root/'device/huawei/lya/ack/display/lya-dss-observe.inc'
references = [
 root/'work/kernel-screen-log/kernel/source/drivers/video/fbdev/hisi/dss/hisi_overlay_utils_dssv501.c',
 root/'work/reference/huawei-lya-harmony4/channel-selected/hisi_overlay_utils_dssv501.h',
]
for enum_source in [root/'work/kernel-screen-log/kernel/source/drivers/video/fbdev/hisi/dss/hisi_dss.h',
                    root/'work/reference/huawei-lya-harmony4/channel-selected/hisi_dss_enum.h']:
 assert re.search(r'\bDSS_RCHN_D2\s*=\s*0\s*,',enum_source.read_text())
for reference in references:
 text=reference.read_text()
 table=text.split('g_dss_module_base[DSS_CHN_MAX_DEFINE][MODULE_CHN_MAX] = {',1)[1].split('};',1)[0]
 rows=re.findall(r'\{([^{}]+)\}',table,re.S)
 assert len(rows)>=8 and 'DSS_RCH_D0_DMA_OFFSET' in rows[0] and 'DSS_RCH_D2_DMA_OFFSET' in rows[6]
 def values(name):
  body=text.split(name+'[DSS_CHN_MAX_DEFINE] = {',1)[1].split('};',1)[0]
  return [int(s.strip(),0) for s in body.split(',') if s.strip()]
 starts=values('g_dss_smmu_smrx_idx'); counts=values('g_dss_chn_sid_num')
 assert (starts[0],counts[0],starts[6],counts[6])==(0,4,21,1)
test = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
typedef uint32_t u32;
#define __iomem
#define ARRAY_SIZE(x) (sizeof(x)/sizeof((x)[0]))
struct node { int enabled; };
struct device { struct node *of_node; };
struct lya_boot_display { void *rdma; };
static u32 smmu[1024], rdma[1024];
static int maps, reads, reports, warns, fail_map;
static bool of_property_read_bool(struct node *n, const char *key) {
    assert(!strcmp(key,"huawei,diagnostic-d2-smmu-read")); return n->enabled;
}
static void *devm_ioremap(struct device *d, uint32_t address, int len) {
    (void)d; assert(address == 0xe8680000 && len == 0x1000); maps++;
    return fail_map ? NULL : smmu;
}
static u32 readl(const void *p) {
    reads++;
    assert(p == &rdma[0x1c/4] || p == &smmu[0] ||
           p == &smmu[0x20/4] || p == &smmu[0x24/4] ||
           p == &smmu[0x28/4] || p == &smmu[0x2c/4] || p == &smmu[0x74/4]);
    return *(const u32 *)p;
}
#define dev_warn(d, ...) ((void)(d), ++warns)
static void fake_info(struct device *d, const char *format, ...) {
    (void)d; (void)format; reports++;
}
#define dev_info fake_info
#include "lya-dss-observe.inc"
int main(void) {
    struct node n = {0}; struct device d = {&n}; struct lya_boot_display l = {rdma};
    lya_report_d2_smmu(&d,&l); assert(!maps && !reads && !reports);
    n.enabled=1; fail_map=1;
    lya_report_d2_smmu(&d,&l); assert(maps==1 && !reads && warns==1);
    fail_map=0;
    lya_report_d2_smmu(&d,&l); assert(maps==2 && reads==7 && reports==1);
    puts("D2 observer: opt-in, fixed read-only offsets and mapping failure passed");
}
'''
with tempfile.TemporaryDirectory(prefix='lya-dss-observe-') as tmp:
    p=Path(tmp); (p/'test.c').write_text(test)
    subprocess.run(['cc','-std=gnu11','-Wall','-Wextra','-Werror',
                    '-I'+str(source.parent),str(p/'test.c'),'-o',str(p/'test')],check=True)
    subprocess.run([str(p/'test')],check=True)
