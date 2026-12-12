#!/usr/bin/env python3
"""Compare actual Huawei and ACK-adapter link functions using I/O stubs."""
import hashlib,json,os,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
UFS=ROOT/'device/huawei/lya/ack/ufs'
OUT=ROOT/'work/kernel-ack-6.18/ufs-port/link-tests'
STUBS=r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <errno.h>
typedef uint32_t u32;
struct event {unsigned int k,a,s,v;};
struct fixture {struct event e[128];unsigned int n,fail,gear,mk2,phy_disabled,sticky_loaded;unsigned int hci[128],sys[128];};
static struct fixture *active;
static int event(unsigned int k,unsigned int a,unsigned int s,unsigned int v){assert(active->n<128);active->e[active->n++]=(struct event){k,a,s,v};return active->n==active->fail?-EIO:0;}
static unsigned int readl(void *p){uintptr_t ptr=(uintptr_t)p,sys=(uintptr_t)active->sys,hci=(uintptr_t)active->hci;unsigned int k,a;if(ptr>=sys&&ptr<sys+sizeof(active->sys)){k=6;a=ptr-sys;}else{assert(ptr>=hci&&ptr<hci+sizeof(active->hci));k=8;a=ptr-hci;}unsigned int v=*(unsigned int*)p;(void)event(k,a,0,v);return v;}
static void writel(unsigned int v,void *p){uintptr_t ptr=(uintptr_t)p,sys=(uintptr_t)active->sys;unsigned int k,a;if(ptr>=sys&&ptr<sys+sizeof(active->sys)){k=7;a=ptr-sys;}else{k=9;a=ptr-(uintptr_t)active->hci;}(void)event(k,a,0,v);if(active->sticky_loaded&&k==7&&a==0xec)v|=1U<<27;*(unsigned int*)p=v;}
#define pr_info(...) ((void)0)
#define pr_warn(...) ((void)0)
#define pr_err(...) ((void)0)
#define UIC_ARG_MIB_SEL(a,s) (((unsigned int)(a)<<16)|(s))
#define UIC_ARG_MIB(a) UIC_ARG_MIB_SEL(a,0)
#define USE_HISI_MPHY_TC 2
#define BROKEN_CLK_GATE_BYPASS 1
#define UFSHCD_CAP_AUTO_HIBERN8 1
#define REG_CONTROLLER_AHIT 0x18
#define REG_AUTO_HIBERNATE_IDLE_TIMER 0x18
#define UFS_AHIT_AH8ITV_MASK 0x3ffU
#define CLOCK_GATE_BYPASS 0x18
#define UFS_SYSCTRL 0x5c
#define MASK_UFS_CLK_GATE_BYPASS 0x3fU
#define MASK_UFS_SYSCRTL_BYPASS 0x3f0000U
#define LP_AH8_PGE (1U<<17)
#define LP_PGE (1U<<16)
#define UFS_REG_OCPTHRTL 0xc0
#define PMIC_CLK_UFS_EN_ADDR(x) 0x43
#define PMIC_CLK_UFS_FRE_CTRL1_ADDR(x) 0x2e3
#define IS_ERR_OR_NULL(x) (!(x))
struct ufs_hba;
struct ufs_kirin_host {struct ufs_hba*hba;unsigned int caps,tx_equalizer;void*sys;};
struct ufs_hba {struct ufs_kirin_host*priv;unsigned int caps,is_hs_gear4_dev;void*mmio_base;};
struct lya_ufs_soc_ack {void*sys;void*lifecycle_lock;void*pmic;bool faulted;};
struct lya_mphy_setup_options {unsigned int rx_cannot_disable,rx_vco_vref,rhold;};
struct lya_ufs_link_ack {struct ufs_hba*hba;struct lya_ufs_soc_ack*soc;const unsigned short*firmware;unsigned int firmware_words;struct lya_mphy_setup_options phy_options;unsigned int tx_equalizer;bool broken_clk_gate_bypass,auto_h8,gear4_refclk;};
static int validate_link(struct lya_ufs_link_ack*l){return l->soc->faulted?-EUCLEAN:0;}
static int dset(unsigned int a,unsigned int s,unsigned int v){return event(1,a,s,v);}
static int dget(unsigned int a,unsigned int*v){*v=a==0x1587?active->gear:active->mk2;return event(2,a,0,*v);}
static int link_set(struct lya_ufs_link_ack*l,unsigned int a,unsigned int s,unsigned int v){(void)l;return dset(a,s,v);}
static int link_get(struct lya_ufs_link_ack*l,unsigned int a,unsigned int*v){(void)l;return dget(a,v);}
static int ufshcd_dme_set(struct ufs_hba*h,unsigned int a,unsigned int v){(void)h;return dset(a>>16,a&65535,v);}
static int ufshcd_dme_get(struct ufs_hba*h,unsigned int a,unsigned int*v){(void)h;return dget(a>>16,v);}
static unsigned int ufshcd_readl(struct ufs_hba*h,unsigned int a){return readl(h->mmio_base+a);}
static void ufshcd_writel(struct ufs_hba*h,unsigned int v,unsigned int a){writel(v,h->mmio_base+a);}
static void ufshcd_rmwl(struct ufs_hba*h,unsigned int mask,unsigned int v,unsigned int a){unsigned int x=ufshcd_readl(h,a);ufshcd_writel(h,(x&~mask)|v,a);}
static void ufs_sys_ctrl_clr_bits(struct ufs_kirin_host*h,unsigned int mask,unsigned int a){unsigned int x=readl(h->sys+a);writel(x&~mask,h->sys+a);}
static int ufs_kirin_dme_setup_snps_asic_mphy(struct ufs_hba*h){(void)h;return event(3,0,0,0);}
static int lya_mphy_ack_setup(struct ufs_hba*h,void*sys,void*lock,const unsigned short*w,unsigned int n,const struct lya_mphy_setup_options*o){(void)h;(void)sys;(void)lock;(void)w;(void)n;(void)o;return event(3,0,0,0);}
static void hisi_mphy_updata_temp_sqvref(struct ufs_hba*h,struct ufs_kirin_host*k){(void)h;assert(!(k->caps&USE_HISI_MPHY_TC));}
static void hisi_mphy_updata_vswing_fsm_ocs5(struct ufs_hba*h,struct ufs_kirin_host*k){(void)h;assert(!(k->caps&USE_HISI_MPHY_TC));}
static void hisi_mphy_busdly_config(struct ufs_hba*h,struct ufs_kirin_host*k){(void)h;assert(!(k->caps&USE_HISI_MPHY_TC));}
static int regmap_write(void*m,unsigned int a,unsigned int v){assert(m);return event(4,a,0,v);}
static void hisi_pmic_reg_write(unsigned int a,unsigned int v){(void)event(4,a,0,v);}
static void usleep_range(unsigned int lo,unsigned int hi){assert(hi>=lo);(void)event(5,lo,0,0);}
static void mdelay(unsigned int ms){(void)event(5,ms*1000,0,0);}
#define LINK_TRY(expr) do{ret=(expr);if(ret)goto fail;}while(0)
static void init_fixture(struct fixture*f){memset(f,0,sizeof(*f));f->hci[0x18/4]=0xabcdef12;f->hci[0xc0/4]=~0U;f->sys[0x18/4]=0xabcdefff;f->sys[0x5c/4]=~0U;}
'''
RELOAD=r'''
struct lya_mphy_ack {struct ufs_hba*hba;void*sys;void*lifecycle_lock;const unsigned short*words;};
#define BIT(n) (1U<<(n))
static int lya_ack_setup_get(void*p,unsigned int attr,unsigned int selector,unsigned int*v){(void)p;assert(attr==0xd0c1&&selector==0);*v=active->phy_disabled;return event(2,attr,selector,*v);}
static int lya_mphy_ack_upload(struct ufs_hba*h,void*sys,void*lock,const unsigned short*w,unsigned int n){(void)h;(void)lock;(void)w;assert(n==6144&&active->phy_disabled==1);assert(!(*(unsigned int*)(sys+0xec)&BIT(27)));int r=event(10,0,0,0);if(!r)*(unsigned int*)(sys+0xec)|=BIT(27);return r;}
'''
MAIN=r'''
int main(void){unsigned int cases=0,failures=0;
 for(unsigned int eq=0;eq<3;eq++)for(unsigned int flags=0;flags<4;flags++)for(unsigned int gear=2;gear<=5;gear++){
  struct fixture old,now;init_fixture(&old);init_fixture(&now);old.gear=now.gear=gear;
  struct ufs_kirin_host kh={.caps=flags&1,.tx_equalizer=eq==0?0:eq==1?35:60,.sys=old.sys};
  struct ufs_hba h={.priv=&kh,.caps=(flags>>1)&1,.mmio_base=old.hci};kh.hba=&h;
  active=&old;assert(ufs_kirin_link_startup_pre_change(&h)==0);assert(ufs_kirin_link_startup_post_change(&h)==0);set_device_clk(&h);
  struct lya_ufs_soc_ack soc={.sys=now.sys,.pmic=&soc};struct lya_ufs_link_ack l={.hba=&h,.soc=&soc,.tx_equalizer=kh.tx_equalizer,.broken_clk_gate_bypass=flags&1,.auto_h8=(flags>>1)&1};h.mmio_base=now.hci;
  active=&now;assert(lya_ufs_link_ack_pre(&l)==0);assert(lya_ufs_link_ack_post(&l)==0);assert(lya_ufs_link_ack_refclk(&l)==0);
  assert(old.n==now.n&&memcmp(old.e,now.e,now.n*sizeof(now.e[0]))==0);assert(h.is_hs_gear4_dev==l.gear4_refclk);cases++;
  if(eq==1&&flags==3&&gear==4)for(unsigned int n=0;n<now.n;n++)if(now.e[n].k<=4){
   struct fixture f;init_fixture(&f);f.gear=gear;f.fail=n+1;active=&f;h.mmio_base=f.hci;soc.sys=f.sys;soc.faulted=false;
   int r=lya_ufs_link_ack_pre(&l);if(!r)r=lya_ufs_link_ack_post(&l);if(!r)r=lya_ufs_link_ack_refclk(&l);
   assert(r==-EIO&&soc.faulted&&f.n==n+1);unsigned int count=f.n;assert(lya_ufs_link_ack_pre(&l)==-EUCLEAN&&f.n==count);failures++;
  }
 }
 struct fixture bad;init_fixture(&bad);bad.mk2=1;active=&bad;struct ufs_hba h={.mmio_base=bad.hci};struct lya_ufs_soc_ack soc={.sys=bad.sys};struct lya_ufs_link_ack l={.hba=&h,.soc=&soc};assert(lya_ufs_link_ack_pre(&l)==-EPROTO&&soc.faulted);
 struct fixture reload;init_fixture(&reload);reload.phy_disabled=1;reload.sys[0xec/4]=(1U<<26)|(1U<<27);active=&reload;struct lya_mphy_ack phy={.sys=reload.sys};
 assert(lya_ack_upload_context(&phy)==0);assert(lya_ack_upload_context(&phy)==0);assert(reload.sys[0xec/4]==((1U<<26)|(1U<<27)));
 init_fixture(&reload);reload.phy_disabled=0;assert(lya_ack_upload_context(&phy)==-EPROTO&&reload.n==1);
 init_fixture(&reload);reload.phy_disabled=1;reload.fail=1;assert(lya_ack_upload_context(&phy)==-EIO&&reload.n==1);
 init_fixture(&reload);reload.phy_disabled=1;reload.sticky_loaded=1;reload.sys[0xec/4]=(1U<<26)|(1U<<27);assert(lya_ack_upload_context(&phy)==-EIO);for(unsigned int i=0;i<reload.n;i++)assert(reload.e[i].k!=10);
 printf("ACTUAL_PRE_POST_LINK_TRACE_PASS %u cases %u failure cutoffs\n",cases,failures);
}
'''

def extract(s,signature):
 start=s.index(signature);b=s.index('{',start);end=b+1;depth=1
 while depth:depth+=(s[end]=='{')-(s[end]=='}');end+=1
 return s[start:end]+'\n'

def main():
 OUT.mkdir(parents=True,exist_ok=True)
 old=ROOT/'work/kernel-screen-log/kernel/source/drivers/scsi/ufs/ufs-cancer.c';new=UFS/'lya-ufs-link-ack.c'
 a=old.read_text();b=new.read_text();body=STUBS
 for sig in ['int ufs_kirin_link_startup_pre_change(','static void hisi_mphy_link_post_config(','void set_device_clk(','int ufs_kirin_link_startup_post_change(']:body+=extract(a,sig)
 for sig in ['int lya_ufs_link_ack_pre(','int lya_ufs_link_ack_post(','int lya_ufs_link_ack_refclk(']:body+=extract(b,sig)
 adapter=UFS/'lya-ufs-mphy-ack.c'
 body+=RELOAD+extract(adapter.read_text(),'static int lya_ack_upload_context(')
 test=OUT/'test.c';test.write_text(body+MAIN);exe=OUT/'test'
 subprocess.run(['cc','-std=gnu11','-Wall','-Wextra','-Werror','-fsanitize=address,undefined',str(test),'-o',str(exe)],check=True)
 result=subprocess.check_output([str(exe)],text=True,env={**os.environ,'ASAN_OPTIONS':'detect_leaks=0'})
 if 'PASS 48 cases' not in result:raise RuntimeError(result)
 r={'status':'actual_vendor_and_port_pre_post_refclk_traces_match','cases':48,'actual_reload_callback_guard_tests':True,'stdout':result,'hardware_tested':False,
    'inputs':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in [old,new,adapter,test]},
    'limits':['M-PHY setup, UIC commands and register I/O are stubbed; no actual hardware executed.',
              'This verifies successful sequence ordering and failure latching, not variant lifecycle ownership or real retries.']}
 (ROOT/'reports/kernel-ack-ufs-link-tests.json').write_text(json.dumps(r,indent=2)+'\n');print(result,end='')
if __name__=='__main__':main()
