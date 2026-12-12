/* SPDX-License-Identifier: GPL-2.0-only */
#include <stdbool.h>
#include <stdint.h>
#include <limits.h>
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define LYA_HHEE_JIT_HOST_TEST
#ifndef LYA_HHEE_JIT_HEADER
#define LYA_HHEE_JIT_HEADER "../../device/huawei/lya/ack/lya-hhee-jit.h"
#endif
static unsigned assertions, calls;
#define check(e) do { assertions++; if (!(e)) { \
 fprintf(stderr,"CHECK failed line %d: %s\n",__LINE__,#e); exit(1); } } while (0)

#ifdef CONFIG_HUAWEI_LYA_HHEE_JIT
#define PAGE_SHIFT 12
#define PAGE_SIZE (1UL << PAGE_SHIFT)
#define PAGE_MASK (~(PAGE_SIZE - 1UL))
#define SMCCC_RET_NOT_SUPPORTED (-1L)
#define DEFINE_MUTEX(n) int n
#define __init
#define device_initcall(fn) static int (*const registered_initcall)(void) = fn
#define check_add_overflow(a,b,p) __builtin_add_overflow(a,b,p)
#define pr_info(...) do {} while (0)
#define pr_info_ratelimited(...) do {} while (0)
#define pr_err_ratelimited(...) do {} while (0)
struct arm_smccc_res { unsigned long a0,a1,a2,a3; };
static bool mapped=true, board=true;
static unsigned queries, updates;
static unsigned long query_status, update_status, last_start, last_size;
static const unsigned long token=0x123abcUL;
static void mutex_lock(int *p) { check(!*p); *p=1; }
static void mutex_unlock(int *p) { check(*p==1); *p=0; }
static bool is_vmalloc_addr(const void *p) {
 return mapped && (uintptr_t)p>=0x100000UL && (uintptr_t)p<0x10000000000UL;
}
static bool of_machine_is_compatible(const char *s) {
 check(!strcmp(s,"huawei,lya"));return board;
}
static void arm_smccc_1_1_hvc(unsigned long,unsigned long,unsigned long,unsigned long,
                          unsigned long,unsigned long,unsigned long,unsigned long,
                          struct arm_smccc_res *);
#endif
#include LYA_HHEE_JIT_HEADER

#ifdef CONFIG_HUAWEI_LYA_HHEE_JIT
static void arm_smccc_1_1_hvc(unsigned long id,unsigned long a1,unsigned long a2,
 unsigned long a3,unsigned long a4,unsigned long a5,unsigned long a6,
 unsigned long a7,struct arm_smccc_res *res) {
 check(lya_hhee_jit_lock==1);check(!(a4|a5|a6|a7));
 *res=(struct arm_smccc_res){0};
 if(id==0xc6001089UL) {
  check(!(a1|a2|a3));queries++;res->a0=query_status;res->a1=token;
 } else {
  check(id==0xc6001082UL);check(a3==token);check(!(a1&4095));
  check(a2 && !(a2&4095));updates++;last_start=a1;last_size=a2;res->a0=update_status;
 }
}
static void reset(void) {
 check(lya_hhee_jit_lock==0);lya_hhee_jit_token_ready=false;lya_hhee_jit_token=0;
 mapped=board=true;queries=updates=0;query_status=update_status=last_start=last_size=0;
}
static int run(unsigned long address,unsigned long size) {
 calls++;int rc=lya_hhee_jit_authorize((void *)address,size);
 check(lya_hhee_jit_lock==0);return rc;
}
int main(void) {
 reset();board=false;check(registered_initcall()==-ENODEV);
 check(!queries && !updates && !lya_hhee_jit_token_ready);
 reset();check(registered_initcall()==0);
 check(queries==1 && !updates && lya_hhee_jit_token_ready);
 check(!run(0x100000,1));check(queries==1 && updates==1);
 reset();query_status=8;check(registered_initcall()==-EACCES);
 check(queries==1 && !updates && !lya_hhee_jit_token_ready);
 check(run(0x100000,1)==-EACCES);
 check(queries==2 && !updates && !lya_hhee_jit_token_ready);
 query_status=0;check(!run(0x100000,1));check(queries==3 && updates==1);
 reset();check(run(0,1)==-EINVAL);check(!queries && !updates);
 reset();check(run(0x100000,0)==-EINVAL);check(!queries && !updates);
 reset();check(run(ULONG_MAX-10,100)==-EOVERFLOW);check(!queries && !updates);
 reset();check(run(ULONG_MAX-4095,4000)==-EOVERFLOW);check(!queries && !updates);
 reset();mapped=false;check(run(0x100000,1)==-EINVAL);check(!queries && !updates);
 reset();board=false;check(run(0x100000,1)==-ENODEV);check(!queries && !updates);
 reset();query_status=(unsigned long)-1;check(run(0x100000,1)==-EOPNOTSUPP);
 check(queries==1 && !updates && !lya_hhee_jit_token_ready);
 query_status=0;check(!run(0x100000,1));check(queries==2 && updates==1);
 reset();update_status=1;check(run(0x100000,1)==-EACCES);check(updates==1);
 update_status=0;check(!run(0x101000,1));check(queries==1 && updates==2);
 reset();update_status=ULONG_MAX;check(run(0x100000,1)==-EACCES);
 reset();query_status=1;check(run(0x100000,1)==-EACCES);
 check(queries==1 && !updates && !lya_hhee_jit_token_ready);
 const unsigned long sizes[]={1,16,255,4096,4097,8192};
 for(unsigned long off=0;off<4096;off+=257) {
  for(unsigned i=0;i<sizeof(sizes)/sizeof(sizes[0]);i++) {
   reset();check(!run(0x100000+off,sizes[i]));check(last_start==0x100000);
   unsigned long pages=(off+sizes[i]+4095)/4096;
   check(last_size==pages*4096 && queries==1 && updates==1);
   check(!run(0x110000,1));check(queries==1 && updates==2);
  }
 }
 printf("HHEE_HELPER_HOST_PASSED calls=%u assertions=%u\n",calls,assertions);
 return 0;
}
#else
int main(void) {
 check(!lya_hhee_jit_authorize(NULL,0));calls++;
 check(!lya_hhee_jit_authorize((void *)0x100000,4096));calls++;
 printf("HHEE_DISABLED_HOST_PASSED calls=%u assertions=%u\n",calls,assertions);
 return 0;
}
#endif
