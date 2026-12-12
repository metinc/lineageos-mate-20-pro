#!/usr/bin/env python3
"""Build the existing GPU/KMS test with externally allocated CMA DMA-BUFs."""
from pathlib import Path
import argparse
import subprocess
from build_ack_gpu_dmabuf_test import ROOT, WORK, SYSROOT, COMPILER, MESA, PRODUCT, sha

parser = argparse.ArgumentParser()
parser.add_argument('--output', type=Path, required=True)
parser.add_argument('--abi', choices=('32', '64'), default='64')
parser.add_argument('--skip-cpu-readback', action='store_true',
                    help='Compare GPU reuse without DMA-BUF CPU synchronization')
parser.add_argument('--render-only', action='store_true',
                    help='Compare repeated GPU rendering without submitting scanout')
parser.add_argument('--skip-display-import', action='store_true',
                    help='Render-only comparison without display DMA-BUF attachment')
parser.add_argument('--display-allocation', action='store_true',
                    help='Use original display-allocated buffers as a control')
parser.add_argument('--recreate-fbo', action='store_true',
                    help='Reimport the EGL image and recreate the FBO on each reuse')
parser.add_argument('--recreate-framebuffer-only', action='store_true',
                    help='Recreate only the FBO, preserving the EGL image and texture')
parser.add_argument('--recreate-texture', action='store_true',
                    help='Recreate texture and FBO while retaining the EGL image')
parser.add_argument('--frames', type=int, default=6, choices=range(1, 61),
                    help='Number of render-only reuse iterations')
parser.add_argument('--sync-before-readpixels', action='store_true',
                    help='Synchronize the DMA-BUF before GL pixel readback')
parser.add_argument('--report-loaded-mesa', action='store_true',
                    help='Record the libgallium mapping used by this process')
args = parser.parse_args()
assert not args.skip_display_import or args.render_only
assert not (args.skip_display_import and args.display_allocation)
assert sum((args.recreate_fbo, args.recreate_framebuffer_only, args.recreate_texture)) <= 1
out = args.output.resolve()
assert out.is_relative_to(ROOT / 'work')
display = ROOT / 'device/huawei/lya/ack/display'
source = (display / 'lya-gpu-scanout-test.c').read_text()
source = source.replace('#include <linux/sync_file.h>',
                        '#include <linux/sync_file.h>\n#include <linux/dma-heap.h>')
start = source.index(' b->dumb.width=TEST_WIDTH;')
end = source.index(' b->mapping=mmap(', start)
if not args.display_allocation:
    source = source[:start] + ''' b->dumb.width=TEST_WIDTH; b->dumb.height=TEST_HEIGHT; b->dumb.bpp=32;
 b->dumb.pitch=TEST_WIDTH*4U; b->dumb.size=(__u64)b->dumb.pitch*TEST_HEIGHT;
 struct dma_heap_allocation_data alloc={.len=b->dumb.size,.fd_flags=O_RDWR|O_CLOEXEC};
 int heap=open("/dev/dma_heap/default_cma_region",O_RDONLY|O_CLOEXEC);
 if (heap<0) return -1;
 int result=ioctl(heap,DMA_HEAP_IOCTL_ALLOC,&alloc); close(heap);
 if (result || (int)alloc.fd<0) return -1;
 b->dmafd=(int)alloc.fd;
 struct drm_prime_handle prime={.fd=b->dmafd};
 if (ioctl(fd,DRM_IOCTL_PRIME_FD_TO_HANDLE,&prime) || !prime.handle) return -1;
 b->dumb.handle=prime.handle;
 printf("GPU_KMS_EXTERNAL_CMA_IMPORTED bytes=%llu\\n",(unsigned long long)b->dumb.size);
''' + source[end:]
if args.skip_display_import:
    begin = source.index(' struct drm_prime_handle prime={.fd=b->dmafd};')
    end = source.index(' b->mapping=mmap(', begin)
    source = source[:begin] + ' (void)fd;\n' + source[end:]
    begin = source.index(' struct drm_mode_fb_cmd2 fb=', begin)
    end = source.index('\n return 0;', begin)
    source = source[:begin] + source[end:]
