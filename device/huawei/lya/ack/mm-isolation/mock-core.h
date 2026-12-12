#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdarg.h>
#include <errno.h>
typedef unsigned long long u64;
typedef long long s64;
typedef struct { int counter; } atomic_t;
typedef struct { u64 counter; } atomic64_t;
#define atomic_read(x) ((x)->counter)
#define atomic_read_acquire atomic_read
#define atomic_set(x,v) ((x)->counter=(v))
#define atomic_set_release atomic_set
#define atomic_inc(x) (++(x)->counter)
#define atomic_inc_return atomic_inc
#define atomic_inc_return_relaxed atomic_inc
static int atomic_cmpxchg(atomic_t *a,int old,int value) { int r=a->counter;if(r==old)a->counter=value;return r; }
#define atomic_cmpxchg_relaxed atomic_cmpxchg
#define atomic64_read(x) ((x)->counter)
#define READ_ONCE(x) (x)
#define WRITE_ONCE(x,v) ((x)=(v))
#define smp_store_release(p,v) (*(p)=(v))
#define smp_load_acquire(p) (*(p))
static unsigned int mock_cmpxchg(unsigned int *p,unsigned int old,unsigned int value) { unsigned int r=*p;if(r==old)*p=value;return r; }
#define cmpxchg_relaxed mock_cmpxchg
#define PAGE_SIZE 4096UL
#define PAGE_MASK (~(PAGE_SIZE-1))
#define PFN_PHYS(x) ((x)*PAGE_SIZE)
#define ARRAY_SIZE(x) (sizeof(x)/sizeof((x)[0]))
#define PF_KTHREAD 1
#define VM_GROWSDOWN 1
#define VM_READ 2
#define VM_IO 4
#define VM_PFNMAP 8
#define VM_MIXEDMAP 16
struct pt_regs { unsigned long sp,pc;u64 regs[31],orig_x0;int syscallno;bool user; };
typedef struct { u64 value; } pte_t;
typedef pte_t pgd_t;
typedef pte_t p4d_t;
typedef pte_t pud_t;
typedef pte_t pmd_t;
typedef int spinlock_t;
struct mm_struct;
struct page { unsigned long pfn;int refs;bool reserved,anon;unsigned char data[PAGE_SIZE]; };
struct vm_area_struct { unsigned long vm_start,vm_end,vm_flags;bool anonymous;struct mm_struct *mm; };
struct mm_struct { pgd_t *pgd;pte_t pte;struct {atomic64_t id;} context;int users,refs;bool busy,mapped;struct vm_area_struct vma;struct page page; };
struct task_struct { int pid,flags;struct mm_struct *mm;struct pt_regs regs; };
static struct task_struct task;
static struct task_struct *current=&task;
static int cpus=1,irq=0,ptl_held,mmap_held,prints,walks,copies, assertions,delay_count,copy_error,expected_copies_at_print=-1;
static struct mm_struct parent_mm,child_mm,other_mm;
static int num_online_cpus(void) {return cpus;}
static bool is_global_init(struct task_struct *t){return t->pid==1;}
static struct pt_regs *task_pt_regs(struct task_struct *t){return &t->regs;}
static bool user_mode(struct pt_regs *r){return r->user;}
static unsigned long instruction_pointer(struct pt_regs *r){return r->pc;}
static int task_pid_nr(struct task_struct *t){return t->pid;}
static int in_interrupt(void){return irq;}
static void mmgrab(struct mm_struct *m){m->refs++;}
static void mmdrop(struct mm_struct *m){assert(m->refs>0);m->refs--;}
static bool mmget_not_zero(struct mm_struct *m){if(!m->users)return false;m->users++;return true;}
static void mmput(struct mm_struct *m){assert(m->users>0);m->users--;}
static bool mmap_read_trylock(struct mm_struct *m){if(m->busy)return false;mmap_held++;return true;}
static void mmap_read_unlock(struct mm_struct *m){(void)m;assert(mmap_held>0);mmap_held--;}
#define __pa(p) ((unsigned long)(p))
static struct vm_area_struct *find_vma(struct mm_struct *m,unsigned long a){return a<m->vma.vm_end?&m->vma:NULL;}
static bool vma_is_anonymous(struct vm_area_struct *v){return v->anonymous;}
static pgd_t *pgd_offset(struct mm_struct *m,unsigned long a){(void)a;assert(!ptl_held);walks++;return m->pgd;}
#define pgd_none(p) (!(p).value)
#define pgd_bad(p) ((p).value==1)
#define p4d_none pgd_none
#define p4d_bad pgd_bad
#define pud_none pgd_none
#define pud_bad pgd_bad
#define pmd_none pgd_none
#define pmd_bad pgd_bad
#define pud_leaf(p) ((p).value==2)
#define pmd_leaf pud_leaf
static p4d_t *p4d_offset(pgd_t *p,unsigned long a){(void)a;return p;}
static pud_t *pud_offset(p4d_t *p,unsigned long a){(void)a;return p;}
static pmd_t *pmd_offset(pud_t *p,unsigned long a){(void)a;return p;}
static pte_t *pte_offset_map_lock(struct mm_struct *m,pmd_t *p,unsigned long a,spinlock_t **l){(void)p;(void)a;(void)l;if(!m->mapped)return NULL;assert(!ptl_held);ptl_held++;return &m->pte;}
static pte_t ptep_get(pte_t *p){assert(ptl_held);return *p;}
#define pte_val(p) ((p).value)
#define pte_valid(p) (!!((p).value&1))
#define pte_user(p) (!!((p).value&64))
#define pte_pfn(p) (((p).value>>12)&0xfffffffffULL)
static bool pfn_valid(unsigned long p){return p==0x100||p==0x200;}
static struct page *vm_normal_page(struct vm_area_struct *v,unsigned long a,pte_t p){(void)a;(void)p;assert(ptl_held);return &v->mm->page;}
#define PageReserved(p) ((p)->reserved)
#define PageAnon(p) ((p)->anon)
static void get_page(struct page *p){p->refs++;}
static void put_page(struct page *p){assert(p->refs>0);p->refs--;}
static void pte_unmap_unlock(pte_t *p,spinlock_t *l){(void)p;(void)l;assert(ptl_held);ptl_held--;}
static unsigned long page_to_pfn(struct page *p){return p->pfn;}
static void *__va(unsigned long a){if(a==PFN_PHYS(0x100))return parent_mm.page.data;if(a==PFN_PHYS(0x200))return child_mm.page.data;assert(0);return NULL;}
static long copy_from_kernel_nofault(void *d,const void *s,size_t n){assert(!ptl_held&&!mmap_held);copies++;if(copy_error)return copy_error;memcpy(d,s,n);return 0;}
static void pr_emerg(const char *format,...){(void)format;assert(!ptl_held&&!mmap_held);assert(expected_copies_at_print<0||copies>=expected_copies_at_print);prints++;}

static void mdelay(unsigned int ms){assert(ms==100);assert(!ptl_held&&!mmap_held);assert(parent_mm.page.refs==1&&child_mm.page.refs==1);delay_count++;}
