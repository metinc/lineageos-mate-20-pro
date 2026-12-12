/* Actual ACK map_range/create_init_idmap + LYA helper; 4K host model. */
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
typedef uint64_t u64;
typedef uint64_t phys_addr_t;
typedef uint64_t ptdesc_t;
typedef struct { uint64_t val; } pte_t;
typedef pte_t pgd_t;
typedef pte_t pgprot_t;
#define __init
#define __initconst
#define __initdata
#define __section(name) __attribute__((section(name)))
#define asmlinkage
#define PAGE_SIZE 4096UL
#define PAGE_SHIFT 12
#define PAGE_MASK (~(PAGE_SIZE-1))
#define PAGE_ALIGN(x) (((x)+PAGE_SIZE-1)&PAGE_MASK)
#define PTRS_PER_PTE 512
#define PTDESC_TABLE_SHIFT 9
#ifndef IDMAP_ROOT_LEVEL
#define IDMAP_ROOT_LEVEL 0
#endif
#define CONT_PTE_SIZE 65536UL
#define PTE_TYPE_MASK 3UL
#define PMD_TYPE_SECT 1UL
#define PTE_TYPE_PAGE 3UL
#define PMD_TYPE_TABLE 3UL
#define PMD_TABLE_UXN (1UL<<60)
#define PTE_CONT (1UL<<52)
#define PROT_DEVICE_nGnRnE ((1UL<<54)|(1UL<<53)|(1UL<<51)|(1UL<<10)|(3UL<<8)|1)
#define U64_MAX UINT64_MAX
#define min(a,b) ((a)<(b)?(a):(b))
#define __pgprot(v) ((pgprot_t){(v)})
#define pgprot_val(v) ((v).val)
#define __pte(v) ((pte_t){(v)})
#define pte_none(v) (!(v).val)
#define __phys_to_pte_val(v) (v)
#define ADDR_MASK 0x0000fffffffff000UL
#define __pte_to_phys(v) ((v).val & ADDR_MASK)
#define PAGE_KERNEL_ROX __pgprot((1UL<<54)|(1UL<<10)|(3UL<<8)|0x81)
#define PAGE_KERNEL __pgprot(PROT_DEVICE_nGnRnE | (4UL<<2))
#define CONFIG_HUAWEI_LYA_DIAG 1
#ifndef TEST_TABLE_PAGES
#define TEST_TABLE_PAGES 64
#define TEST_TEXT 0x90000
#define TEST_INITDATA 0x500000
#define TEST_END 0x900000
#endif
static pgd_t tables[TEST_TABLE_PAGES*512] __attribute__((aligned(4096)));
#define init_idmap_pg_dir tables
#define init_idmap_pg_end (tables+TEST_TABLE_PAGES*512)
#define _stext ((void *)TEST_TEXT)
#define __initdata_begin ((void *)TEST_INITDATA)
#define _end ((void *)TEST_END)
#include "map-under-test.c"
static u64 lookup(u64 va, u64 *physical) {
 pte_t *p=tables;
 for(int level=IDMAP_ROOT_LEVEL;level<4;++level) {
  unsigned shift=12+(3-level)*9;
  u64 v=p[(va>>shift)&511].val;
  if(!v)return 0;
  if(level==3 || (level==2 && (v&3)==1)) {
   *physical=(v&ADDR_MASK)|(va&((1UL<<shift)-1));return v;
  }
  assert((v&3)==3);p=(pte_t *)(v&ADDR_MASK);
  assert(p>=tables && p<init_idmap_pg_end);
 }
 assert(0);return 0;
}
static unsigned validate(void) {
 const u64 ranges[][2]={{0x36500000,0x3a400000},{0xe8650000,0xe8651000},{0xe867d000,0xe867e000}};
 unsigned count=0;
 for(unsigned i=0;i<3;++i) {
  u64 pa=0;assert(!lookup(ranges[i][0]-4096,&pa));assert(!lookup(ranges[i][1],&pa));
  for(u64 va=ranges[i][0];va<ranges[i][1];va+=4096) {
   u64 pte=lookup(va,&pa);assert(pa==va);
   assert((pte&~(ADDR_MASK|3UL))==(PROT_DEVICE_nGnRnE&~3UL));++count;
  }
 }
 return count;
}
int main(void) {
 phys_addr_t next=(phys_addr_t)(tables+512), start=next;
 assert(lya_add_diag_idmap(tables,&next,start+8*4096));
 assert(next-start==(5-IDMAP_ROOT_LEVEL)*4096);assert(validate()==16130);
 for(unsigned i=(next-(phys_addr_t)tables)/8;i<TEST_TABLE_PAGES*512;++i)assert(tables[i].val==0);
 memset(tables,0,sizeof(tables));next=(phys_addr_t)(tables+512);
 assert(!lya_add_diag_idmap(tables,&next,next+7*4096));
 assert(!lya_add_diag_idmap(tables,&next,next-4096));
 for(unsigned i=0;i<TEST_TABLE_PAGES*512;++i)assert(tables[i].val==0);
 next=create_init_idmap(tables,0);assert(lya_diag_idmap_ready==LYA_DIAG_IDMAP_MAGIC);
 assert(validate()==16130);
 for(u64 va=TEST_TEXT;va<TEST_END;va+=4096) {
  u64 pa=0,pte=lookup(va,&pa);assert(pa==va);
  u64 prot=va<TEST_INITDATA?PAGE_KERNEL_ROX.val:PAGE_KERNEL.val;
  assert((pte&~(ADDR_MASK|3UL))==(prot&~3UL));
 }
 for(unsigned i=(next-(phys_addr_t)tables)/8;i<TEST_TABLE_PAGES*512;++i)assert(tables[i].val==0);
 printf("PASS: 16130 diagnostic pages, neighbors, NX/device attributes, %u-page bound, budget rejection, preserved kernel mappings\n",5-IDMAP_ROOT_LEVEL);
 return 0;
}
