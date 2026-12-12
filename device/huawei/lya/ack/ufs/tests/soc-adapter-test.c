/* SPDX-License-Identifier: GPL-2.0-only */
#include <assert.h>
#include <stdio.h>
#include "lya-ufs-soc-ack.c"

int main(void)
{
 unsigned int sys[1024]={0};struct mutex lock={.locked=1};
 struct regmap pmic={0};pmic.values[0x24]=0x11;
 struct clk clock={0};
 struct regulator vcc={.on=1,.voltage=2950000,.exclusive=1};
 struct lya_ufs_soc_ack soc={.vcc=&vcc,.sys=sys,.subsystem_clock=&clock,.pmic=&pmic,.lifecycle_lock=&lock};
 assert(lya_ufs_soc_ack_device_reset(&soc)==-EUCLEAN);
 struct clk bad={.health=-EINVAL};
 struct lya_ufs_soc_ack fresh={.vcc=&vcc,.sys=sys,.subsystem_clock=&bad,.pmic=&pmic,.lifecycle_lock=&lock};
 unsigned int writes=test_mmio_writes;
 assert(lya_ufs_soc_ack_init(&fresh)==-EINVAL && test_mmio_writes==writes && !bad.refs);
 bad=(struct clk){.fail_after_prepare=1};fresh.faulted=false;
 assert(lya_ufs_soc_ack_init(&fresh)==-EIO && test_mmio_writes==writes);
 assert(bad.refs==1 && fresh.subsystem_clock_held && fresh.faulted);
 bad=(struct clk){0};fresh.faulted=false;fresh.subsystem_clock_held=false;
 assert(lya_ufs_soc_ack_init(&fresh)==0 && bad.refs==1);
 bad.fail_release=1;
 assert(lya_ufs_soc_ack_clocks_release(&fresh)==-EIO && fresh.faulted);
 assert(!fresh.subsystem_clock_held && !bad.refs);
 assert(lya_ufs_soc_ack_init(&soc)==0&&!soc.faulted);assert(pmic.values[0x24]==0x11);
 assert(clock.refs==1&&soc.subsystem_clock_held);
 assert(pmic.values[0x43]==1&&pmic.values[0x2e3]==0);
 assert(lya_ufs_soc_ack_device_reset(&soc)==0&&!soc.faulted);
 writes=test_mmio_writes;lock.locked=0;
 assert(lya_ufs_soc_ack_init(&soc)==-EINVAL&&test_mmio_writes==writes);lock.locked=1;
 assert(lya_ufs_soc_ack_clocks_release(&soc)==0 && !clock.refs);
 /* Fail clock acquisition before any UFS SYSCTRL write. */
 clock.fail=1;writes=test_mmio_writes;
 assert(lya_ufs_soc_ack_init(&soc)==-EIO&&soc.faulted&&test_mmio_writes==writes);
 assert(lya_ufs_soc_ack_init(&soc)==-EUCLEAN&&test_mmio_writes==writes);
 clock.fail=0;
 assert(lya_ufs_soc_ack_device_reset(&soc)==-EUCLEAN);
 /* A successful reset with reacquired clocks cannot erase a SoC fault. */
 assert(soc_clock_init(&soc)==0);
 assert(lya_ufs_soc_ack_device_reset(&soc)==0&&soc.faulted);
 /* A successful device reset does not clear the earlier SoC failure. */
 assert(lya_ufs_soc_ack_init(&soc)==-EUCLEAN);
 assert(soc_write(&soc,LYA_UFS_PMIC,0,1)==-EINVAL);
 assert(soc_write(&soc,LYA_UFS_PMIC,0x24,256)==-EINVAL);
 assert(soc_write(&soc,LYA_UFS_PMIC,0x24,0)==-EINVAL);
 assert(soc_write(&soc,LYA_UFS_SCTRL,0x100,1)==-EINVAL);
 assert(soc_write(&soc,LYA_UFS_SCTRL,0x1b4,1<<14)==-EINVAL);
 assert(soc_write(&soc,LYA_UFS_SCTRL,0x274,0x003f0007)==-EINVAL);
 assert(soc_write(&soc,LYA_UFS_SYS,0xffc,1)==-EINVAL);
 clock.health=-EIO;
 assert(lya_ufs_soc_ack_clocks_release(&soc)==-EIO && clock.refs==1);
 assert(lya_ufs_soc_ack_device_reset(&soc)==-EUCLEAN);
 puts("ACTUAL_SOC_ADAPTER_TEST_PASS lifecycle guard, CCF ownership, fault latch, register bounds");
}