old = ''' if (glGetError()!=GL_NO_ERROR || pixel[channel]<250) return -1;
 for (unsigned i=0;i<3;i++) if (i!=channel && pixel[i]>5) return -1;'''
new = ''' GLenum err=glGetError();
 if (err!=GL_NO_ERROR || pixel[channel]<250) {
  fprintf(stderr,"GPU_READBACK_FAILED gl=%x rgba=%u,%u,%u,%u expected=%u\\n",err,pixel[0],pixel[1],pixel[2],pixel[3],channel);return -1;
 }
 for (unsigned i=0;i<3;i++) if (i!=channel && pixel[i]>5) {
  fprintf(stderr,"GPU_READBACK_WRONG rgba=%u,%u,%u,%u expected=%u\\n",pixel[0],pixel[1],pixel[2],pixel[3],channel);return -1;
 }'''
assert source.count(old) == 1
source = source.replace(old, new)
if args.sync_before_readpixels:
    anchor = ' unsigned char pixel[4]={0};'
    replacement = ''' glFinish();
 struct dma_buf_sync pre={.flags=DMA_BUF_SYNC_START|DMA_BUF_SYNC_READ};
 if (ioctl(b->dmafd,DMA_BUF_IOCTL_SYNC,&pre)) {perror("PRE_READ_SYNC_START");return -1;}
 pre.flags=DMA_BUF_SYNC_END|DMA_BUF_SYNC_READ;
 if (ioctl(b->dmafd,DMA_BUF_IOCTL_SYNC,&pre)) {perror("PRE_READ_SYNC_END");return -1;}
 unsigned char pixel[4]={0};'''
    assert source.count(anchor) == 1
    source = source.replace(anchor, replacement)
old = ' if (ioctl(b->dmafd,DMA_BUF_IOCTL_SYNC,&sync)) return -1;'
assert source.count(old) == 1
source = source.replace(old, ' if (ioctl(b->dmafd,DMA_BUF_IOCTL_SYNC,&sync)) {perror("DMA_BUF_SYNC_START");return -1;}')
source = source.replace(' int good=p[channel]>=250;',
                        ' unsigned char seen[4];memcpy(seen,p,sizeof(seen));\n int good=p[channel]>=250;')
old = ' if (ioctl(b->dmafd,DMA_BUF_IOCTL_SYNC,&sync) || !good) return -1;'
new = ''' if (ioctl(b->dmafd,DMA_BUF_IOCTL_SYNC,&sync)) {perror("DMA_BUF_SYNC_END");return -1;}
 if (!good) {fprintf(stderr,"CPU_READBACK_WRONG rgba=%u,%u,%u,%u expected=%u\\n",seen[0],seen[1],seen[2],seen[3],channel);return -1;}'''
assert source.count(old) == 1
source = source.replace(old, new)
if args.skip_cpu_readback:
    start = source.index(' struct dma_buf_sync sync={.flags=DMA_BUF_SYNC_START|DMA_BUF_SYNC_READ};')
    end = source.index('\n return 0;\n}', start)
    source = source[:start] + '\n /* GPU-only comparison: no CPU access or DMA_BUF_IOCTL_SYNC. */' + source[end:]
if args.render_only:
    anchor = ' puts("GPU_KMS_BOTH_BUFFERS_RENDERED_AND_READ_BACK");fflush(stdout);'
    replacement = ''' for (unsigned frame=0;frame<FRAME_COUNT;frame++) {
  unsigned index=frame&1U,channel=(frame+2U)%3U;
  if (render_test_buffer(dpy,&buffers[index],channel,create_image,image_texture)) {
   fprintf(stderr,"GPU_ONLY_RECYCLE_RENDER_FAILED frame=%u\\n",frame);goto out;
  }
  printf("GPU_ONLY_RECYCLE_FRAME %u\\n",frame);fflush(stdout);
 }
 puts("GPU_ONLY_RECYCLE_PASSED");result=0;goto out;'''
    replacement = replacement.replace('FRAME_COUNT', str(args.frames))
    assert source.count(anchor) == 1
    source = source.replace(anchor, replacement)
