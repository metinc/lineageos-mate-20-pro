/* SPDX-License-Identifier: Apache-2.0 */
/* RAM-only Android kernel API probe. Run with --check in the diagnostic ACK.
 * Binder ABI queries are not a Binder transaction/service-manager test.
 * No storage, physical mappings, persistent settings or reboot operations.
 */
#include <asm-generic/unistd.h>
#include <linux/android/binder.h>
#include <linux/dma-heap.h>
#include <linux/dma-buf.h>
#include <linux/dm-ioctl.h>
#include <linux/fcntl.h>
#include <linux/mman.h>
#include <linux/memfd.h>
#include <linux/sched.h>
#include <linux/utsname.h>
#include <linux/mount.h>
typedef unsigned long size_t;
static long call(long n, long a, long b, long c, long d, long e, long f)
{
	register long x0 __asm__("x0") = a, x1 __asm__("x1") = b;
	register long x2 __asm__("x2") = c, x3 __asm__("x3") = d;
	register long x4 __asm__("x4") = e, x5 __asm__("x5") = f;
	register long x8 __asm__("x8") = n;
	__asm__ volatile("svc #0" : "+r"(x0) : "r"(x1), "r"(x2), "r"(x3),
			 "r"(x4), "r"(x5), "r"(x8) : "memory", "cc");
	return x0;
}
static int equal(const char *a, const char *b)
{
	while (*a && *a == *b) {
		a++;
		b++;
	}
	return *a == *b;
}
static void log_value(const char *stage, long value)
{
	char buffer[160], digits[24];
	unsigned int n = 0, count = 0;
	while (*stage && n < 100)
		buffer[n++] = *stage++;
	buffer[n++] = ' ';
	if (value < 0)
		buffer[n++] = '-';
	unsigned long v = value < 0 ? -(unsigned long)value : (unsigned long)value;
	do {
		digits[count++] = '0' + v % 10;
		v /= 10;
	} while (v);
	while (count)
		buffer[n++] = digits[--count];
	buffer[n++] = '\n';
	call(__NR_write, 1, (long)buffer, n, 0, 0, 0);
}

