/* Host controls for the extracted production HHEE helper and ARM64 JIT driver.
 * No native generated instructions or hypervisor call execute in this test.
 */
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>

typedef uint8_t u8;
typedef uint32_t u32;
#define PAGE_SHIFT 12
#define PAGE_SIZE (1UL << PAGE_SHIFT)
#define GFP_KERNEL 0
#define HHEE_ENABLE 1
#define HHEE_LKM_UPDATE 0xC6001030UL
#define IS_ERR(p) ((uintptr_t)(p) >= (uintptr_t)-4095)
#define EXPORT_SYMBOL_GPL(symbol)
#define WARN_ON_ONCE(value) warn_once(!!(value))
#define pr_err(...) (log_count++)

struct user_struct { unsigned pages; };
struct bpf_prog_aux { struct bpf_prog *prog; struct user_struct *user; u32 jited_len; };
struct bpf_prog { unsigned len, pages; bool jited; void *bpf_func; struct bpf_prog_aux *aux; };
struct bpf_binary_header { u32 pages; u8 image[]; };
struct arm_smccc_res { unsigned long a0, a1, a2, a3; };
static struct bpf_prog original, clone;
static struct bpf_prog_aux auxiliary;
static struct user_struct user;
static unsigned long clarify_token = 0x123456789abcdef0UL;
static unsigned long hvc_result;
static int hhee_enabled, ro_result, rw_result, log_count, warning_count;
static int bpf_jit_enable, do_clone, alloc_fail, offset_fail;
static unsigned binary_pages, binary_free_count, clone_free_count, offset_free_count;
static unsigned charge_released, assertions;
static bool during_compile, locally_readonly;
static struct bpf_binary_header *allocation;
static void *generated_image;
static unsigned long hvc_args[8];
static char events[128];
static unsigned event_count;
static void check(bool ok) { assertions++; assert(ok); }
static void record(char event) { assert(event_count < sizeof(events)-1); events[event_count++]=event;events[event_count]=0; }
static void interpreter(void) { }
static int warn_once(int value) { if (value) warning_count++; return value; }
static int hhee_check_enable(void) { record('E'); return hhee_enabled; }
static void arm_smccc_hvc(unsigned long a0,unsigned long a1,unsigned long a2,unsigned long a3,
                          unsigned long a4,unsigned long a5,unsigned long a6,unsigned long a7,
                          struct arm_smccc_res *res)
{
    unsigned long values[]={a0,a1,a2,a3,a4,a5,a6,a7};
    record('H');memcpy(hvc_args,values,sizeof(values));res->a0=hvc_result;
    check(a0==HHEE_LKM_UPDATE && a3==clarify_token && !(a4|a5|a6|a7));
    if(during_compile) {
        check(locally_readonly && a1==(unsigned long)allocation && a2==2*PAGE_SIZE);
        check(original.bpf_func==(void *)interpreter && !original.jited);
        check(clone.bpf_func==(void *)interpreter && !clone.jited);
        check(auxiliary.jited_len==0);
    }
}
static void *kcalloc(size_t n,size_t size,int flags)
{ record('K');return offset_fail?NULL:calloc(n,size); }
static void kfree(void *p) { record('k');offset_free_count++;free(p); }
static struct bpf_prog *bpf_jit_blind_constants(struct bpf_prog *p)
{
    record('B');check(p==&original);
    if(do_clone) { clone.pages=4;user.pages=4;auxiliary.prog=&clone;return &clone; }
    return p;
}
static void __bpf_prog_uncharge(struct user_struct *u,unsigned pages)
{ check(u==&user && u->pages>=pages);u->pages-=pages;charge_released+=pages;record('U'); }
static void bpf_prog_clone_free(struct bpf_prog *p)
{ check(p==&original || p==&clone);clone_free_count++;p->aux=NULL;record('C'); }
static struct bpf_binary_header *bpf_jit_binary_alloc(unsigned len,u8 **image,unsigned alignment,void *fill)
{
    record('A');if(alloc_fail)return NULL;
    check(!allocation && binary_pages==0);allocation=calloc(2,PAGE_SIZE);check(allocation!=NULL);
    allocation->pages=2;binary_pages=2;*image=allocation->image+128;generated_image=*image;return allocation;
}
static void bpf_jit_binary_free(struct bpf_binary_header *p)
{
    record('F');check(p==allocation && binary_pages==2);
    check(!original.jited && !clone.jited && auxiliary.jited_len==0);
    binary_free_count++;binary_pages=0;free(p);allocation=NULL;
}
static int set_memory_ro(unsigned long addr,int pages)
{
    record('R');check(addr==(unsigned long)allocation && pages==2);
    check(!original.jited && !clone.jited && auxiliary.jited_len==0);
    locally_readonly=true; /* Model an error after a partial PTE update, too. */
    return ro_result;
}
static int set_memory_rw(unsigned long addr,int pages)
{
    record('W');check(addr==(unsigned long)allocation && pages==2);
    if(!rw_result)locally_readonly=false;return rw_result;
}
static void bpf_flush_icache(void *start,void *end)
{record('I');check(start==allocation && (char *)end>(char *)start);}
static void bpf_jit_dump(unsigned len,int size,int pass,void *image) {record('D');}
static void jit_fill_hole(void) { }
