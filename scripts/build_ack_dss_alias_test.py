#!/usr/bin/env python3
"""Build the guarded, external DMA-BUF alias KMS diagnostic."""
import hashlib
import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from elftools.elf.elffile import ELFFile
from build_ack_gpu_dmabuf_test import ROOT, WORK, SYSROOT, COMPILER, MESA, PRODUCT, sha, verify_uapi

SOURCE=ROOT/'device/huawei/lya/ack/display/lya-dss-alias-test.c'
OUTPUT=WORK/'lya-dss-alias-test'
ack=ROOT/'work/kernel-ack-6.18/display-port/uapi/include'
code='''#include <linux/dma-heap.h>\n#include <drm/drm.h>\n#include <stddef.h>\nconst unsigned long vals[]={DMA_HEAP_IOCTL_ALLOC,sizeof(struct dma_heap_allocation_data),offsetof(struct dma_heap_allocation_data,fd),DRM_IOCTL_PRIME_FD_TO_HANDLE,sizeof(struct drm_prime_handle)};\n'''
with tempfile.TemporaryDirectory(prefix='lya-alias-uapi-') as temp:
 p=Path(temp);(p/'test.c').write_text(code)
 for name in ('linux/dma-heap.h','drm/drm.h','drm/drm_mode.h'):
  dst=p/'ack'/name;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ack/name,dst)
 sections=[]
 for idx,include in enumerate(([],['-I'+str(p/'ack')])):
  obj=p/f'test{idx}.o'
  subprocess.run([str(COMPILER),'--target=aarch64-linux-android31','--sysroot='+str(SYSROOT),'-std=gnu11','-Wall','-Werror',*include,'-c',str(p/'test.c'),'-o',str(obj)],check=True)
  with obj.open('rb') as f:sections.append(ELFFile(f).get_section_by_name('.rodata').data())
 assert sections[0]==sections[1],'NDK and kernel alias ioctl ABI differ'
 abi=hashlib.sha256(sections[0]).hexdigest()
cmd=[str(COMPILER),'--target=aarch64-linux-android31','--sysroot='+str(SYSROOT),
 '-B'+str(WORK/'crt64'),'-fuse-ld=lld','-std=gnu11','-O2','-Wall','-Wextra','-Werror',
 '-ffunction-sections','-fdata-sections',str(SOURCE),'-L'+str(MESA/'egl'),'-L'+str(MESA),
 '-Wl,--gc-sections,-rpath-link,'+str(MESA),'-Wl,-rpath-link,'+str(PRODUCT/'system/lib64'),
 '-l:libEGL_mesa.so','-l:libGLESv2_mesa.so','-o',str(OUTPUT)]
subprocess.run(cmd,check=True,cwd=ROOT)
with OUTPUT.open('rb') as f:
 elf=ELFFile(f);assert elf.elfclass==64 and elf['e_machine']=='EM_AARCH64'
 assert next(x for x in elf.iter_segments() if x['p_type']=='PT_INTERP').get_interp_name()=='/system/bin/linker64'
 assert not any(t.entry.d_tag in ('DT_RPATH','DT_RUNPATH') for t in elf.get_section_by_name('.dynamic').iter_tags())
qemu=shutil.which('qemu-aarch64');bundle=WORK/'gpu-diag-bundle-v1';result='not_available'
if qemu and bundle.exists():
 cmd=[qemu,'-E','LD_LIBRARY_PATH='+str(bundle/'lib64'),str(bundle/'bin/linker64'),str(OUTPUT)]
 p=subprocess.run(cmd,capture_output=True,text=True,timeout=20);assert p.returncode==64 and 'usage:' in p.stderr
 p=subprocess.run(cmd+['--run'],capture_output=True,text=True,timeout=20);assert p.returncode==1 and 'ALIAS_REQUIRED_DIAGNOSTIC_MISSING' in p.stderr
 result='usage_and_missing_diagnostic_rejected'
inputs=[SOURCE,ROOT/'device/huawei/lya/ack/display/lya-gpu-scanout-test.c',ROOT/'device/huawei/lya/ack/display/lya-gpu-dmabuf-test.c',Path(__file__)]
report={'status':'alias_diagnostic_built_not_device_tested','inputs':{str(p.relative_to(ROOT)):sha(p) for p in inputs},'binary':{'path':str(OUTPUT.relative_to(ROOT)),'sha256':sha(OUTPUT)},'base_uapi_sha256':verify_uapi(),'alias_uapi_sha256':abi,'emulation':result,'limitations':['External CMA alias test is not device tested.','Alias rejection and fence state do not prove physical DMA retirement.']}
(ROOT/'reports/ack-dss-alias-test-build.json').write_text(json.dumps(report,indent=2)+'\n')
print('ALIAS_DIAGNOSTIC_BUILT',report['binary']['sha256'])
