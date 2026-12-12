#!/usr/bin/env python3
"""Exercise production manual-ACK IPC pin and verify Huawei/installed commands."""
from pathlib import Path
import subprocess
import tempfile
from collect_lya_usb_reference import fdt_nodes
ROOT = Path(__file__).resolve().parents[1]
nodes = fdt_nodes((ROOT/'work/root-recovery-20261111/ufs-reference/live.dtb').read_bytes())
p = next(p for p in nodes.values() if p.get('clock-output-names') == b'clk_vivobus\0')
assert p['hisilicon,ipc-lpm3-cmd-en'] == bytes.fromhex('000d00020000000c')
assert p['hisilicon,ipc-lpm3-cmd-dis'] == bytes.fromhex('000d01020000000c')
for path in ('work/kernel/source/drivers/clk/hisi/clk-kirin-common.c',
             'work/reference/huawei-lya-harmony4/selected/Code_Opensource/kernel/drivers/clk/hisi/clk-kirin-common.c'):
    s=(ROOT/path).read_text();a=s.index('static int hi3xxx_mclk_prepare(');b=s.index('static void hi3xxx_mclk_unprepare',a)
    assert 'hisi_clkmbox_send_msg_sync' in s[a:b] and 'CLK_DVFS_IPC_CMD' in s[a:b]
s=(ROOT/'work/kernel/source/drivers/hisi/mailbox/hisi_mailbox/hisi_rproc.c').read_text()
assert 'mbox_ack_type_t ack_type = MANUAL_ACK;' in s[s.index('int hisi_rproc_xfer_sync'):]
modern = ROOT/'work/reference/huawei-lya-harmony4/selected/Code_Opensource/kernel/drivers/hisi/mailbox/ipc_mailbox'
assert 'enum mbox_ack_type_t ack_type = MANUAL_ACK;' in (modern/'ipc_rproc.c').read_text()
for path, fn in [(ROOT/'work/kernel/source/drivers/hisi/mailbox/hisi_mailbox/hisi_mailbox_dev.c', 'hisi_mdev_hw_send'), (modern/'ipc_mailbox_dev.c', 'ipc_mdev_hw_send')]:
    s=path.read_text();a=s.index('static int '+fn+'(');b=s.index('\nstatic ',a+1)
    assert 'NO_FUNC_CONFIG' in s[a:b] and 'AUTOMATIC_ACK_CONFIG' in s[a:b]
