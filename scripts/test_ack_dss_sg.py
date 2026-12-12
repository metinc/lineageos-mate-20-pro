#!/usr/bin/env python3
"""Compile and exercise the actual private multi-buffer DSS scatterlist adapter."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory(prefix='lya-dss-sg-') as tmp:
    p = Path(tmp)
    (p/'linux').mkdir()
    (p/'asm').mkdir()
    (p/'linux/types.h').write_text('#include <stdbool.h>\n#include <stdint.h>\n#include <stddef.h>\ntypedef uint64_t u64;\n')
    (p/'linux/errno.h').write_text('#include <asm-generic/errno.h>\n')
    (p/'linux/string.h').write_text('#include <string.h>\n')
    (p/'linux/err.h').write_text('#include <stdint.h>\n#define ERR_PTR(e) ((void *)(intptr_t)(e))\n#define IS_ERR(p) ((uintptr_t)(p) >= (uintptr_t)-4095)\n#define PTR_ERR(p) ((intptr_t)(p))\n')
    (p/'linux/gfp.h').write_text('#define GFP_KERNEL 0\n#define GFP_DMA32 0\n#define __GFP_ZERO 0\n')
    (p/'linux/mm.h').write_text(r'''
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
struct page { void *mem; uint64_t phys; };
static struct page *pages[128];
static unsigned int count, freed;
static struct page *alloc_page(int flags) {
    (void)flags;
    struct page *p = malloc(sizeof(*p));
    if (!p) return NULL;
    p->mem = aligned_alloc(4096,4096);
    if (!p->mem) { free(p); return NULL; }
    p->phys = 0x100000 + (uint64_t)(count + 1) * 4096;
    pages[count++] = p;
    return p;
}
static void *page_address(struct page *p) { return p->mem; }
static uint64_t page_to_phys(struct page *p) { return p->phys; }
static struct page *virt_to_page(void *mem) {
    for (unsigned int i=0; i<count; i++) if (pages[i] && pages[i]->mem == mem) return pages[i];
    abort();
}
static void __free_page(struct page *p) {
    for (unsigned int i=0; i<count; i++) if (pages[i] == p) { pages[i]=NULL; break; }
    free(p->mem); free(p); freed++;
}
''')
    (p/'linux/scatterlist.h').write_text(r'''
#include <stdint.h>
struct scatterlist { struct page *page; unsigned int offset, length; uint64_t phys; };
struct sg_table { struct scatterlist *sgl; unsigned int orig_nents; };
#define for_each_sgtable_sg(sgt, sg, i) for ((i)=0; (i)<(sgt)->orig_nents && (((sg)=&(sgt)->sgl[i]),1); (i)++)
#define sg_page(sg) ((sg)->page)
#define sg_phys(sg) ((sg)->phys)
#define min_t(t,a,b) ((t)(a) < (t)(b) ? (t)(a) : (t)(b))
''')
    (p/'linux/slab.h').write_text('#include <stdlib.h>\n#define kvzalloc(n,f) calloc(1,n)\n#define kvfree(p) free(p)\n')
    (p/'linux/vmalloc.h').write_text('')
    (p/'asm/cacheflush.h').write_text('static void dcache_clean_poc(unsigned long a, unsigned long b) {(void)a;(void)b;}\n')
    test = r'''
#define __KERNEL__ 1
#include <assert.h>
#include <stdio.h>
#include "lya-dss-lpae-map.c"
int main(void) {
    struct page source = {0};
    struct scatterlist a[] = {{&source,0,4096,0x800000}, {&source,0,4096,0x910000}};
    struct scatterlist b[] = {{&source,0,8192,0xa00000}};
    struct sg_table sa = {a,2}, sb = {b,1};
    struct lya_dss_table *t = lya_dss_table_create();
    assert(!IS_ERR(t));
    assert(!lya_dss_table_map_sg(t,&sa,0x8000,8192));
    assert(!lya_dss_table_map_sg(t,&sb,0x20000,8192));
    assert(t->leaf[0][0].cpu[8] == (0x800000 | LYA_DSS_PAGE_FLAGS));
    assert(t->leaf[0][0].cpu[9] == (0x910000 | LYA_DSS_PAGE_FLAGS));
    assert(t->leaf[0][0].cpu[32] == (0xa00000 | LYA_DSS_PAGE_FLAGS));
    assert(t->leaf[0][0].cpu[33] == (0xa01000 | LYA_DSS_PAGE_FLAGS));
    assert(lya_dss_table_map_sg(t,&sa,0x8000,8192) == -EEXIST);
    assert(t->failed && lya_dss_table_map_sg(t,&sb,0x30000,8192) == -EINVAL);
    assert(!lya_dss_table_free_unpublished(t));
    t = lya_dss_table_create(); assert(!IS_ERR(t));
    assert(lya_dss_table_map_sg(t,&sa,0x8000,12288) == -ENOSPC);
    assert(t->failed); assert(!lya_dss_table_free_unpublished(t));
    t = lya_dss_table_create(); assert(!IS_ERR(t));
    b[0].offset = 1;
    assert(lya_dss_table_map_sg(t,&sb,0x8000,4096) == -EINVAL);
    assert(t->failed); assert(!lya_dss_table_free_unpublished(t));
    assert(PTR_ERR(lya_dss_table_from_sg(&sb,0x8000,4096)) == -EINVAL);
    b[0].offset = 0;
    t = lya_dss_table_from_sg(&sb,0x8000,8192);
    assert(!IS_ERR(t));
    assert(t->leaf[0][0].cpu[8] == (0xa00000 | LYA_DSS_PAGE_FLAGS));
    assert(!lya_dss_table_free_unpublished(t));
    assert(count == freed);
    puts("DSS multi-buffer SG: separate IOVAs, fragmented pages, errors and cleanup passed");
}
'''
    (p/'test.c').write_text(test)
    out = p/'test'
    subprocess.run(['cc','-std=gnu11','-Wall','-Wextra','-Werror','-Wno-unused-parameter',
                    '-I'+str(p),'-I'+str(root/'device/huawei/lya/ack/display'),
                    str(p/'test.c'),'-o',str(out)],check=True)
    subprocess.run([str(out)],check=True)
