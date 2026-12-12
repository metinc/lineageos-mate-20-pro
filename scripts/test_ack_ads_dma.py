#!/usr/bin/env python3
"""Check extracted ADS streaming DMA functions with a host DMA stand-in."""
import argparse
import json
from pathlib import Path
import subprocess

from build_ack_modem_rnic_check import ROOT, sha
from test_ack_appvcom_startup import function
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('build', type=Path)
parser.add_argument('output', type=Path)
args = parser.parse_args()
build, out = args.build.resolve(), args.output.resolve()
if not out.is_relative_to(ROOT / 'work'):
    parser.error('test outputs must remain under work/')
rows = json.loads((build / 'commands.json').read_text())
row = next(row for row in rows if row['source'].endswith('/AdsCtx.c'))
source = build / 'source' / row['source']
if row['exit_code'] or sha(source) != row['patched_sha256']:
    raise SystemExit('Requires unchanged successful ADS compilation')
out.mkdir(parents=True, exist_ok=False)
ctx = source.read_text(encoding='latin1')
src=r'''
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
typedef unsigned VOS_UINT32;
typedef unsigned char VOS_UINT8;
typedef void VOS_VOID;
typedef uintptr_t dma_addr_t;
typedef struct { dma_addr_t ulDmaAddr; unsigned mapped_len; } ADS_IMM_MEM_CB_STRU;
typedef struct {
    unsigned char buf[2048], *data;
    unsigned len, capacity;
    bool fragmented;
    ADS_IMM_MEM_CB_STRU cb;
} IMM_ZC_STRU;
struct device { int unused; };
static struct device device;
static struct device *dma_dev = &device;
static unsigned maps, unmaps, frees, last_len, last_direction;
static bool fail_map;
#define DMA_TO_DEVICE 1
#define DMA_FROM_DEVICE 2
#define ADS_GET_IPF_DEV() dma_dev
#define ADS_IMM_MEM_CB(skb) (&(skb)->cb)
#define skb_headlen(skb) ((skb)->len)
#define skb_tailroom(skb) ((skb)->capacity - ((skb)->data - (skb)->buf) - (skb)->len)
#define skb_is_nonlinear(skb) ((skb)->fragmented)
#define VOS_NULL_PTR NULL
#define check_add_overflow __builtin_add_overflow
#define ADS_DBG_DL_ADQ_ALLOC_SYS_MEM_FAIL_NUM(x) ((void)(x))
#define ADS_DBG_DL_ADQ_ALLOC_SYS_MEM_SUCC_NUM(x) ((void)(x))
static dma_addr_t dma_map_single(struct device *dev, void *ptr, unsigned len, unsigned dir)
{
    assert(dev == &device && ptr);
    ++maps;
    last_len = len;
    last_direction = dir;
    return fail_map ? UINTPTR_MAX : 0x40003000;
}
static bool dma_mapping_error(struct device *dev, dma_addr_t addr)
{
    assert(dev == &device);
    return addr == UINTPTR_MAX;
}
static void dma_unmap_single(struct device *dev, dma_addr_t addr, unsigned len, unsigned dir)
{
    assert(dev == &device && addr == 0x40003000);
    assert(len == last_len && dir == last_direction);
    ++unmaps;
}
static IMM_ZC_STRU *IMM_ZcStaticAlloc(unsigned len)
{
    IMM_ZC_STRU *skb = calloc(1, sizeof(*skb));
    assert(skb && len <= sizeof(skb->buf));
    skb->capacity = len;
    skb->data = skb->buf;
    return skb;
}
#define IMM_ZcReserve(skb,len) ((skb)->data += (len))
static void IMM_ZcFreeAny(IMM_ZC_STRU *skb)
{
    assert(!skb->cb.mapped_len);
    ++frees;
    free(skb);
}
'''
src+='\n'.join(function(ctx,x) for x in ('bool ADS_IPF_MemMapRequset(', 'VOS_VOID ADS_IPF_MemUnmapRequset(', 'IMM_ZC_STRU* ADS_IPF_AllocMem('))
src+=r'''
int main(void)
{
    IMM_ZC_STRU *skb = IMM_ZcStaticAlloc(512);
    skb->len = 128;
    dma_dev = NULL;
    assert(!ADS_IPF_MemMapRequset(skb, 128, 1) && !maps);
    dma_dev = &device;
    assert(!ADS_IPF_MemMapRequset(skb, 0, 1) && !maps);
    assert(!ADS_IPF_MemMapRequset(skb, 129, 1) && !maps);
    assert(!ADS_IPF_MemMapRequset(skb, 385, 0) && !maps);
    skb->fragmented = true;
    assert(!ADS_IPF_MemMapRequset(skb, 128, 1) && !maps);
    skb->fragmented = false;
    fail_map = true;
    assert(!ADS_IPF_MemMapRequset(skb, 128, 1) && maps == 1 && !skb->cb.mapped_len);
    fail_map = false;
    assert(ADS_IPF_MemMapRequset(skb, 128, 1) && maps == 2 && last_direction == DMA_TO_DEVICE);
    skb->len = 64;
    ADS_IPF_MemUnmapRequset(skb, 64, 1);
    ADS_IPF_MemUnmapRequset(skb, 64, 1);
    assert(unmaps == 1);
    IMM_ZcFreeAny(skb);
    assert(!ADS_IPF_AllocMem(0, UINT32_MAX, 14) && maps == 2);
    fail_map = true;
    assert(!ADS_IPF_AllocMem(0, 448, 14) && maps == 3 && frees == 2 && unmaps == 1);
    fail_map = false;
    skb = ADS_IPF_AllocMem(0, 448, 14);
    assert(skb && skb->data == skb->buf + 14 && skb->capacity == 462);
    assert(last_len == 448 && last_direction == DMA_FROM_DEVICE);
    ADS_IPF_MemUnmapRequset(skb, 56, 0);
    assert(unmaps == 2);
    IMM_ZcFreeAny(skb);
    return 0;
}
'''
unit=out/'dma.c'
unit.write_bytes(src.encode('latin1'))
compiler = ROOT / 'work/kernel-ack-6.18/prebuilts/clang/host/linux-x86/clang-r584948c/bin/clang'
subprocess.run([compiler,'-std=gnu11','-Wall','-Wextra','-Werror','-Wno-unused-parameter','-fsanitize=address,undefined',unit,'-o',out/'dma'],check=True)
subprocess.run([out/'dma'],check=True)
print('ADS DMA failure, bounds, and map/unmap symmetry checks passed')
