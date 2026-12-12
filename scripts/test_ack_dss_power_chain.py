#!/usr/bin/env python3
"""Check the actual boot-on DSS parent broker's ordering and failure retention."""
from pathlib import Path
import subprocess
import tempfile
from collect_lya_usb_reference import fdt_nodes
ROOT=Path(__file__).resolve().parents[1]
n=fdt_nodes((ROOT/'work/root-recovery-20261111/ufs-reference/live.dtb').read_bytes())
a=n['/ip_freq_autodown@0xFFF35000/vivobus_freq_autodown']
assert a['freq_autodown_disable_bypass']==bytes.fromhex('000001700000000000000000')
assert a['freq_autodown_enable_clock']==bytes.fromhex('000000100000000100000000')
for i in (0,2,4):
 p=n[f'/regulator_ip@0xFFF35000/ip@{i}']
 assert p['hisilicon,hisi-need-to-hwlock']==bytes.fromhex('0000001d00000438')
assert n['/regulator_ip@0xFFF35000/ip@0']['hisilicon,hisi-need-to-enable-clock']==bytes(4)
assert n['/regulator_ip@0xFFF35000/ip@2']['hisilicon,hisi-need-to-enable-clock']==bytes.fromhex('00000001')
def block(text, name):
 a=text.index(name); b=text.index('{',a); depth=1; e=b+1
 while depth:
  depth+=(text[e]=='{')-(text[e]=='}');e+=1
 return text[a:e]
source=r'''
#include <assert.h>
#include <errno.h>
#include <stdio.h>
#include <string.h>
#include "lya-dss-power-chain.h"
struct model {unsigned vote,gate,bypass,reset,locked,smcs,parents,media_access,writes,phase,events[20],count,fail,locks;};
static void event(struct model *m,unsigned e) {assert(m->count<20);m->events[m->count++]=e;}
static int guard(void *ctx){(void)ctx;return 0;}
static int lock(void *ctx){struct model *m=ctx;m->locks++;if(m->fail==10)return -ETIMEDOUT;assert(!m->locked);m->locked=1;return 0;}
static void unlock(void *ctx){struct model *m=ctx;assert(m->locked);m->locked=0;}
static unsigned rs(void *ctx,unsigned off){struct model *m=ctx;assert(m->locked && off==0x438);return m->vote;}
static void ws(void *ctx,unsigned off,unsigned v){struct model *m=ctx;assert(m->locked && off==0x438);m->writes++;if(m->fail!=1)m->vote=v;}
static unsigned rm(void *ctx,unsigned off){struct model *m=ctx;assert(m->phase>=1);m->media_access++;switch(off){case 0x18:case 0x1c:return m->gate;case 0x170:return m->bypass;case 0x38:return m->reset;default:assert(0);return 0;}}
static void wm(void *ctx,unsigned off,unsigned v){struct model *m=ctx;assert(m->phase>=2 && m->parents);if(off==0x14){assert(v==2);event(m,20);if(m->fail!=4)m->gate&=~v;}else if(off==0x10){assert(v==2);event(m,40);if(m->fail!=8)m->gate|=v;}else{assert(off==0x170);event(m,(v&1)?21:39);if(m->fail!=5)m->bypass=v;}}
static int smc(void *ctx,unsigned id){struct model *m=ctx;assert(m->locked && (m->vote&(1U<<id)));event(m,id+1);m->smcs|=1U<<id;if((id==0 && m->fail==2)||(id==2 && m->fail==6))return -EIO;m->phase=id?3:1;return 0;}
static int parents(void *ctx){struct model *m=ctx;/* MEDIA1 may already have a sensorhub/TEE lease. */assert(m->vote&1);m->phase=2;event(m,10);if(m->fail==3)return -EIO;m->parents=1;return 0;}
static int health(void *ctx){struct model *m=ctx;return m->parents && m->fail!=9 ? 0:-EIO;}
static void delay(void *ctx){(void)ctx;}
int main(void){
 struct model m={0};struct lya_dss_chain_io io={.power={&m,guard,lock,unlock,rs,ws,rm},.parents_pin=parents,.parents_health=health,.smc_enable=smc,.write_media=wm,.delay_us=delay};
 for(unsigned bits=0;bits<64;bits++)for(unsigned tee=0;tee<4;tee++){
  unsigned v=bits|(tee<<30);
  m=(struct model){.vote=v,.gate=0xa2,.bypass=0x122,.phase=1};struct lya_dss_chain_state s={0};
  assert(!lya_dss_chain_pin(&io,&s));assert(s.held==0x15 && s.parents && s.dss.held && !s.faulted && !m.locked);
  assert(m.vote==(v|0x15) && m.gate==0xa2 && m.bypass==0x122);
  unsigned expected=(!(v&((1U<<1)|(1U<<30)))?1U:0U)|(!(v&((1U<<3)|(1U<<31)))?4U:0U);
  assert(m.smcs==expected);
  unsigned count=m.count;assert(!lya_dss_chain_pin(&io,&s) && m.count==count);
  m.vote&=~4U;assert(lya_dss_chain_pin(&io,&s)==-EIO && s.faulted);
 }
 m=(struct model){.gate=2};struct lya_dss_chain_state s={0};assert(!lya_dss_chain_pin(&io,&s));
 unsigned expected[]={1,10,20,21,3,39,40};assert(m.count==7 && !memcmp(m.events,expected,sizeof(expected)));
 for(unsigned f=1;f<=10;f++){
  if(f==7)continue;
  m=(struct model){.gate=2,.fail=f};s=(struct lya_dss_chain_state){0};assert(lya_dss_chain_pin(&io,&s)<0 && !m.locked);
  if(f==10){assert(!m.writes && !m.media_access && !s.faulted);continue;}
  assert(s.faulted && s.attempted);unsigned count=m.count;assert(lya_dss_chain_pin(&io,&s)==-EIO && m.count==count);
  if(f<=2)assert(!m.media_access && !m.parents);
  if(f==6)assert(m.parents && (m.vote&5)==5);
 }
 m=(struct model){.gate=2,.reset=0xc0};s=(struct lya_dss_chain_state){0};assert(lya_dss_chain_pin(&io,&s)==-EAGAIN && s.faulted && s.held==5 && !s.dss.held);
 puts("ACK_DSS_POWER_CHAIN_HOST_PASS parents_aod_autodown_smc_failures_checked");
}
'''
ref = r"""
typedef unsigned u32;
#define BIT(n) (1U<<(n))
#define BITMSK(n) (BIT(n)<<16)
#define BIT_MSK(n) BITMSK(n)
#define OPEN 1
#define ENABLE 1
#define DISABLE 0
#define INVALID_REG_ADDR 0xDEAD
#define MEDIA_CRG_BASE_ADDR 0
#define CRG_PERI_BASE_ADDR 1
#define MEDIA2_CRG_BASE_ADDR 2
#define MEDIA_CRG_ADDR_OFFSET 4
#define CRGPERI_ADDR_OFFSET 4
#define MEDIA2_CRG_ADDR_OFFSET 4
#define MEDIA_CRG_ADDR_STATE 8
#define CRGPERI_ADDR_STATE 8
#define MEDIA2_CRG_ADDR_STATE 8
#define AUTOFS_DEBUG(...) ((void)0)
#define spin_lock(x) ((void)(x))
#define spin_unlock(x) ((void)(x))
struct info {unsigned disable_bypass_reg,disable_bypass_bit,disable_bypass_addr_flag,enable_clock_reg,enable_clock_bit,enable_clock_addr_flag;};
static struct fd {unsigned freq_autodown_state,freq_autodown_num;const char *freq_autodown_name[1];struct info freq_info[1];int lock;} fd={1,1,{"vivobus"},{{0x170,0,0,0x10,1,0}},0};
static struct fd *g_freq_autodown=&fd;
static struct model *refm;
static unsigned rr(unsigned off){return rm(refm,off);}
static void rw(unsigned v,unsigned off){wm(refm,off,v);}
#define hisi_mediacrg_regu_read rr
#define hisi_mediacrg_regu_write rw
#define hisi_crgperiph_regu_read rr
#define hisi_crgperiph_regu_write rw
#define hisi_media2crg_regu_read rr
#define hisi_media2crg_regu_write rw
#define mediacrg_regu_read rr
#define mediacrg_regu_write rw
#define crgperiph_regu_read rr
#define crgperiph_regu_write rw
#define media2crg_regu_read rr
#define media2crg_regu_write rw
"""
old=(ROOT/'work/kernel/source/drivers/mfd/hisi_freq_autodown.c').read_text()
new=(ROOT/'work/reference/huawei-lya-harmony4/display-autodown-selected/Code_Opensource/kernel/drivers/mfd/freq_autodown.c').read_text()
ref+=block(old,'int hisi_freq_autodown_clk_set(')+'\n'
for name in ('static void freq_autodown_set_bypass(', 'static void freq_autodown_set_clock(', 'static void freq_autodown_control('):
 ref+=block(new,name)+'\n'