if args.recreate_fbo:
    old = ' } else glBindFramebuffer(GL_FRAMEBUFFER,b->fbo);'
    new = ''' } else {
  PFNEGLDESTROYIMAGEKHRPROC destroy_image=(PFNEGLDESTROYIMAGEKHRPROC)eglGetProcAddress("eglDestroyImageKHR");
  if (!destroy_image) return -1;
  glDeleteFramebuffers(1,&b->fbo);glDeleteTextures(1,&b->texture);
  if (!destroy_image(dpy,b->image)) return -1;
  b->fbo=0;b->texture=0;
  return render_test_buffer(dpy,b,channel,create_image,image_texture);
 }'''
    assert source.count(old) == 1
    source = source.replace(old, new)
if args.recreate_framebuffer_only:
    old = ' } else glBindFramebuffer(GL_FRAMEBUFFER,b->fbo);'
    new = ''' } else {
  glDeleteFramebuffers(1,&b->fbo);glGenFramebuffers(1,&b->fbo);
  glBindFramebuffer(GL_FRAMEBUFFER,b->fbo);
  glFramebufferTexture2D(GL_FRAMEBUFFER,GL_COLOR_ATTACHMENT0,GL_TEXTURE_2D,b->texture,0);
 }'''
    assert source.count(old) == 1
    source = source.replace(old, new)
if args.recreate_texture:
    old = ' } else glBindFramebuffer(GL_FRAMEBUFFER,b->fbo);'
    new = ''' } else {
  glDeleteFramebuffers(1,&b->fbo);glDeleteTextures(1,&b->texture);
  glGenTextures(1,&b->texture);glBindTexture(GL_TEXTURE_2D,b->texture);
  image_texture(GL_TEXTURE_2D,(GLeglImageOES)b->image);
  glGenFramebuffers(1,&b->fbo);glBindFramebuffer(GL_FRAMEBUFFER,b->fbo);
  glFramebufferTexture2D(GL_FRAMEBUFFER,GL_COLOR_ATTACHMENT0,GL_TEXTURE_2D,b->texture,0);
 }'''
    assert source.count(old) == 1
    source = source.replace(old, new)
if args.report_loaded_mesa:
    anchor = ' printf("GPU_KMS_RENDERER %s\\n",renderer);'
    replacement = ''' FILE *maps=fopen("/proc/self/maps","r");
 if (!maps) {perror("self maps");goto out;}
 char line[512];int found=0;
 while (fgets(line,sizeof(line),maps)) if (strstr(line,"libgallium_dri.so")) {
  printf("GPU_KMS_MESA_MAP %s",line);found=1;
 }
 fclose(maps);if (!found) {fprintf(stderr,"GPU_KMS_MESA_MAP_MISSING\\n");goto out;}
 printf("GPU_KMS_RENDERER %s\\n",renderer);'''
    assert source.count(anchor) == 1
    source = source.replace(anchor, replacement)
out.parent.mkdir(parents=True, exist_ok=True)
generated = out.with_suffix('.c')
generated.write_text(source)
target = 'aarch64-linux-android31' if args.abi == '64' else 'armv7a-linux-androideabi31'
libdir = 'lib64' if args.abi == '64' else 'lib'
mesa = WORK / 'candidate' / libdir
subprocess.run([str(COMPILER), '--target=' + target,
                '--sysroot=' + str(SYSROOT), '-B' + str(WORK / ('crt' + args.abi)),
                '-fuse-ld=lld', '-std=gnu11', '-O2', '-Wall', '-Wextra', '-Werror',
                '-ffunction-sections', '-fdata-sections', '-I' + str(display), str(generated),
                '-L' + str(mesa / 'egl'), '-L' + str(mesa), '-Wl,--gc-sections,-rpath-link,' + str(mesa),
                '-Wl,-rpath-link,' + str(PRODUCT / 'system' / libdir),
                '-l:libEGL_mesa.so', '-l:libGLESv2_mesa.so', '-o', str(out)], check=True)
print('CMA_GPU_SCANOUT_TEST_BUILT', sha(out))
