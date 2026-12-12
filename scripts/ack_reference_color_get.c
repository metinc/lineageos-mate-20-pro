/* SPDX-License-Identifier: Apache-2.0 */
/* Read-only Huawei V501 effect GET; raw LUT output belongs in ignored work/. */
#include <stdbool.h>
#include <stdint.h>
#include <linux/ioctl.h>
#define BIT(n) (1U << (n))
#include "hisi_dss.h"
#include "hisi_display_effect_dssv501.h"
static long call(long n, long a, long b, long c) {
    register long x0 __asm__("x0") = a;
    register long x1 __asm__("x1") = b;
    register long x2 __asm__("x2") = c;
    register long x8 __asm__("x8") = n;
    __asm__ volatile("svc #0" : "+r"(x0) : "r"(x1), "r"(x2), "r"(x8) : "memory", "cc");
    return x0;
}
_Static_assert(AUXILIARY_PANEL_IDX == 2, "GET routes through auxiliary fb2");
_Static_assert(sizeof(struct dss_effect_info) == 1744, "installed V501 ABI size");
_Static_assert(HISIFB_EFFECT_INFO_GET == 0x46d04d62U, "installed GET command");
static struct dss_effect_info info;
static struct {
    uint32_t header[8];
    uint32_t gamma[6][257], igm[3][257];
    uint32_t gmp_low[4913], gmp_high[4913], xcc[2][12];
} result;
static int emit(int fd, const void *data, unsigned long bytes) {
    while (bytes) {
        long n = call(64, fd, (long)data, bytes);
        if (n == -4) continue;
        if (n <= 0 || (unsigned long)n > bytes) return 1;
        data = (const char *)data + n;
        bytes -= n;
    }
    return 0;
}
int probe_main(unsigned long *stack) {
    if (stack[0] != 1 || call(174,0,0,0) != 0) return 64;
    uint32_t *words = &result.gamma[0][0];
    unsigned count = (sizeof(result)-sizeof(result.header))/4;
    for (unsigned i=0;i<count;i++) words[i]=0xdeadbeef;
    info.modules = DSS_EFFECT_MODULE_GAMMA | DSS_EFFECT_MODULE_LCP_GMP |
                   DSS_EFFECT_MODULE_LCP_IGM | DSS_EFFECT_MODULE_LCP_XCC;
    info.gamma.gamma_r_table=result.gamma[0]; info.gamma.gamma_g_table=result.gamma[1];
    info.gamma.gamma_b_table=result.gamma[2]; info.gamma.gamma_r_table_pre=result.gamma[3];
    info.gamma.gamma_g_table_pre=result.gamma[4]; info.gamma.gamma_b_table_pre=result.gamma[5];
    info.lcp.igm_r_table=result.igm[0]; info.lcp.igm_g_table=result.igm[1]; info.lcp.igm_b_table=result.igm[2];
    info.lcp.gmp_table_low32=result.gmp_low; info.lcp.gmp_table_high4=result.gmp_high;
    info.lcp.xcc_table=result.xcc[0]; info.lcp.xcc_table_pre=result.xcc[1];
    long fd=call(56,-100,(long)"/dev/graphics/fb2",0x80000); /* O_RDONLY|O_CLOEXEC */
    if (fd<0) return 65;
    long rc=call(29,fd,HISIFB_EFFECT_INFO_GET,(long)&info);
    call(57,fd,0,0);
    if (rc) {
        char msg[]="COLOR_GET_IOCTL_FAILED rc=0000000000000000\n";
        const char *hex="0123456789abcdef";
        for (unsigned i=0;i<16;i++) msg[sizeof("COLOR_GET_IOCTL_FAILED rc=")-1+i]=hex[((unsigned long)rc >> (60-4*i)) & 15];
        emit(2,msg,sizeof(msg)-1);return 66;
    }
    for (unsigned i=0;i<count;i++) if (words[i]==0xdeadbeef) return 67;
    uint32_t hdr[]={0x4c594143,1,HISIFB_EFFECT_INFO_GET,sizeof(info),257,4913,12,13};
    for (unsigned i=0;i<8;i++) result.header[i]=hdr[i];
    return emit(1,&result,sizeof(result)) ? 68 : 0;
}
__attribute__((naked,noreturn)) void _start(void) {
    __asm__ volatile("mov x0, sp\nbl probe_main\nmov x8, #93\nsvc #0\nb .");
}