source=source.replace('int main(void){',ref+'\nint main(void){')
source=source.replace(' puts("ACK_DSS_POWER_CHAIN_HOST_PASS',r"""
 for(unsigned bits=0;bits<4;bits++) {
  struct model start={.gate=0xa0|(bits&1?2:0),.bypass=0xabc|(bits&2?1:0),.phase=3,.parents=1};
  struct model newer=start,older=start,native=start;
  refm=&newer;freq_autodown_control(0,0);freq_autodown_control(1,0);
  refm=&older;assert(!hisi_freq_autodown_clk_set("vivobus",0));assert(!hisi_freq_autodown_clk_set("vivobus",1));
  io.power.ctx=&native;assert(!lya_vivobus_autodown(&io,0));assert(!lya_vivobus_autodown(&io,1));
  assert(native.count==newer.count && native.count==older.count);
  assert(!memcmp(native.events,newer.events,native.count*sizeof(unsigned)) && !memcmp(native.events,older.events,native.count*sizeof(unsigned)));
  assert(native.gate==newer.gate && native.gate==older.gate && native.bypass==newer.bypass && native.bypass==older.bypass);
 }
 puts("ACK_DSS_POWER_CHAIN_HOST_PASS""")

with tempfile.TemporaryDirectory() as d:
 p=Path(d);(p/'t.c').write_text(source)
 subprocess.run(['cc','-std=c11','-Wall','-Wextra','-Werror','-I',str(ROOT/'device/huawei/lya/ack/display'),str(p/'t.c'),'-o',str(p/'t')],check=True)
 subprocess.run([str(p/'t')],check=True)
