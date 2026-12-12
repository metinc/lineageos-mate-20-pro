#!/usr/bin/env python3
"""Compare actual Huawei/ACK HCE functions, guarding against quirk name reuse."""
import hashlib
import json
import os
import re
from pathlib import Path
import subprocess

from test_ack_ufs_vops_errors import STUBS, extract

ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/'work/kernel-ack-6.18'
OUT=BASE/'ufs-port/hce-mapping-tests'
EXTRA=r'''
static unsigned int ufshcd_readl(struct ufs_hba*h,int reg){assert(reg==REG_CONTROLLER_ENABLE);return h->active?1:0;}
static void msleep(unsigned int n){assert(n==1||n==5);}
static void vendor_stop(struct ufs_hba*h,bool force){assert(force);ufshcd_hba_stop(h);}
'''
MAIN=r'''
static struct ufs_hba_variant_params params={.hba_enable_delay_us=10};
static void hardware_trace(const char*in,char*out){while(*in){if(*in!='U'&&*in!='W')*out++=*in;in++;}*out=0;}
int main(void){unsigned int cases=0;
 for(unsigned int active=0;active<2;active++)for(unsigned int old_flag=0;old_flag<2;old_flag++){
  struct ufs_hba old={.active=active,.quirks=old_flag?(1U<<6):0,.vps=&params};
  struct ufs_hba now={.active=active,.quirks=UFSHCD_QUIRK_VOPS_ERRORS_FATAL,.vps=&params};
  current=&old;assert(vendor_enable(&old)==0&&old.active&&old.starts==1&&!old.resets);
  current=&now;assert(ack_enable(&now)==0&&now.active&&now.starts==1&&!now.resets);
  char left[128],right[128];hardware_trace(old.trace,left);hardware_trace(now.trace,right);
  assert(!strcmp(left,right)&&old.stops==now.stops&&old.post_calls==now.post_calls);cases++;
 }
 for(unsigned int fatal=0;fatal<2;fatal++){
  struct ufs_hba wrong={.quirks=UFSHCI_QUIRK_BROKEN_HCE|(fatal?UFSHCD_QUIRK_VOPS_ERRORS_FATAL:0),.vps=&params};
  current=&wrong;
  assert(ack_enable(&wrong)==-EIO&&!wrong.starts&&!wrong.active&&wrong.resets==1&&!wrong.enables);cases++;
 }
 printf("ACTUAL_HUAWEI_ACK_HCE_MAPPING_PASS %u cases\n",cases);
}
'''


def defined(text,signature):
    match=re.search(re.escape(signature)+r'[^;{}]*\{',text)
    assert match,signature
    return extract(text[match.start():],signature)


def main():
    vendor=ROOT/'work/kernel-screen-log/kernel/source/drivers/scsi/ufs/ufshcd.c'
    header=ROOT/'work/kernel-screen-log/kernel/source/drivers/scsi/ufs/ufshcd.h'
    ack=BASE/'ufs-kernel/drivers/ufs/core/ufshcd.c'
    text=vendor.read_text()
    old=defined(text,'static int ufshcd_hba_enable(')
    assert 'UFSHCD_QUIRK_BROKEN_HCE' not in old and 'ufshcd_hba_start(hba)' in old
    recovery=defined(text,'static int ufshcd_host_reset_and_restore(')
    assert 'if (!(hba->quirks & UFSHCD_QUIRK_BROKEN_HCE))' in recovery
    assert re.search(r'\bUFSHCD_QUIRK_BROKEN_HCE\s+UFS_BIT\(6\)',header.read_text())
    old=old.replace('ufshcd_hba_enable(', 'vendor_enable(',1).replace('ufshcd_is_hba_active(', 'vendor_inactive(').replace('ufshcd_hba_stop(hba, true)', 'vendor_stop(hba, true)')
    state=extract(text,'static inline int ufshcd_is_hba_active(').replace('ufshcd_is_hba_active(', 'vendor_inactive(',1)
    new=extract(ack.read_text(),'static int ufshcd_hba_execute_hce(')+extract(ack.read_text(),'int ufshcd_hba_enable(')
    new=new.replace('ufshcd_hba_execute_hce(', 'ack_execute(',1).replace('ufshcd_hba_execute_hce(hba)', 'ack_execute(hba)').replace('ufshcd_hba_enable(', 'ack_enable(',1)
    stubs=STUBS.replace('#define UFSHCI_QUIRK_BROKEN_HCE 1U','#define UFSHCI_QUIRK_BROKEN_HCE (1U<<8)')
    stubs=stubs.replace('return h->reset;', 'return h->active ? h->reset : -EIO;')
    OUT.mkdir(parents=True,exist_ok=True);test=OUT/'test.c'
    test.write_text(stubs+EXTRA+state+old+new+MAIN)
    exe=OUT/'test'
    subprocess.run(['cc','-std=gnu11','-Wall','-Wextra','-Werror','-Wno-unused-function',
                    '-fsanitize=address,undefined',str(test),'-o',str(exe)],check=True)
    result=subprocess.check_output([str(exe)],text=True,env={**os.environ,'ASAN_OPTIONS':'detect_leaks=0'})
    report={'status':'actual_huawei_and_ack_hce_mapping_verified','stdout':result,
            'inputs':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest()
                      for p in (vendor,header,ack,Path(__file__),ROOT/'scripts/test_ack_ufs_vops_errors.py',test)},
            'vendor_broken_hce_meaning':'Force full hardware reset during error recovery; normal HCE start at boot.',
            'ack_broken_hce_meaning':'Skip HCE start and use DME reset/enable.',
            'hardware_tested':False,'limits':['Actual function bodies, modeled register readiness and IRQ/timeout calls.',
                      'Does not prove real HCE completion, UIC timing or M-PHY link.']}
    (ROOT/'reports/kernel-ack-ufs-hce-mapping-tests.json').write_text(json.dumps(report,indent=2)+'\n')
    print(result,end='')


if __name__=='__main__':
    main()
