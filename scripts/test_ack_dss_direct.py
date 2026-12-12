#!/usr/bin/env python3
"""Exercise proposed direct register sequence with modeled MMIO only."""
from pathlib import Path
import re
import subprocess
import tempfile
root=Path(__file__).resolve().parents[1]
for path in [root/'work/kernel-screen-log/kernel/source/drivers/hisi/ap/platform/kirin980/soc_dss_interface.h',
             root/'work/reference/huawei-lya-harmony4/dfc-selected/Code_Opensource/kernel/drivers/hisi/ap/platform/kirin980/soc_dss_interface.h']:
 text=path.read_text()
 for name,value in {'DSS_MCTRL_SYS_OFFSET':0x10000,'DSS_MCTRL_CTL0_OFFSET':0x10800,
                    'DSS_RCH_D2_DMA_OFFSET':0x50000,'DSS_RCH_D2_DFC_OFFSET':0x50100,
                    'MCTL_RCH6_FLUSH_EN':0x118,'MCTL_RCH6_OV_OEN':0x178,
                    'MCTL_CTL_MUTEX':4,'MCTL_CTL_MUTEX_RCH6':0x48,
                    'DMA_DATA_ADDR0':0x60,'DMA_STRIDE0':0x64,'DFC_DISP_FMT':0xc,
                    'SMMU_SMRx_NS':0x20}.items():
  match=re.search(r'^#define\s+'+name+r'\s+\((0x[0-9A-Fa-f]+)\)',text,re.M)
  assert match and int(match.group(1),16)==value,(path,name)
channel = (root/'work/reference/huawei-lya-harmony4/channel-selected/hisi_overlay_utils_dssv501.h').read_text()
rows = re.findall(r'\{([^{}]+)\}', channel.split('g_dss_module_base[DSS_CHN_MAX_DEFINE][MODULE_CHN_MAX] = {',1)[1].split('};',1)[0], re.S)
assert 'DSS_RCH_D2_DMA_OFFSET' in rows[6] and 'DSS_RCH_D0_DMA_OFFSET' in rows[0]
for name, expected in [('g_dss_smmu_smrx_idx',21), ('g_dss_chn_sid_num',1)]:
 body=channel.split(name+'[DSS_CHN_MAX_DEFINE] = {',1)[1].split('};',1)[0]
 assert [int(x.strip(),0) for x in body.split(',') if x.strip()][6]==expected
