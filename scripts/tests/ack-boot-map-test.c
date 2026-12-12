/* Actual ACK mapper and provisional-table helper, with bounded host memory. */
#include "model.h"
#include "map-under-test.c"
#define MIN_KIMG_ALIGN 0x200000UL
#include "lya-boot-map.h"
static pgd_t storage[18*512] __attribute__((aligned(4096)));
static pgd_t identity_before[TEST_TABLE_PAGES*512];
static pgd_t *const root = storage + 512;
static struct lya_boot_segment segments[6];
static u64 bounds[7] = {TEST_START, TEST_TEXT, TEST_RODATA, TEST_INITTEXT,
                       TEST_INITDATA, TEST_DATA, TEST_END};

static void reset_segments(void) {
 for (unsigned i=0;i<6;++i)
  segments[i]=(struct lya_boot_segment){bounds[i],bounds[i+1],
                                      i==1 || i==3 ? PAGE_KERNEL_ROX : PAGE_KERNEL};
 memset(storage,0xa5,sizeof(storage));
}
static u64 lookup_boot(u64 va,u64 *pa) {
 pte_t *p=root;
 for (unsigned level=4-CONFIG_PGTABLE_LEVELS;level<4;++level) {
  unsigned shift=12+(3-level)*9;u64 v=p[(va>>shift)&511].val;
  if(!v)return 0;
  if(level==3 || (level==2 && (v&3)==1)) {
   *pa=(v&ADDR_MASK)|(va&((1UL<<shift)-1));return v;
  }
  assert((v&3)==3);p=(pte_t *)(v&ADDR_MASK);
  assert(p>=root && p+512<=root+16*512);
 }
 assert(0);return 0;
}
static unsigned run_valid(void) {
 phys_addr_t next=lya_build_boot_map(root,(phys_addr_t)(root+16*512),segments);
 assert(next>(phys_addr_t)root && next<=(phys_addr_t)(root+16*512));
 for(unsigned i=0;i<512;++i) {
  assert(storage[i].val==0xa5a5a5a5a5a5a5a5UL);
  assert(storage[17*512+i].val==0xa5a5a5a5a5a5a5a5UL);
 }
 for(unsigned i=(next-(phys_addr_t)root)/8;i<16*512;++i)assert(root[i].val==0);
 u64 va=(KIMAGE_VADDR+0x80000)&~PAGE_OFFSET,pa=0;
 assert(!lookup_boot(va-4096,&pa));
 assert(!lookup_boot(va+segments[5].end-0x80000,&pa));
 for(unsigned i=0;i<6;++i)
  for(u64 addr=segments[i].start;addr<segments[i].end;addr+=4096) {
   u64 pte=lookup_boot(va+addr-0x80000,&pa);assert(pa==addr);
   assert((pte&~(ADDR_MASK|3UL))==(segments[i].prot.val&~3UL));
  }
 assert(!memcmp(tables,identity_before,sizeof(tables)));
 return (next-(phys_addr_t)root)/4096;
}
static void reject(pgd_t *p,phys_addr_t end) {
 assert(!lya_build_boot_map(p,end,segments));
 for(unsigned i=0;i<18*512;++i)assert(storage[i].val==0xa5a5a5a5a5a5a5a5UL);
}
int main(void) {
 create_init_idmap(tables,0);memcpy(identity_before,tables,sizeof(tables));
 reset_segments();unsigned exact=run_valid();
 reset_segments();u64 worst[]={0x80000,0x801000,0x1002000,0x1803000,0x2004000,0x2805000,0x4080000};
 for(unsigned i=0;i<6;++i){segments[i].start=worst[i];segments[i].end=worst[i+1];}
 unsigned large=run_valid();
 reset_segments();phys_addr_t end=(phys_addr_t)(root+16*512);
 reject(root,end-4096);reject(root,(phys_addr_t)root-4096);reject(root+1,end);
 segments[0].start=0;reject(root,end);
 reset_segments();segments[5].end=0x4081000;reject(root,end);
 reset_segments();segments[1].end+=1;reject(root,end);
 reset_segments();segments[1].start=segments[1].end+4096;reject(root,end);
 reset_segments();segments[4].start+=4096;reject(root,end);
 printf("PASS: exact=%u pages, 64MiB boundary=%u pages, all translations/permissions, canaries, unchanged identity map, 8 invalid inputs rejected without writes\n",exact,large);
}