source=r'''
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "lya-vivobus-dvfs-core.h"
struct model {unsigned mode,src,mask,dst,data[2],sent,cleared,release,reads,delays,fail,lock_fail,claim_fail,manual;};
static unsigned rd(void *v,enum lya_uv_block b,unsigned off) {
 struct model *m=v;assert(b==LYA_UV_IPC);m->reads++;
 switch(off) {
 case LYA_UV_IPC_LOCK:return m->lock_fail;
 case LYA_UV_SRC:return m->src;
 case LYA_UV_MODE:
  if(m->sent && m->mode==0x40 && m->fail!=1) {
   if(m->fail==2) m->mode=LYA_UV_IDLE;
   else if(m->fail==3) m->src=2;
   else m->mode=LYA_UV_ACK;
  }
  return m->mode;
 default:assert(0);return 0;
 }
}
static void wr(void *v,enum lya_uv_block b,unsigned off,unsigned val) {
 struct model *m=v;assert(b==LYA_UV_IPC);
 switch(off) {
 case LYA_UV_IPC_LOCK:assert(val==LYA_UV_IPC_KEY);break;
 case LYA_UV_SRC:
  assert(val==1);
  if(m->mode&LYA_UV_IDLE) {if(!m->claim_fail){m->src=1;m->mode=0x20;}}
  else {assert(m->mode&LYA_UV_ACK);m->release++;if(m->sent && m->manual)assert(m->cleared);if(m->fail!=4)m->mode=LYA_UV_IDLE;}
  break;
 case LYA_UV_IMASK:m->mask=val;break;
 case LYA_UV_DST:m->dst=val;break;
 case LYA_UV_MODE:assert(val<=1 && m->mode==0x20);m->manual=!val;break;
 case LYA_UV_DATA:m->data[0]=val;break;
 case LYA_UV_DATA+4:m->data[1]=val;break;
 case LYA_UV_ICLR:assert(val==1 && m->mode==LYA_UV_ACK && m->mask==~0U);m->cleared++;break;
 case LYA_UV_SEND:
  assert(val==1 && m->src==1 && m->mode==0x20 && m->mask==~8U && m->dst==8);
  assert(m->data[0]==0xd0002 && m->data[1]==(m->manual?12U:13U));m->sent++;m->mode=0x40;break;
 default:assert(0);
 }
}
static void delay(void *v,unsigned min,unsigned max) {struct model *m=v;assert(min<=max);m->delays++;}
int main(void) {
 struct model m={.mode=LYA_UV_IDLE};struct lya_uv_io io={.context=&m,.read=rd,.write=wr,.delay=delay};
 struct lya_vivobus_dvfs_state s={0};assert(!lya_vivobus_dvfs_pin_core(&io,&s));
 assert(s.pinned && s.sent && !s.faulted && m.sent==1 && m.release==1 && m.cleared==1);
 unsigned reads=m.reads;assert(!lya_vivobus_dvfs_pin_core(&io,&s) && m.reads==reads);
 for(unsigned f=1;f<=4;f++) {
  m=(struct model){.mode=LYA_UV_IDLE,.fail=f};s=(struct lya_vivobus_dvfs_state){0};
  assert(lya_vivobus_dvfs_pin_core(&io,&s)<0 && s.faulted && s.sent && !s.pinned);
  unsigned sent=m.sent;assert(lya_vivobus_dvfs_pin_core(&io,&s)==-EIO && m.sent==sent);
  if(f==1)assert(!m.release && !m.cleared);
 }
 m=(struct model){.mode=0x40,.src=2};s=(struct lya_vivobus_dvfs_state){0};
 assert(lya_vivobus_dvfs_pin_core(&io,&s)==-EBUSY && !m.sent && !m.release && !s.faulted);
 m=(struct model){.mode=LYA_UV_IDLE,.lock_fail=1};s=(struct lya_vivobus_dvfs_state){0};
 assert(lya_vivobus_dvfs_pin_core(&io,&s)==-ETIMEDOUT && !m.sent && !s.faulted);
 m=(struct model){.mode=LYA_UV_IDLE,.claim_fail=1};s=(struct lya_vivobus_dvfs_state){0};
 assert(lya_vivobus_dvfs_pin_core(&io,&s)==-EBUSY && !m.sent && !s.faulted);
 m=(struct model){.mode=LYA_UV_IDLE};s=(struct lya_vivobus_dvfs_state){0};
 assert(!lya_uv_notify(&io) && m.sent==1 && !m.manual);
 assert(!lya_vivobus_dvfs_pin_core(&io,&s) && m.sent==2 && m.manual && s.pinned);
 assert(!lya_uv_notify(&io) && m.sent==3 && !m.manual && m.mode==LYA_UV_IDLE);
 assert(lya_vivobus_dvfs_pin_core(0,&s)==-EINVAL);
 puts("ACK_VIVOBUS_DVFS_HOST_PASS manual_ack_shared_owner_fault_pin_checked");
}
'''
with tempfile.TemporaryDirectory() as d:
    p=Path(d);(p/'linux').mkdir()
    (p/'linux/types.h').write_text('#include <stdbool.h>\n#include <stdint.h>\ntypedef uint32_t u32;\n')
    (p/'linux/errno.h').write_text('#include <asm-generic/errno.h>\n')
    (p/'test.c').write_text(source)
    subprocess.run(['cc','-std=c11','-Wall','-Wextra','-Werror','-I',str(p),'-I',str(ROOT/'device/huawei/lya/ack/usb'),str(p/'test.c'),'-o',str(p/'test')],check=True)
    subprocess.run([str(p/'test')],check=True)
