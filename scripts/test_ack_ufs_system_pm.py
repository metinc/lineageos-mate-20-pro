#!/usr/bin/env python3
"""Compile actual UFS PM callbacks; verify Hibern8 gates, rollback and fail-stop."""
from pathlib import Path
import subprocess,tempfile
ROOT=Path(__file__).resolve().parents[1]
s=(ROOT/'device/huawei/lya/ack/ufs/lya-ufs-pm.inc').read_text();s=s[:s.index('static DEFINE_SIMPLE_DEV_PM_OPS')]
CODE=r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <errno.h>
#include <setjmp.h>
typedef uint32_t u32;
#define BIT(x) (1U<<(x))
#define dev_info(d,...) ((void)(d))
static void dev_err(void *d, const char *fmt,...) {(void)d;(void)fmt;}
static void pr_err(const char *fmt,...) {(void)fmt;}
enum ufs_pm_op {UFS_SYSTEM_PM,UFS_RUNTIME_PM,UFS_SHUTDOWN_PM};
enum ufs_notify_change_status {PRE_CHANGE,POST_CHANGE};
enum {UFS_PM_LVL_0,UFS_PM_LVL_3,UFSHCD_STATE_OPERATIONAL,LYA_UFS_HOST_HCE_READY,UFS_ACTIVE_PWR_MODE,UFS_SLEEP_PWR_MODE,LINK_ACTIVE,LINK_H8};
#define REG_CONTROLLER_ENABLE 0x34
#define CONTROLLER_ENABLE 1
#define REG_UTP_TRANSFER_REQ_DOOR_BELL 0x58
#define REG_UTP_TASK_REQ_DOOR_BELL 0x78
#define ufshcd_is_ufs_dev_active(h) ((h)->curr_dev_pwr_mode==UFS_ACTIVE_PWR_MODE)
#define ufshcd_is_link_active(h) ((h)->uic_link_state==LINK_ACTIVE)
#define ufshcd_is_link_hibern8(h) ((h)->uic_link_state==LINK_H8)
struct mutex {bool held;};
static void mutex_lock(struct mutex*m) {assert(!m->held);m->held=1;}
static void mutex_unlock(struct mutex*m) {assert(m->held);m->held=0;}
struct regmap {unsigned int regs[0x300];};
struct lya_ufs_platform {
 void*dev;struct mutex lock;void*parent;
 struct {bool subsystem_clock_held,faulted;void*subsystem_clock;struct regmap*pmic;unsigned char*sys;}soc;
 struct {int phase;}host;
 bool parent_held,exited,link_ready,experimental_pm,pm_prepared,pm_suspended,pm_disabled;
 u32 pm_phy_clock;unsigned int pm_ref_select;
};
struct ufs_hba {
 struct lya_ufs_platform *variant;int spm_lvl,ufshcd_state,curr_dev_pwr_mode,uic_link_state;
 bool mcq_enabled;unsigned long outstanding_reqs,outstanding_tasks;void*active_uic_cmd;
};
static struct lya_ufs_platform p;static struct ufs_hba h;static struct regmap map;
static u32 sys[16];static unsigned int health_error,hci_reads,writes,delays[16],delay_count,panics;
static bool stuck_sys,fail_off,fail_on,fail_read_off;
static jmp_buf env;
static struct lya_ufs_platform*ufshcd_get_variant(struct ufs_hba*b) {return b->variant;}
static int lya_usb_clocks_health(void*c) {(void)c;return health_error?-EIO:0;}
static int lya_ufs_subsystem_clock_health(void*c) {(void)c;return health_error?-EIO:0;}
static u32 ufshcd_readl(struct ufs_hba*b,unsigned int reg) {
 assert(b==&h && p.parent_held && p.soc.subsystem_clock_held && !health_error);hci_reads++;
 if(reg==REG_CONTROLLER_ENABLE)return 1;
 assert(reg==0x58 || reg==0x78);return 0;
}
static u32 readl(void*a) {return *(u32*)a;}
static void writel(u32 value,void*a) {writes++;if(!stuck_sys)*(u32*)a=value;}
static int regmap_read(struct regmap*m,unsigned int reg,unsigned int*v) {
 assert(reg==0x43 || reg==0x2e3);
 if(reg==0x43 && !(m->regs[reg]&1) && fail_read_off) {fail_read_off=false;return -EIO;}
 *v=m->regs[reg];return 0;
}
static int regmap_update_bits(struct regmap*m,unsigned int reg,unsigned int mask,unsigned int val) {
 assert((reg==0x43 || reg==0x2e3) && mask==1);
 if(reg==0x43 && ((!val && fail_off) || (val && fail_on)))return -EIO;
 m->regs[reg]=(m->regs[reg]&~mask)|(val&mask);writes++;return 0;
}
static void udelay(unsigned int us) {assert(delay_count<16);delays[delay_count++]=us;}
static void usleep_range(unsigned int low,unsigned int high) {assert(low==250 && high==350);udelay(low);}
static __attribute__((noreturn)) void panic(const char*fmt,...) {(void)fmt;panics++;longjmp(env,1);}
''' + s + r'''
static void reset(void) {
 p=(struct lya_ufs_platform){.parent_held=1,.link_ready=1,.experimental_pm=1};
 p.soc.subsystem_clock_held=1;p.soc.pmic=&map;p.soc.sys=(unsigned char*)sys;p.host.phase=LYA_UFS_HOST_HCE_READY;
 h=(struct ufs_hba){.variant=&p,.spm_lvl=UFS_PM_LVL_3,.ufshcd_state=UFSHCD_STATE_OPERATIONAL,.curr_dev_pwr_mode=UFS_ACTIVE_PWR_MODE,.uic_link_state=LINK_ACTIVE};
 sys[4]=BIT(24)|0x226;map.regs[0x43]=0x81;map.regs[0x2e3]=0x80;
 health_error=hci_reads=writes=delay_count=panics=0;stuck_sys=fail_off=fail_on=fail_read_off=false;
}
static void enter_h8(void) {assert(!lya_platform_suspend(&h,UFS_SYSTEM_PM,PRE_CHANGE));h.curr_dev_pwr_mode=UFS_SLEEP_PWR_MODE;h.uic_link_state=LINK_H8;}
int main(void) {
 reset();enter_h8();assert(!writes && p.pm_prepared);
 assert(!lya_platform_suspend(&h,UFS_SYSTEM_PM,POST_CHANGE));
 assert(p.pm_suspended && !p.pm_prepared && sys[4]==0x226 && map.regs[0x43]==0x80);
 assert(delay_count==1 && delays[0]==10);
 assert(!lya_platform_resume(&h,UFS_SYSTEM_PM));
 assert(!p.pm_suspended && sys[4]==(BIT(24)|0x226) && map.regs[0x43]==0x81 && map.regs[0x2e3]==0x80);
 assert(delay_count==2 && delays[1]==250 && !p.lock.held);
 assert(!lya_platform_resume(&h,UFS_SYSTEM_PM));
 /* Device-observed transition: reserved bit25 drops in Hibern8 while all
  * defined clock fields remain unchanged. Do not demand the active status
  * before the core has even issued Hibern8 exit. */
 reset();sys[4]|=BIT(25);enter_h8();sys[4]&=~BIT(25);
 assert(!lya_platform_suspend(&h,UFS_SYSTEM_PM,POST_CHANGE));
 assert(!lya_platform_resume(&h,UFS_SYSTEM_PM));
 assert(sys[4]==(BIT(24)|0x226) && !panics);
 /* Preserve a reserved bit that stays set across the transition too. */
 reset();sys[4]|=BIT(30);enter_h8();
 assert(!lya_platform_suspend(&h,UFS_SYSTEM_PM,POST_CHANGE));
 assert(!lya_platform_resume(&h,UFS_SYSTEM_PM));
 assert(sys[4]==(BIT(30)|BIT(24)|0x226));
 reset();assert(lya_platform_suspend(&h,UFS_RUNTIME_PM,PRE_CHANGE)==-EOPNOTSUPP && !hci_reads);
 h.spm_lvl=UFS_PM_LVL_0;assert(lya_platform_suspend(&h,UFS_SYSTEM_PM,PRE_CHANGE)==-EOPNOTSUPP && !writes);
 reset();h.outstanding_reqs=1;assert(lya_platform_suspend(&h,UFS_SYSTEM_PM,PRE_CHANGE)==-EBUSY && !writes);
 reset();health_error=1;assert(lya_platform_suspend(&h,UFS_SYSTEM_PM,PRE_CHANGE)==-EIO && !hci_reads && !writes);
 reset();assert(lya_platform_suspend(&h,UFS_SYSTEM_PM,POST_CHANGE)==-EINVAL && !writes);
 reset();enter_h8();h.uic_link_state=LINK_ACTIVE;assert(lya_platform_suspend(&h,UFS_SYSTEM_PM,POST_CHANGE)==-EINVAL && !writes);
 /* A core error before POST leaves only a readonly PRE; a new PRE can retry. */
 reset();assert(!lya_platform_suspend(&h,UFS_SYSTEM_PM,PRE_CHANGE));assert(!lya_platform_suspend(&h,UFS_SYSTEM_PM,PRE_CHANGE) && !writes);
 for(unsigned int fail=0;fail<3;fail++) {
  reset();enter_h8();stuck_sys=fail==0;fail_off=fail==1;fail_read_off=fail==2;
  assert(lya_platform_suspend(&h,UFS_SYSTEM_PM,POST_CHANGE)==-EIO);
  assert(p.pm_disabled && !p.pm_suspended && !p.pm_prepared && !panics);
  assert(sys[4]==(BIT(24)|0x226) && map.regs[0x43]==0x81 && delays[delay_count-1]==250);
  h.uic_link_state=LINK_ACTIVE;h.curr_dev_pwr_mode=UFS_ACTIVE_PWR_MODE;
  unsigned int saved=writes;assert(lya_platform_suspend(&h,UFS_SYSTEM_PM,PRE_CHANGE)==-EBUSY && writes==saved);
 }
 reset();enter_h8();fail_off=fail_on=true;
 if(!setjmp(env)) {lya_platform_suspend(&h,UFS_SYSTEM_PM,POST_CHANGE);assert(0);}
 assert(panics==1); /* Stop before core's automatic UIC rollback. */
 /* An unexpected disabled SYS reference must be restored before returning
  * an error to the core's automatic Hibern8-exit path. */
 reset();enter_h8();sys[4]&=~BIT(24);
 assert(lya_platform_suspend(&h,UFS_SYSTEM_PM,POST_CHANGE)==-EIO);
 assert(p.pm_disabled && !p.pm_prepared && sys[4]==(BIT(24)|0x226));
 /* Other snapshot corruption cannot be repaired by toggling refclk. */
 reset();enter_h8();sys[4]^=BIT(2);
 if(!setjmp(env)) {lya_platform_suspend(&h,UFS_SYSTEM_PM,POST_CHANGE);assert(0);}
 assert(panics==1);
 reset();enter_h8();assert(!lya_platform_suspend(&h,UFS_SYSTEM_PM,POST_CHANGE));fail_on=true;
 if(!setjmp(env)) {lya_platform_resume(&h,UFS_SYSTEM_PM);assert(0);}
 assert(panics==1 && p.pm_suspended && !(sys[4]&BIT(24)));
 return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='lya-ufs-pm-') as td:
 p=Path(td);(p/'test.c').write_text(CODE)
 subprocess.run(['cc','-std=gnu11','-Wall','-Wextra','-Werror',str(p/'test.c'),'-o',str(p/'test')],check=True)
 subprocess.run([str(p/'test')],check=True)
print('ACK_UFS_SYSTEM_PM_HOST_PASS')
