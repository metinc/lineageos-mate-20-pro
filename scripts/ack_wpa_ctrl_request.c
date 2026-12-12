/* SPDX-License-Identifier: Apache-2.0 */
/* AArch64 libc-free, UID0-only client for the Android/reference wlan0 control socket. */
static long sc(long n, long a, long b, long c, long d, long e) {
    register long x0 __asm__("x0")=a, x1 __asm__("x1")=b, x2 __asm__("x2")=c;
    register long x3 __asm__("x3")=d, x4 __asm__("x4")=e, x8 __asm__("x8")=n;
    __asm__ volatile("svc #0" : "+r"(x0) : "r"(x1), "r"(x2), "r"(x3), "r"(x4), "r"(x8) : "memory", "cc");
    return x0;
}
void *memset(void *p, int c, unsigned long n) {
    unsigned char *s=p; while(n--) *s++=(unsigned char)c; return p;
}
struct address { unsigned short family; char path[108]; };
int request_main(unsigned long *stack) {
    if (stack[0]!=2 || sc(175,0,0,0,0,0)!=0) return 64;
    const char *command=(const char *)stack[2];
    unsigned long len=0; while(command[len] && len<256) len++;
    if (!len || len==256) return 64;
    struct address local={0}, remote={0};
    local.family=remote.family=1;
    const char name[]="lya-wpa-", server[]="/data/vendor/wifi/wpa/sockets/wlan0";
    unsigned long pid=(unsigned long)sc(172,0,0,0,0,0);
    for (unsigned i=0;i<8;i++) local.path[1+i]=name[i];
    for (unsigned i=0;i<8;i++) local.path[9+i]="0123456789abcdef"[(pid>>(28-4*i))&15];
    for (unsigned i=0;i<sizeof(server);i++) remote.path[i]=server[i];
#ifdef LYA_WPA_REFERENCE_SOCKET_CONTEXT
    /* Label only this client's socket like the reference WLAN daemon.
     * No global policy or process-domain change; discarded on client exit. */
    const char attrpath[]="/proc/self/attr/sockcreate";
    const char context[]="u:r:wpa_hisi:s0";
    long attr=sc(56,-100,(long)attrpath,1|0x80000,0,0);
    if(attr<0) return 69;
    long written=sc(64,attr,(long)context,sizeof(context),0,0);
    sc(57,attr,0,0,0,0);
    if(written!=(long)sizeof(context)) return 69;
#endif
    long fd=sc(198,1,2|0x80000,0,0,0);
    if(fd<0) return 65;
    int result=66;
    if(sc(200,fd,(long)&local,19,0,0)<0) goto done;
    if(sc(203,fd,(long)&remote,2+sizeof(server),0,0)<0) {
        const char reference[]="/data/misc/wifi/sockets/wlan0";
        memset(remote.path,0,sizeof(remote.path));
        for(unsigned i=0;i<sizeof(reference);i++) remote.path[i]=reference[i];
        if(sc(203,fd,(long)&remote,2+sizeof(reference),0,0)<0) goto done;
    }
    if(sc(64,fd,(long)command,len,0,0)!=(long)len) goto done;
    struct { int fd; short events,revents; } pollfd={(int)fd,1,0};
    struct { long sec,nsec; } timeout={3,0};
    result=67;
    if(sc(73,(long)&pollfd,1,(long)&timeout,0,0)!=1 || !(pollfd.revents&1)) goto done;
    char reply[8192];
    long n=sc(63,fd,(long)reply,sizeof(reply),0,0);
    if(n<=0 || n==(long)sizeof(reply)) goto done;
    result=sc(64,1,(long)reply,n,0,0)==n ? 0 : 68;
 done:
    sc(57,fd,0,0,0,0); return result;
}
__attribute__((naked,noreturn)) void _start(void) {
    __asm__ volatile("mov x0, sp\nbl request_main\nmov x8, #93\nsvc #0\nb .");
}
