#!/usr/bin/env python3
"""Compile actual retained DSI transfer core and inject FIFO/config failures."""
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
CODE = r'''
#include <assert.h>
#include <errno.h>
#include <string.h>
#include "lya-dsi-command.h"
#include "lya-boe-r66451-commands.h"
#include "lya-boe-r66451-hbm.h"
struct model {
 unsigned int off[300], val[300], writes, delays, us, headers, rx_words, rx_reads;
 int fail;
};
static unsigned int rd(void *ctx, unsigned int off) {
 struct model *m=ctx;
 if (off==0) return m->fail==1?0:0x01201210;
 if (off==4 || off==0x34 || off==0xb0) return 1;
 if (off==0x68) return m->fail==2?1:0;
 if (off==0x2c) return m->fail==6?0:4;
 if (off==0x70) {
  assert(m->rx_reads < m->rx_words);
  return 0x03020100 + 0x04040404 * m->rx_reads++;
 }
 assert(off==0x74);
 if(m->fail==3)return 0; /* initial empty timeout */
 if(m->fail==4)return 0x1f; /* write fifo full */
 if(m->fail==5 && m->headers)return 0x10; /* consumed timeout */
 if(m->headers==2 && (m->val[m->writes-1]&0xff)==0x06) {
  if(m->fail==7)return 0x55; /* read command stuck busy */
  if(m->rx_reads < m->rx_words)return 0x05;
 }
 return 0x15;
}
static void wr(void *ctx,unsigned int off,unsigned int value) {
 struct model *m=ctx;assert(m->writes<300);
 assert(off==0x6c || off==0x70);
 m->off[m->writes]=off;m->val[m->writes++]=value;
 if(off==0x6c)m->headers++;
}
static void delay(void *ctx,unsigned int us) {struct model *m=ctx;m->delays++;m->us+=us;}
int main(void) {
 struct model m={0};struct lya_dsi_io io={&m,rd,wr,delay};
 unsigned char payload[]={0x51,0x06,0x66,0x12,0xab};
 assert(!lya_dsi_packet(&io,0x39,payload,sizeof(payload)));
 assert(m.writes==3 && m.off[0]==0x70 && m.val[0]==0x12660651);
 assert(m.val[1]==0xab && m.off[2]==0x6c && m.val[2]==0x539);
 m=(struct model){0};
 assert(!lya_dsi_packet(&io,0x23,payload,2) && m.writes==1 && m.val[0]==0x65123);
 assert(!lya_dsi_packet(&io,0x29,payload,3) && m.val[1]==0x660651 && m.val[2]==0x329);
 unsigned char rx[15];
 m=(struct model){.rx_words=4};
 assert(!lya_dsi_dcs_read(&io,0xcf,rx,sizeof(rx)));
 assert(m.headers==2 && m.val[0]==0xf37 && m.val[1]==0xcf06 && m.rx_reads==4);
 for(unsigned int i=0;i<sizeof(rx);i++)assert(rx[i]==i);
 m=(struct model){.fail=6};
 assert(lya_dsi_dcs_read(&io,0xcf,rx,sizeof(rx))==-ENODEV && !m.writes);
 m=(struct model){.fail=7};
 assert(lya_dsi_dcs_read(&io,0xcf,rx,sizeof(rx))==-ETIMEDOUT && !m.rx_reads);
 m=(struct model){.rx_words=3};
 assert(lya_dsi_dcs_read(&io,0xcf,rx,sizeof(rx))==-ETIMEDOUT && m.rx_reads==3);
 m=(struct model){.rx_words=5};
 assert(lya_dsi_dcs_read(&io,0xcf,rx,sizeof(rx))==-EIO && m.rx_reads==4);
 m=(struct model){0};
 assert(!lya_dsi_sequence(&io,lya_boe_hbm_prepare_sec,sizeof(lya_boe_hbm_prepare_sec)));
 assert(m.headers==14 && m.val[m.writes-1]==0x14e323);
 m=(struct model){0};
 assert(!lya_dsi_sequence(&io,lya_boe_hbm_exit_sec,sizeof(lya_boe_hbm_exit_sec)));
 assert(m.headers==12 && m.val[m.writes-2]==0x210003d1 && m.val[m.writes-1]==0x429);
 m=(struct model){0};assert(!lya_dsi_sequence(&io,lya_boe_off,sizeof(lya_boe_off)));
 assert(m.headers==2 && m.writes==2 && m.val[0]==0x2805 && m.val[1]==0x1005 && m.us==130000);
 m=(struct model){0};assert(!lya_dsi_sequence(&io,lya_boe_on,sizeof(lya_boe_on)));
 assert(m.headers==21 && m.val[m.writes-2]==0x1105 && m.val[m.writes-1]==0x2905);
 for(int i=1;i<=5;i++) {
  m=(struct model){.fail=i};int ret=lya_dsi_packet(&io,0x39,payload,sizeof(payload));
  assert(ret==(i<3?-ENODEV:-ETIMEDOUT));
  assert(m.delays<=1000);
  if(i<5)assert(m.headers==0);
 }
 unsigned char broken[sizeof(lya_boe_off)];
 memcpy(broken,lya_boe_off,sizeof(broken));broken[9]=0xff;
 m=(struct model){0};assert(lya_dsi_sequence(&io,broken,sizeof(broken))==-EINVAL && !m.writes);
 for(unsigned int i=1;i<sizeof(lya_boe_off);i++) {
  if(i==9)continue; /* a complete first packet is a valid prefix */
  assert(lya_dsi_validate_sequence(lya_boe_off,i)==-EINVAL);
 }
 return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='lya-dsi-') as td:
    source = Path(td) / 'test.c'
    source.write_text(CODE)
    binary = Path(td) / 'test'
    subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror',
                    '-I' + str(ROOT / 'device/huawei/lya/ack/display'),
                    str(source), '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
print('ACK_DSI_COMMAND_HOST_PASS')
