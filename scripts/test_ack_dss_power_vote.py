#!/usr/bin/env python3
"""Compare boot-powered DSS adoption with both actual Huawei helpers."""
from pathlib import Path
import re
import subprocess
import tempfile
from collect_lya_usb_reference import fdt_nodes
from inspect_ack_dss_clock_contract import macro, address, MODERN
ROOT = Path(__file__).resolve().parents[1]
NEW = ROOT / 'work/reference/huawei-lya-harmony4/display-power-selected/Code_Opensource/kernel/drivers/regulator/ip_regulator.c'
OLD = ROOT / 'work/kernel/source/drivers/regulator/hisi_ip_regulator.c'
DT = ROOT / 'work/root-recovery-20261111/ufs-reference/live.dtb'
nodes = fdt_nodes(DT.read_bytes())
handles = {int.from_bytes(p['phandle'],'big'):path for path,p in nodes.items() if 'phandle' in p}
path = '/regulator_ip@0xFFF35000/ip@4'
for name, domain in [('dsssubsys',4), ('vivobus',2), ('media1_subsys',0)]:
    p = nodes[path]
    assert p['regulator-name'] == (name+'\0').encode()
    assert int.from_bytes(p['hisilicon,hisi-regulator-id'],'big') == domain
    assert p['hisilicon,hisi-need-to-hwlock'] == bytes.fromhex('0000001d00000438')
    if domain:
        path = handles[int.from_bytes(p[name+'-supply'],'big')]
p = nodes['/regulator_ip@0xFFF35000/ip@4']
assert p['hisilicon,hisi-regulator-dss-boot-check'] == bytes.fromhex('00000038000000c0')
media = (MODERN / 'soc_media1_crg_interface.h').read_text()
assert address(media,'SOC_MEDIA1_CRG_PERRSTSTAT0') == 0x38
assert macro(media,'SOC_MEDIA1_CRG_PERRSTSTAT0_ip_rst_dss_START') == 6
assert macro(media,'SOC_MEDIA1_CRG_PERRSTSTAT0_ip_prst_dss_START') == 7


def block(text, start):
    begin = text.index(start)
    brace = text.index('{', begin)
    depth, end = 1, brace + 1
    while depth:
        depth += (text[end] == '{') - (text[end] == '}')
        end += 1
    return text[begin:end]


source = r'''
#include <assert.h>
#include <errno.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "lya-dss-power-vote.h"
#define BIT(n) (1U<<(n))
#define REGULATOR_HWLOCK_TIMEOUT 1000
#define pr_err(...) ((void)0)
#define IP_REGULATOR_DEBUG(...) ((void)0)
struct hwspinlock {int unused;};static struct hwspinlock hw;
static struct hwspinlock *regulator_hwlock_29=&hw;
struct regulator_ip {int hwlock_seq;unsigned int dss_boot_check[2],aod_sc_offset,regulator_id,regulator_enalbe_flag;char *sctrl_reg;};
struct regulator_ip_core {char *regs;};
#define hisi_regulator_ip regulator_ip
#define hisi_regulator_ip_core regulator_ip_core
struct model {unsigned int vote,reset,writes,reads,locked,unlocks,drop,reset_after_write;int ready,lock_error;};
static struct model m;
static int guard(void *ctx) {return ((struct model *)ctx)->ready?0:-EAGAIN;}
static int lock(void *ctx) {struct model *p=ctx;if(p->lock_error)return p->lock_error;assert(!p->locked);p->locked=1;return 0;}
static void unlock(void *ctx) {struct model *p=ctx;assert(p->locked);p->locked=0;p->unlocks++;}
static unsigned int rs(void *ctx,unsigned int off) {struct model *p=ctx;assert(p->locked && off==0x438);p->reads++;return p->vote;}
static unsigned int rm(void *ctx,unsigned int off) {struct model *p=ctx;assert(p->locked && off==0x38);p->reads++;return p->reset;}
static void ws(void *ctx,unsigned int off,unsigned int value) {struct model *p=ctx;assert(p->locked && off==0x438);p->writes++;if(!p->drop)p->vote=value;if(p->reset_after_write)p->reset=0xc0;}
static int hwspin_lock_timeout(struct hwspinlock *h,unsigned int timeout) {assert(h==&hw && timeout==1000);return lock(&m);}
static void hwspin_unlock(struct hwspinlock *h) {assert(h==&hw);unlock(&m);}
static unsigned int readl(char *p) {if(p==(char *)&m.vote)return rs(&m,0x438);assert(p==(char *)&m.reset);return rm(&m,0x38);}
static void writel(unsigned int v,char *p) {assert(p==(char *)&m.vote);ws(&m,0x438,v);}
'''
for prefix, path in [('new_', NEW), ('old_', OLD)]:
    text = path.read_text()
    code = block(text, 'static int get_softreset_state(')
    code = code.replace('get_softreset_state(', prefix + 'get_softreset_state(')
    # The source uses value only in a compiled-out debug message on this path.
    source += '#pragma GCC diagnostic push\n#pragma GCC diagnostic ignored "-Wunused-parameter"\n' + code + '\n#pragma GCC diagnostic pop\n'