older=(root/'work/kernel-reference-capture/kernel/source/drivers/video/fbdev/hisi/dss/hisi_overlay_utils_dssv501.c').read_text()
assert 'set_reg(smmu_base + SMMU_SCR, 0x1, 1, 0);  //global bypass' in older
code=r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#define barrier() ((void)0)
#include "lya-dss-direct.h"
struct write {int bank; u32 offset,value;};
struct mock {u32 r[4][1024];struct write writes[16];int n,barriers;};
static u32 readreg(void *ctx,enum lya_direct_bank bank,u32 offset) {
 struct mock *m=ctx;assert(!(offset&3) && offset/4<1024);return m->r[bank][offset/4];
}
static void writereg(void *ctx,enum lya_direct_bank bank,u32 offset,u32 value) {
 struct mock *m=ctx;assert(m->n<16);m->writes[m->n++]=(struct write){bank,offset,value};m->r[bank][offset/4]=value;
}
static void sync_cb(void *ctx) {((struct mock*)ctx)->barriers++;}
static void init(struct mock *m) {
 memset(m,0,sizeof(*m));m->r[LYA_DIRECT_RDMA][0x1c/4]=0x28;
 m->r[LYA_DIRECT_RDMA][0x60/4]=0x36500000;
 m->r[LYA_DIRECT_RDMA][0x08/4]=359;m->r[LYA_DIRECT_RDMA][0x0c/4]=3119;
 m->r[LYA_DIRECT_RDMA][0xd4/4]=0xf001;m->r[LYA_DIRECT_RDMA][0x10c/4]=0xabcd008c;
 m->r[LYA_DIRECT_SMMU][0]=1;
 for (int i=0;i<4;i++)m->r[LYA_DIRECT_SMMU][0x20/4+i]=0xbc;
 m->r[LYA_DIRECT_SMMU][0x74/4]=1;
 m->r[LYA_DIRECT_MCTL][0x848/4]=1;m->r[LYA_DIRECT_MCTL][0x178/4]=0x100;
}
int main(void) {
 struct mock m;struct lya_direct_io io={&m,readreg,writereg,sync_cb};
 struct lya_direct_frame f={.dma_address=0x40000000,.physical_address=0x40000000,
  .size=5888ULL*3120,.expected_current_address=0x36500000,.pitch=5888,.fourcc=DRM_FORMAT_XBGR8888};
 init(&m);assert(!lya_direct_present(&io,&f));assert(m.n==10 && m.barriers==5);
 struct write exp[]={
  {LYA_DIRECT_MCTL,0x804,1},{LYA_DIRECT_MCTL,0x848,1},
  {LYA_DIRECT_RDMA,0x1c,0x30},{LYA_DIRECT_RDMA,0x60,0x40000000},
  {LYA_DIRECT_RDMA,0x64,368},{LYA_DIRECT_RDMA,0x10c,0xabcd0018},
  {LYA_DIRECT_MCTL,0x118,1},{LYA_DIRECT_MCTL,0x804,0},
  {LYA_DIRECT_LDI,0x48,1},{LYA_DIRECT_LDI,0x24,1}};
 for (int i=0;i<10;i++) assert(m.writes[i].bank==exp[i].bank && m.writes[i].offset==exp[i].offset && m.writes[i].value==exp[i].value);
 init(&m);f.defer_refresh=true;assert(!lya_direct_present(&io,&f));assert(m.n==8 && m.barriers==3);
 for (int i=0;i<8;i++) assert(m.writes[i].bank==exp[i].bank && m.writes[i].offset==exp[i].offset && m.writes[i].value==exp[i].value);
 init(&m);m.r[LYA_DIRECT_MCTL][0x128/4]=0xa0;f.flush_overlay=true;
 assert(!lya_direct_present(&io,&f));assert(m.n==9 && m.barriers==3);
 for (int i=0;i<7;i++) assert(m.writes[i].bank==exp[i].bank && m.writes[i].offset==exp[i].offset && m.writes[i].value==exp[i].value);
 assert(m.writes[7].bank==LYA_DIRECT_MCTL && m.writes[7].offset==0x128 && m.writes[7].value==0xa1);
 assert(m.writes[8].bank==exp[7].bank && m.writes[8].offset==exp[7].offset && m.writes[8].value==exp[7].value);
 f.flush_overlay=false;f.flush_pipeline=true;
 init(&m);m.r[LYA_DIRECT_MCTL][0x128/4]=0xa2;
 assert(!lya_direct_present(&io,&f));assert(m.n==9 && m.barriers==3);
 assert(m.writes[7].bank==LYA_DIRECT_MCTL && m.writes[7].offset==0x128 && m.writes[7].value==0xad);
 assert(m.writes[6].offset==0x118 && m.writes[8].offset==0x804);
 f.flush_pipeline=false;
 init(&m);m.r[LYA_DIRECT_SMMU][0x74/4]=0;
 assert(lya_direct_present(&io,&f)==-ENODEV && m.n==0 && m.barriers==0);
 f.flush_overlay=false;
 f.defer_refresh=false;
 init(&m);m.r[LYA_DIRECT_MCTL][0x178/4]=0x102;
 assert(!lya_direct_present(&io,&f) && m.r[LYA_DIRECT_MCTL][0x178/4]==0x102);
 for (int test=0;test<11;test++) {
  init(&m);struct lya_direct_frame bad=f;
  switch(test) {
   case 0: bad.physical_address++; break;
   case 1: bad.dma_address=0xfffff000ULL;bad.physical_address=bad.dma_address;break;
   case 2: bad.size--;break;
   case 3: bad.pitch=5889;break;
   case 4: bad.fourcc=0;break;
   case 5: m.r[LYA_DIRECT_SMMU][0x74/4]=0;break;
   case 6: m.r[LYA_DIRECT_MCTL][0x178/4]=0;break;
   case 7: m.r[LYA_DIRECT_RDMA][0x60/4]++;break;
   case 8: m.r[LYA_DIRECT_RDMA][0x1c/4]=0x128;break;
   case 9: m.r[LYA_DIRECT_SMMU][0]=0;break;
   case 10: m.r[LYA_DIRECT_MCTL][0x178/4]=0x104;break;
  }
  assert(lya_direct_present(&io,&bad)<0 && m.n==0 && m.barriers==0);
 }
 /* A smaller allocation is legal only after the hardware geometry is FHD. */
 struct lya_direct_frame small=f;
 small.fhd_active=true;small.pitch=4352;small.size=4352ULL*2340;
 init(&m);assert(lya_direct_present(&io,&small)==-ENODEV && !m.n);
 m.r[LYA_DIRECT_RDMA][8/4]=269;m.r[LYA_DIRECT_RDMA][12/4]=2339;
 assert(!lya_direct_present(&io,&small));
 init(&m);m.r[LYA_DIRECT_RDMA][8/4]=269;m.r[LYA_DIRECT_RDMA][12/4]=2339;
 small.size--;assert(lya_direct_present(&io,&small)==-ERANGE && !m.n);
 struct lya_direct_frame park=f;
 park.qualify_fhd=true;park.flush_pipeline=true;
 init(&m);assert(lya_direct_present(&io,&park)==-EINVAL && !m.n);
 park.dma_address=park.physical_address=park.expected_current_address;
 assert(!lya_direct_present(&io,&park));
 init(&m);m.r[LYA_DIRECT_RDMA][8/4]=269;
 assert(lya_direct_present(&io,&park)==-ENODEV && !m.n);
 m.r[LYA_DIRECT_RDMA][12/4]=2339;
 assert(!lya_direct_present(&io,&park));
 init(&m);park.pitch=4352;park.size=4352ULL*2340;
 assert(lya_direct_present(&io,&park)==-EINVAL && !m.n);
 puts("DSS direct: guarded address, bypass, geometry and write-order host tests passed");
 return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='lya-direct-') as tmp:
 p=Path(tmp);(p/'linux').mkdir();(p/'linux/types.h').write_text('#include_next <linux/types.h>\ntypedef __u32 u32; typedef __u64 u64;\n')
 (p/'linux/errno.h').write_text('#include <asm-generic/errno.h>\n');(p/'test.c').write_text(code)
 subprocess.run(['cc','-std=gnu11','-Wall','-Wextra','-Werror','-I'+str(p),
  '-I'+str(root/'device/huawei/lya/ack/display'),'-I'+str(root/'work/kernel-ack-6.18/display-port/uapi/include'),str(p/'test.c'),'-o',str(p/'test')],check=True)
 subprocess.run([str(p/'test')],check=True)
