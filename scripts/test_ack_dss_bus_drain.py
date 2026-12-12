#!/usr/bin/env python3
"""Exercise the actual PMCTRL idle/restart transaction with injected faults."""
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
CODE = r'''
#include <assert.h>
#include <stddef.h>
#include "lya-dss-bus-drain.h"
struct model {
 unsigned int reg[3], original[3], writes[2], delays;
 int count, phase, fault;
};
static unsigned int read_reg(void *context, unsigned int offset) {
 struct model *m=context;
 assert(offset>=0x380 && offset<=0x388 && !(offset&3));
 return m->reg[(offset-0x380)/4];
}
static void write_reg(void *context,unsigned int offset,unsigned int value) {
 struct model *m=context;
 assert(offset==LYA_DSS_IDLE_REQ && m->count<2);
 assert(value==0x20002000U || value==0x20000000U);
 m->writes[m->count++]=value;
 m->phase=m->count;
 if(m->fault!=4) m->reg[0]=(m->reg[0]&~LYA_DSS_IDLE_BIT)|(value&LYA_DSS_IDLE_BIT);
}
static void delay(void *context) {
 struct model *m=context;
 m->delays++;
 if(m->phase==1 && m->delays>=3) {
  if(m->fault!=1 && m->fault!=2) m->reg[1]|=LYA_DSS_IDLE_BIT;
  if(m->fault!=1 && m->fault!=3) m->reg[2]|=LYA_DSS_IDLE_BIT;
 }
 if(m->phase==2 && m->fault!=5) {
  m->reg[1]&=~LYA_DSS_IDLE_BIT;m->reg[2]&=~LYA_DSS_IDLE_BIT;
 }
}
static struct model initial(void) {
 return (struct model){.reg={0x40,0x80,0x100},.original={0x40,0x80,0x100}};
}
int main(void) {
 struct model m=initial();struct lya_dss_bus_cycle result={0};
 struct lya_dss_bus_io io={&m,read_reg,write_reg,delay};
 assert(lya_dss_bus_drain(NULL,&result)==-EINVAL);
 assert(lya_dss_bus_drain(&io,NULL)==-EINVAL);
 assert(!lya_dss_bus_drain(&io,&result));
 assert(m.count==2 && m.writes[0]==0x20002000U && m.writes[1]==0x20000000U);
 assert(result.idle.request & result.idle.ack & result.idle.status & LYA_DSS_IDLE_BIT);
 assert(!((result.active.request|result.active.ack|result.active.status)&LYA_DSS_IDLE_BIT));
 for(int i=0;i<3;i++)assert(m.reg[i]==m.original[i]);
 for(int i=0;i<3;i++) {
  m=initial();m.reg[i]|=LYA_DSS_IDLE_BIT;
  assert(lya_dss_bus_drain(&io,&result)==-EBUSY && !m.count && !m.delays);
  assert(m.reg[i]&LYA_DSS_IDLE_BIT);
 }
 for(int fault=1;fault<=5;fault++) {
  m=initial();m.fault=fault;
  assert(lya_dss_bus_drain(&io,&result)==-ETIMEDOUT);
  assert(m.count==2 && m.writes[1]==0x20000000U && m.delays<=200);
  for(int i=0;i<3;i++)assert((m.reg[i]&~LYA_DSS_IDLE_BIT)==m.original[i]);
 }
}
'''


def main():
    with tempfile.TemporaryDirectory() as temporary:
        directory = Path(temporary)
        source = directory / 'test.c'
        binary = directory / 'test'
        source.write_text(CODE)
        subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror',
                        '-I' + str(ROOT / 'device/huawei/lya/ack/display'),
                        str(source), '-o', str(binary)], check=True)
        subprocess.run([str(binary)], check=True)
    print('ACK_DSS_BUS_DRAIN_HOST_PASS')


if __name__ == '__main__':
    main()