static int binder(const char *path)
{
 long fd=call(__NR_openat,-100,(long)path,O_RDWR|O_CLOEXEC,0,0,0);
 if(fd<0){log_value(path,fd);return 1;}
 struct binder_version version={0};
 long rc=call(__NR_ioctl,fd,BINDER_VERSION,(long)&version,0,0,0);
 log_value(path,rc ? rc : version.protocol_version);
 int failed=rc || version.protocol_version!=BINDER_CURRENT_PROTOCOL_VERSION;
 struct binder_write_read empty={0};
 if(!failed){rc=call(__NR_ioctl,fd,BINDER_WRITE_READ,(long)&empty,0,0,0);log_value("BINDER_EMPTY_WRITE_READ",rc);failed=rc || empty.read_consumed || empty.write_consumed;}
 call(__NR_close,fd,0,0,0,0,0);return failed;
}
static int heap(void)
{
 long fd=call(__NR_openat,-100,(long)"/dev/dma_heap/system",O_RDWR|O_CLOEXEC,0,0,0);
 if(fd<0){log_value("DMA_HEAP_OPEN",fd);return 1;}
 struct dma_heap_allocation_data alloc={.len=65536,.fd_flags=O_RDWR|O_CLOEXEC};
 long rc=call(__NR_ioctl,fd,DMA_HEAP_IOCTL_ALLOC,(long)&alloc,0,0,0);
 call(__NR_close,fd,0,0,0,0,0);log_value("DMA_HEAP_ALLOC",rc);
 if(rc)return 1;
 int result=1; long map=call(__NR_mmap,0,alloc.len,PROT_READ|PROT_WRITE,MAP_SHARED,alloc.fd,0);
 if((unsigned long)map>=(unsigned long)-4095)goto close;
 struct dma_buf_sync sync={.flags=DMA_BUF_SYNC_START|DMA_BUF_SYNC_WRITE};
 if(call(__NR_ioctl,alloc.fd,DMA_BUF_IOCTL_SYNC,(long)&sync,0,0,0))goto unmap;
 unsigned char *ptr=(void*)map;
 for(unsigned int i=0;i<alloc.len;i++)ptr[i]=(unsigned char)(0xa5^(i*17));
 sync.flags=DMA_BUF_SYNC_END|DMA_BUF_SYNC_WRITE;
 if(call(__NR_ioctl,alloc.fd,DMA_BUF_IOCTL_SYNC,(long)&sync,0,0,0))goto unmap;
 if(call(__NR_munmap,map,alloc.len,0,0,0,0))goto close;
 map=call(__NR_mmap,0,alloc.len,PROT_READ,MAP_SHARED,alloc.fd,0);
 if((unsigned long)map>=(unsigned long)-4095)goto close;
 sync.flags=DMA_BUF_SYNC_START|DMA_BUF_SYNC_READ;
 if(call(__NR_ioctl,alloc.fd,DMA_BUF_IOCTL_SYNC,(long)&sync,0,0,0))goto unmap;
 ptr=(void*)map; unsigned int mismatches=0;
 for(unsigned int i=0;i<alloc.len;i++)mismatches+=ptr[i]!=(unsigned char)(0xa5^(i*17));
 log_value("DMA_HEAP_REMAPPED_MISMATCHES",mismatches);
 sync.flags=DMA_BUF_SYNC_END|DMA_BUF_SYNC_READ;
 if(call(__NR_ioctl,alloc.fd,DMA_BUF_IOCTL_SYNC,(long)&sync,0,0,0))goto unmap;
 result=!!mismatches;
unmap: if(call(__NR_munmap,map,alloc.len,0,0,0,0))result=1;
close: if(call(__NR_close,alloc.fd,0,0,0,0,0))result=1;
 return result;
}
static int mapper(void)
{
 long fd=call(__NR_openat,-100,(long)"/dev/mapper/control",O_RDWR|O_CLOEXEC,0,0,0);
 if(fd<0){log_value("DM_OPEN",fd);return 1;}
 struct dm_ioctl data={.version={DM_VERSION_MAJOR,0,0},.data_size=sizeof(data)};
 long rc=call(__NR_ioctl,fd,DM_VERSION,(long)&data,0,0,0);
 log_value("DM_VERSION_IOCTL",rc);log_value("DM_VERSION_MAJOR",data.version[0]);
 call(__NR_close,fd,0,0,0,0,0);return rc || data.version[0]!=DM_VERSION_MAJOR;
}
int lya_main(unsigned long *stack)
{
 char **argv=(char**)(stack+1);
 if(stack[0]!=2 || !equal(argv[1],"--check"))return 64;
 struct new_utsname uts;
 if(call(__NR_getuid,0,0,0,0,0,0) || call(__NR_uname,(long)&uts,0,0,0,0,0))return 1;
 if(!equal(uts.machine,"aarch64"))return 1;
 long rc=call(__NR_unshare,CLONE_NEWNS,0,0,0,0,0);
 log_value("PRIVATE_MOUNT_NAMESPACE",rc);if(rc)return 1;
 rc=call(__NR_mount,0,(long)"/",0,MS_REC|MS_PRIVATE,0,0);
 if(rc){log_value("PRIVATE_MOUNT_PROPAGATION",rc);return 1;}
 const char *point="/mnt/lya-binder-probe";
 rc=call(__NR_mkdirat,-100,(long)point,0700,0,0,0);
 if(rc && rc!=-17){log_value("BINDERFS_MKDIR",rc);return 1;}
 rc=call(__NR_mount,(long)"binder",(long)point,(long)"binder",MS_NOSUID|MS_NOEXEC,0,0);
 log_value("BINDERFS_MOUNT",rc);if(rc)return 1;
 /* Binderfs creates CONFIG_ANDROID_BINDER_DEVICES at mount time. */
 int failed=binder("/mnt/lya-binder-probe/binder") |
            binder("/mnt/lya-binder-probe/hwbinder") |
            binder("/mnt/lya-binder-probe/vndbinder");
 failed|=heap();failed|=mapper();
 rc=call(__NR_umount2,(long)point,0,0,0,0,0);
 log_value("BINDERFS_UNMOUNT",rc);failed|=!!rc;
 log_value("ANDROID_PRIMITIVES_EXIT",failed);return failed;
}
__attribute__((naked,noreturn)) void _start(void)
{
 __asm__ volatile("mov x0, sp\nbl lya_main\nmov x8, #94\nsvc #0\nb .");
}