source += r'''
int main(void) {
 struct lya_dss_power_io io={&m,guard,lock,unlock,rs,ws,rm};
 struct regulator_ip s={.hwlock_seq=29,.dss_boot_check={0x38,0xc0},.aod_sc_offset=0x438,
  .sctrl_reg=(char *)&m.vote-0x438};
 struct regulator_ip_core p={.regs=(char *)&m.reset-0x38};
 for(unsigned int bits=0;bits<64;bits++) {
  unsigned int vote=bits|BIT(30)|BIT(31);
  m=(struct model){.ready=1,.vote=vote};
  assert(new_get_softreset_state(&p,&s,0)==1);unsigned int expected=m.vote;
  m=(struct model){.ready=1,.vote=vote};
  assert(old_get_softreset_state(&p,&s,0)==1 && m.vote==expected);
  m=(struct model){.ready=1,.vote=vote};struct lya_dss_power_state state={0};
  assert(!lya_dss_power_adopt(&io,&state) && state.held && !state.faulted && m.vote==expected);
  assert((m.vote&~BIT(4))==(vote&~BIT(4)) && !m.locked && m.unlocks==1);
  unsigned int writes=m.writes;assert(!lya_dss_power_adopt(&io,&state) && m.writes==writes);
 }
 for(unsigned int reset=0x40;reset<=0xc0;reset+=0x40) {
  m=(struct model){.ready=1,.reset=reset};
  struct lya_dss_power_state state={0};
  assert(lya_dss_power_adopt(&io,&state)==-EAGAIN && !state.held && !m.writes && !m.locked);
 }
 m=(struct model){.ready=1,.lock_error=-ETIMEDOUT};
 struct lya_dss_power_state state={0};
 assert(lya_dss_power_adopt(&io,&state)==-ETIMEDOUT && !state.held && !m.reads && !m.writes);
 /* Both source helpers return a negative error; native callers must never
  * feed that value into a truthy 'already powered' branch. */
 assert(new_get_softreset_state(&p,&s,0)<0 && old_get_softreset_state(&p,&s,0)<0);
 m=(struct model){.ready=1,.drop=1};state=(struct lya_dss_power_state){0};
 assert(lya_dss_power_adopt(&io,&state)==-EIO && state.faulted && !state.held && !m.locked);
 m=(struct model){.ready=1,.reset_after_write=1};state=(struct lya_dss_power_state){0};
 assert(lya_dss_power_adopt(&io,&state)==-EIO && state.faulted && m.vote==BIT(4));
 m=(struct model){.ready=1};state=(struct lya_dss_power_state){0};
 assert(!lya_dss_power_adopt(&io,&state));m.vote=0;
 assert(lya_dss_power_adopt(&io,&state)==-EIO && state.faulted && m.writes==1);
 m=(struct model){0};state=(struct lya_dss_power_state){0};
 assert(lya_dss_power_adopt(&io,&state)==-EAGAIN && !m.reads && !m.locked);
 puts("ACK_DSS_POWER_VOTE_HOST_PASS parent_chain_lock_vote_preservation_faults_checked");
}
'''
with tempfile.TemporaryDirectory() as temporary:
    p = Path(temporary)
    (p / 'test.c').write_text(source)
    subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror',
                    '-I', str(ROOT / 'device/huawei/lya/ack/display'), str(p / 'test.c'),
                    '-o', str(p / 'test')], check=True)
    subprocess.run([str(p / 'test')], check=True)
