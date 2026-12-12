#!/usr/bin/env python3
"""Compile production RGB register mapping and corroborate Huawei references."""
from pathlib import Path
import re
import subprocess
import tempfile

root=Path(__file__).resolve().parents[1]
old=(root/'work/kernel-screen-log/kernel/source/drivers/video/fbdev/hisi/dss/hisi_overlay_utils.c').read_text()
new=(root/'work/reference/huawei-lya-harmony4/dfc-selected/Code_Opensource/kernel/drivers/video/fbdev/hisi/dss/overlay/hisi_dss_dfc.c').read_text()
headers=[root/'work/kernel-screen-log/kernel/source/drivers/hisi/ap/platform/kirin980/soc_dss_interface.h',
         root/'work/reference/huawei-lya-harmony4/dfc-selected/Code_Opensource/kernel/drivers/hisi/ap/platform/kirin980/soc_dss_interface.h']
for header in headers:
 text=header.read_text()
 for enum, expected in [('dss_dfc_format',{'DFC_PIXEL_FORMAT_XRGB_8888':5,'DFC_PIXEL_FORMAT_ARGB_8888':6,
                                            'DFC_PIXEL_FORMAT_XBGR_8888':12,'DFC_PIXEL_FORMAT_ABGR_8888':13}),
                        ('dss_dma_format',{'DMA_PIXEL_FORMAT_ARGB_8888':5,'DMA_PIXEL_FORMAT_XRGB_8888':6})]:
  body=text.split('enum '+enum+' {',1)[1].split('};',1)[0]
  names=[x.strip().split('=')[0].strip() for x in body.split(',') if x.strip()]
  for name,value in expected.items(): assert names.index(name)==value, (header,name)
for token in ('HISI_FB_PIXEL_FORMAT_RGBX_8888','HISI_FB_PIXEL_FORMAT_RGBA_8888',
              'HISI_FB_PIXEL_FORMAT_BGRX_8888','HISI_FB_PIXEL_FORMAT_BGRA_8888',
              'DFC_PIXEL_FORMAT_XBGR_8888','DFC_PIXEL_FORMAT_ABGR_8888',
              'DFC_PIXEL_FORMAT_XRGB_8888','DFC_PIXEL_FORMAT_ARGB_8888','hisi_rb_swap'):
 assert token in old and token in new, token
for pixel, dfc in [('RGBX','XBGR'),('RGBA','ABGR'),('BGRX','XRGB'),('BGRA','ARGB')]:
 name='HISI_FB_PIXEL_FORMAT_'+pixel+'_8888'
 target='DFC_PIXEL_FORMAT_'+dfc+'_8888'
 assert re.search(r'case\s+'+name+r':\s*ret\s*=\s*'+target+r'\s*;',old), name
 assert re.search(r'\{\s*'+name+r'\s*,\s*'+target+r'\s*\}',new), name
for pair,dma in [(('RGBX','BGRX'),'XRGB'),(('RGBA','BGRA'),'ARGB')]:
 names=['HISI_FB_PIXEL_FORMAT_'+p+'_8888' for p in pair]
 assert re.search(r'case\s+'+names[0]+r':\s*case\s+'+names[1]+r':\s*ret\s*=\s*DMA_PIXEL_FORMAT_'+dma+r'_8888\s*;',old), names
for text in (old,new):
 swap=text.split('static int hisi_rb_swap(int format)',1)[1].split('static int hisi_uv_swap',1)[0]
 for pixel in ('BGRX','BGRA'):
  assert 'case HISI_FB_PIXEL_FORMAT_'+pixel+'_8888:' in swap
 for pixel in ('RGBX','RGBA'):
  assert 'case HISI_FB_PIXEL_FORMAT_'+pixel+'_8888:' not in swap
code=r'''
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include "lya-dss-format.h"
int main(void) {
 struct { u32 format, dma, dfc; } cases[]={
  {DRM_FORMAT_ARGB8888,0x28,0x8c}, {DRM_FORMAT_XRGB8888,0x30,0x8a},
  {DRM_FORMAT_ABGR8888,0x28,0x1a}, {DRM_FORMAT_XBGR8888,0x30,0x18},
 };
 for (unsigned int i=0;i<4;i++) {
  u32 a=0,b=0;
  assert(!lya_dss_format_registers(cases[i].format,0xa5000107,0x55aa0000,&a,&b));
  assert(a==((0xa5000107 & ~(0x1fU<<3)) | cases[i].dma));
  assert(b==(0x55aa0000 | cases[i].dfc));
 }
 u32 a=0x1234,b=0x5678;
 assert(lya_dss_format_registers(0,0,0,&a,&b)==-EINVAL && a==0x1234 && b==0x5678);
 assert(lya_dss_format_registers(DRM_FORMAT_ARGB8888,0,0,0,&b)==-EINVAL);
 puts("DSS RGB mapping: four DRM formats, register preservation and rejection passed");
}
'''
with tempfile.TemporaryDirectory(prefix='lya-dss-format-') as tmp:
 p=Path(tmp); (p/'linux').mkdir(); (p/'linux/types.h').write_text('#include_next <linux/types.h>\ntypedef __u32 u32;\n')
 (p/'linux/errno.h').write_text('#include <asm-generic/errno.h>\n'); (p/'test.c').write_text(code)
 subprocess.run(['cc','-std=gnu11','-Wall','-Wextra','-Werror','-I'+str(p),
                 '-I'+str(root/'device/huawei/lya/ack/display'),
                 '-I'+str(root/'work/kernel-ack-6.18/display-port/uapi/include'),str(p/'test.c'),'-o',str(p/'test')],check=True)
 subprocess.run([str(p/'test')],check=True)
