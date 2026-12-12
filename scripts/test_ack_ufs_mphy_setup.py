#!/usr/bin/env python3
"""Compare the port with actual Huawei setup functions, using recorded I/O."""
import hashlib,json,os,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
UFS=ROOT/'device/huawei/lya/ack/ufs'
OUT=ROOT/'work/kernel-ack-6.18/ufs-port/setup-tests'
PRE=r'''
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <errno.h>
#include "lya-ufs-mphy-setup.h"
struct event {unsigned int kind,a,s,v;};
struct ctx {struct event e[256];unsigned int n,fail,disable,code,bad_readback;int error;};
static int record(struct ctx *c,unsigned int k,unsigned int a,unsigned int s,unsigned int v){assert(c->n<256);c->e[c->n++]=(struct event){k,a,s,v};return c->n==c->fail?(c->error?c->error:-EIO):0;}
static int set(void *p,unsigned int a,unsigned int s,unsigned int v){struct ctx*c=p;int r=record(c,1,a,s,v);if(!r&&a==0xd0c1)c->disable=v;return r;}
static int get(void *p,unsigned int a,unsigned int s,unsigned int *v){struct ctx*c=p;*v=a==0xd0c1?(c->bad_readback?0:c->disable):0x20;return record(c,2,a,s,*v);}
static int crw(void *p,unsigned int a,unsigned int v){return record(p,3,a,0,v);}
static int crr(void *p,unsigned int a,unsigned int *v){struct ctx*c=p;*v=a==0x200c?c->code:0x20;return record(c,4,a,0,*v);}
static int upload(void *p){return record(p,5,0,0,0);}
static int hibern(void *p){return record(p,6,0,0,0);}
static const struct lya_mphy_setup_ops ops={set,get,crw,crr,upload,hibern};
#define RX_CANNOT_DISABLE 1U
#define RX_VCO_VREF 2U
#define BIT_RX_DISABLE_OVR_EN_WR 0x10
#define EFUSE_RHOLD_BIT (1U<<22)
#define SCDEEPSLEEPED_OFFSET 8
#define likely(x) (x)
#define pr_info(...) ((void)0)
#define pr_warn(...) ((void)0)
#define pr_err(...) ((void)0)
#define UIC_ARG_MIB_SEL(a,s) (((unsigned int)(a)<<16)|(s))
struct ufs_kirin_host {unsigned int caps,rhold;struct ctx *ctx;};
struct fake_host {int is_emulator;};
struct ufs_hba {struct ufs_kirin_host *priv;struct fake_host *host;};
static unsigned int ufs_sctrl_readl(struct ufs_kirin_host*h,unsigned int reg){assert(reg==8);return h->rhold?EFUSE_RHOLD_BIT:0;}
static int ufshcd_dme_set(struct ufs_hba*h,unsigned int a,unsigned int v){return set(h->priv->ctx,a>>16,a&65535,v);}
static int ufshcd_dme_get(struct ufs_hba*h,unsigned int a,unsigned int *v){return get(h->priv->ctx,a>>16,a&65535,v);}
static uint16_t ufs_kirin_mphy_read(struct ufs_hba*h,uint16_t a){unsigned int v;assert(crr(h->priv->ctx,a,&v)==0);return v;}
static void ufs_kirin_mphy_write(struct ufs_hba*h,uint16_t a,uint16_t v){assert(crw(h->priv->ctx,a,v)==0);}
static int ufs_update_hc_fw(struct ufs_hba*h){return upload(h->priv->ctx);}
static int ufs_kirin_check_hibern8(struct ufs_hba*h){return hibern(h->priv->ctx);}
'''
POST=r'''
int main(void){unsigned int cases=0,failures=0;
 for(unsigned int flags=0;flags<8;flags++)for(unsigned int code=0;code<16;code++){
  struct ctx vendor={.code=code},port={.code=code};struct fake_host fh={0};
  struct ufs_kirin_host kh={.caps=flags&3,.rhold=(flags>>2)&1,.ctx=&vendor};struct ufs_hba h={&kh,&fh};
  struct lya_mphy_setup_options opt={flags&1,(flags>>1)&1,(flags>>2)&1};
  assert(ufs_kirin_dme_setup_snps_asic_mphy(&h)==0);
  assert(lya_mphy_setup(&ops,&port,&opt)==0);
  assert(vendor.n==port.n&&memcmp(vendor.e,port.e,port.n*sizeof(port.e[0]))==0);cases++;
  if(!code)for(unsigned int n=1;n<=port.n;n++){struct ctx fail={.code=code,.fail=n};assert(lya_mphy_setup(&ops,&fail,&opt)==-EIO);assert(fail.n==n);failures++;}
 }
 struct lya_mphy_setup_options zero={0};struct ctx wrong={.bad_readback=1};
 assert(lya_mphy_setup(&ops,&wrong,&zero)==-EPROTO);for(unsigned int i=0;i<wrong.n;i++)assert(wrong.e[i].kind!=6);
 struct ctx positive={.fail=1,.error=7};assert(lya_mphy_setup(&ops,&positive,&zero)==-EREMOTEIO&&positive.n==1);
 struct ctx invalid={0};struct lya_mphy_setup_options bad={.rhold=2};
 assert(lya_mphy_setup(&ops,&invalid,&bad)==-EINVAL&&invalid.n==0);
 printf("MPHY_SETUP_VENDOR_TRACE_PASS %u cases %u failure positions\n",cases,failures);
}
'''

def extract(text,signature):
 start=text.index(signature);begin=text.index('{',start);end=begin+1;depth=1
 while depth:
  depth+=(text[end]=='{')-(text[end]=='}');end+=1
 return text[start:end]+'\n'

def main():
 OUT.mkdir(parents=True,exist_ok=True)
 vendor=ROOT/'work/kernel-screen-log/kernel/source/drivers/scsi/ufs/ufs-cancer.c'
 s=vendor.read_text();test=OUT/'test.c'
 test.write_text(PRE+extract(s,'static void mphy_amplitude_glitch_workaround(')+extract(s,'int ufs_kirin_dme_setup_snps_asic_mphy(')+POST)
 exe=OUT/'test'
 subprocess.run(['cc','-std=c11','-Wall','-Wextra','-Werror','-I'+str(UFS),'-fsanitize=address,undefined',str(test),str(UFS/'lya-ufs-mphy-setup.c'),'-o',str(exe)],check=True)
 result=subprocess.check_output([str(exe)],text=True,env={**os.environ,'ASAN_OPTIONS':'detect_leaks=0'})
 if 'PASS 128 cases' not in result:raise RuntimeError(result)
 report={'status':'actual_huawei_success_traces_match_port','success_cases':128,'stdout':result,
         'inputs':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in [vendor,UFS/'lya-ufs-mphy-setup.c',UFS/'lya-ufs-mphy-setup.h',test]},
         'scope':'Actual source function bodies with I/O stubs; does not execute UIC hardware or actual firmware upload.',
         'hardware_tested':False,'deviations':['Port stops on each callback error. Vendor ignores many errors.','Unexpected VS_mphy_disable readback is fatal in the port, only warned in vendor source.']}
 (ROOT/'reports/kernel-ack-ufs-mphy-setup-tests.json').write_text(json.dumps(report,indent=2)+'\n')
 print(result,end='')
if __name__=='__main__':main()
