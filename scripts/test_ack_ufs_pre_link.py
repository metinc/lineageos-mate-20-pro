#!/usr/bin/env python3
"""Run the actual original/patched ACK link-startup function with host stubs."""
import hashlib
import json
from pathlib import Path
import subprocess

ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/'work/kernel-ack-6.18'
OUT=BASE/'ufs-port/pre-link-test'

STUBS=r'''
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdio.h>
typedef unsigned int u32;
#define UFSHCD_QUIRK_PRE_LINK_ERRORS_FATAL (1U<<29)
#define UFSHCD_QUIRK_PERFORM_LINK_STARTUP_ONCE (1U<<26)
#define UFSHCD_QUIRK_BROKEN_LCC (1U<<2)
#define PRE_CHANGE 0
#define POST_CHANGE 1
#define DME_LINKSTARTUP_RETRIES 3
#define UFS_EVT_LINK_STARTUP_FAIL 0
#define REG_UIC_ERROR_CODE_PHY_ADAPTER_LAYER 0x38
#define dev_err(...) ((void)0)
struct ufs_hba { unsigned int quirks; int pre, post, dme, dme_calls, reset_calls, events, operational; void *dev; };
static int ufshcd_is_ufs_dev_active(struct ufs_hba *h) { (void)h;return 1; }
static int ufshcd_vops_link_startup_notify(struct ufs_hba *h, int state) { return state==PRE_CHANGE?h->pre:h->post; }
static int ufshcd_dme_link_startup(struct ufs_hba *h) { h->dme_calls++;return h->dme; }
static int ufshcd_is_device_present(struct ufs_hba *h) { (void)h;return 1; }
static void ufshcd_update_evt_hist(struct ufs_hba *h, int event,u32 ret) { (void)event;(void)ret;h->events++; }
static int ufshcd_hba_enable(struct ufs_hba *h) {h->reset_calls++;return 0;}
static void ufshcd_init_pwr_info(struct ufs_hba *h) {(void)h;}
static void ufshcd_print_pwr_info(struct ufs_hba *h) {(void)h;}
static int ufshcd_disable_device_tx_lcc(struct ufs_hba *h) {(void)h;return 0;}
static int ufshcd_readl(struct ufs_hba *h,unsigned int r) {(void)h;(void)r;return 0;}
static int ufshcd_make_hba_operational(struct ufs_hba *h) {h->operational++;return 0;}
static void trace_android_vh_ufs_link_startup(struct ufs_hba *h,int r) {(void)h;(void)r;}
'''
MAIN=r'''
int main(void) {
 const int pre[]={0,-EIO,7};const int dme[]={0,-ETIMEDOUT};const int post[]={0,-ENODEV};
 unsigned int cases=0;
 for(unsigned int a=0;a<3;a++)for(unsigned int b=0;b<2;b++)for(unsigned int c=0;c<2;c++) {
  struct ufs_hba old={.pre=pre[a],.dme=dme[b],.post=post[c]}, now=old;
  assert(baseline_link(&old)==patched_link(&now));assert(old.dme_calls==now.dme_calls);assert(old.operational==now.operational);cases++;
 }
 for(unsigned int a=0;a<3;a++) {
  struct ufs_hba h={.quirks=UFSHCD_QUIRK_PRE_LINK_ERRORS_FATAL,.pre=pre[a]};
  assert(patched_link(&h)==pre[a]);
  if(pre[a])assert(h.dme_calls==0&&h.reset_calls==0&&h.operational==0&&h.events==1);
  else assert(h.dme_calls==1&&h.operational==1);
  cases++;
 }
 printf("ACTUAL_ACK_PRE_LINK_TEST_PASS %u cases\n",cases);
}
'''


def extract(path,name):
    s=path.read_text();marker='static int ufshcd_link_startup(struct ufs_hba *hba)'
    start=s.index(marker);begin=s.index('{',start);level=1;end=begin+1
    while level:
        level+=(s[end]=='{')-(s[end]=='}');end+=1
    return s[start:end].replace('ufshcd_link_startup(',name+'(',1)


def main():
    original=BASE/'common/drivers/ufs/core/ufshcd.c'
    patched=BASE/'ufs-kernel/drivers/ufs/core/ufshcd.c'
    OUT.mkdir(parents=True,exist_ok=True)
    test=OUT/'test.c'
    test.write_text(STUBS+extract(original,'baseline_link')+'\n'+extract(patched,'patched_link')+MAIN)
    exe=OUT/'test'
    subprocess.run(['cc','-std=c11','-Wall','-Wextra','-Werror','-fsanitize=undefined',str(test),'-o',str(exe)],check=True)
    result=subprocess.check_output([str(exe)],text=True)
    if 'PASS 15 cases' not in result:
        raise RuntimeError(result)
    report={'status':'passed_actual_ack_link_function_with_host_stubs','case_count':15,
            'scope':'Original and patched function bodies, mocked hardware/dependencies; not a running kernel.',
            'inputs':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in [original,patched,test]},
            'stdout':result,'hardware_tested':False}
    (ROOT/'reports/kernel-ack-ufs-pre-link-tests.json').write_text(json.dumps(report,indent=2)+'\n')
    print(result,end='')


if __name__=='__main__':
    main()
