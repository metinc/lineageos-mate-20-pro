#!/usr/bin/env python3
"""Exercise the actual cold-boot adapter against local HCI/kernel API stubs."""
import hashlib
import json
import os
import re
from pathlib import Path
import subprocess

from test_ack_ufs_reset import SHIM

ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/'work/kernel-ack-6.18'
UFS=ROOT/'device/huawei/lya/ack/ufs'
OUT=BASE/'ufs-port/host-tests'
HCI=r'''
#pragma once
#include "shim.h"
#define READ_ONCE(x) (x)
#define dev_err(...) ((void)0)
#define dev_info(...) ((void)0)
#define UFSHCI_QUIRK_BROKEN_HCE (1U<<8)
#define UFSHCD_QUIRK_BROKEN_UIC_CMD (1U<<15)
#define UFSHCD_QUIRK_PRE_LINK_ERRORS_FATAL (1U<<29)
#define UFSHCD_QUIRK_VOPS_ERRORS_FATAL (1U<<30)
#define REG_CONTROLLER_ENABLE 0x34
#define REG_CONTROLLER_STATUS 0x30
#define REG_UTP_TRANSFER_REQ_DOOR_BELL 0x58
#define REG_UTP_TASK_REQ_DOOR_BELL 0x78
#define REG_UTP_TRANSFER_REQ_LIST_RUN_STOP 0x60
#define REG_UTP_TASK_REQ_LIST_RUN_STOP 0x80
#define CONTROLLER_ENABLE 1
#define UIC_COMMAND_READY 8
enum ufs_notify_change_status {PRE_CHANGE, POST_CHANGE};
struct ufs_hba {struct device*dev;void*host;void*mmio_base;bool link_off;
 unsigned int quirks,reads;void*active_uic_cmd;unsigned long outstanding_reqs,outstanding_tasks;};
static inline bool ufshcd_is_link_off(struct ufs_hba*h){return h->link_off;}
static inline unsigned int ufshcd_readl(struct ufs_hba*h,unsigned int reg){
 assert(reg==0x34||reg==0x30||reg==0x58||reg==0x78||reg==0x60||reg==0x80);
 h->reads++;return ((unsigned int*)h->mmio_base)[reg/4];}
'''


def identity(path):
    return {'path':str(path.relative_to(ROOT)), 'sha256':hashlib.sha256(path.read_bytes()).hexdigest()}


def main():
    header=BASE/'ufs-kernel/include/ufs/ufshcd.h'
    for name,bit in [('UFSHCI_QUIRK_BROKEN_HCE',8),('UFSHCD_QUIRK_BROKEN_UIC_CMD',15),
                     ('UFSHCD_QUIRK_PRE_LINK_ERRORS_FATAL',29),('UFSHCD_QUIRK_VOPS_ERRORS_FATAL',30)]:
        if not re.search(name+r'\s*=\s*1U?\s*<<\s*'+str(bit)+r'\s*,',header.read_text()):
            raise RuntimeError('Mocked quirk bit differs from actual ACK: '+name)
    inc=OUT/'include'
    inc.mkdir(parents=True,exist_ok=True)
    (inc/'shim.h').write_text(SHIM)
    paths=['linux/io.h','linux/clk.h','linux/mutex.h','linux/regmap.h',
           'linux/err.h','linux/errno.h','linux/lockdep.h','linux/soc/hisilicon/lya-usb-gates.h']
    for name in paths:
        path=inc/name;path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text('#include "shim.h"\n#include <asm-generic/errno.h>\n')
    hci=inc/'ufs/ufshcd.h';hci.parent.mkdir(parents=True,exist_ok=True);hci.write_text(HCI)
    test=UFS/'tests/host-adapter-test.c';exe=OUT/'test'
    subprocess.run(['cc','-std=gnu11','-Wall','-Wextra','-Werror','-Wno-unused-parameter',
                    '-fsanitize=address,undefined','-I'+str(inc),'-I'+str(UFS),str(test),'-o',str(exe)],check=True)
    result=subprocess.check_output([str(exe)],text=True,env={**os.environ,'ASAN_OPTIONS':'detect_leaks=0'})
    report={'status':'actual_cold_boot_host_adapter_tests_passed', 'stdout':result,
            'inputs':[identity(p) for p in (Path(__file__),ROOT/'scripts/test_ack_ufs_reset.py',
                      UFS/'lya-ufs-host-ack.c',UFS/'lya-ufs-host-ack.h',UFS/'lya-ufs-soc-ack.h',test,inc/'shim.h',hci,header)],
            'hardware_tested':False,'limits':['Mocked HCI reads and SoC-init callback, not real register timing or DMA.',
                      'No platform driver, PMIC writes, IRQ/DMA allocation or storage I/O.',
                      'Core HCE/DME error propagation is tested separately.']}
    (ROOT/'reports/kernel-ack-ufs-host-tests.json').write_text(json.dumps(report,indent=2)+'\n')
    print(result,end='')


if __name__=='__main__':
    main()
