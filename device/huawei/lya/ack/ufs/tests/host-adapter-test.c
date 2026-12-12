/* SPDX-License-Identifier: GPL-2.0-only */
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "lya-ufs-host-ack.c"

static unsigned int soc_calls;
static int soc_error;
int lya_ufs_soc_ack_init(struct lya_ufs_soc_ack *soc)
{
	soc_calls++;
	if (!soc_error) soc->subsystem_clock_held=true;
	return soc_error;
}
struct fixture {
	struct device dev;
	struct mutex lock;
	struct clk clk;
	struct regulator vcc;
	struct regmap pmic;
	unsigned int regs[64], sys[64];
	struct ufs_hba hba;
	struct lya_ufs_soc_ack soc;
	struct lya_ufs_host_ack host;
};
static void init(struct fixture *f)
{
	memset(f,0,sizeof(*f));
	f->lock.locked=1;
	f->hba=(struct ufs_hba){.dev=&f->dev,.host=f,.mmio_base=f->regs,.link_off=true,
		.quirks=UFSHCD_QUIRK_PRE_LINK_ERRORS_FATAL |
		UFSHCD_QUIRK_VOPS_ERRORS_FATAL};
	f->soc=(struct lya_ufs_soc_ack){.vcc=&f->vcc,.sys=f->sys,.pmic=&f->pmic,
		.subsystem_clock=&f->clk,.lifecycle_lock=&f->lock};
	f->host=(struct lya_ufs_host_ack){.hba=&f->hba,.soc=&f->soc};
	f->regs[REG_CONTROLLER_STATUS/4]=UIC_COMMAND_READY;
	soc_calls=0;soc_error=0;
}
int main(void)
{
	unsigned int cases=0;struct fixture f;
	assert(lya_ufs_host_ack_init(NULL)==-EINVAL);cases++;
	init(&f);
	assert(lya_ufs_host_ack_init(&f.host)==0 && soc_calls==1);
	assert(f.host.phase==LYA_UFS_HOST_SOC_READY && f.hba.reads==5);
	assert(lya_ufs_host_ack_init(&f.host)==-EALREADY && soc_calls==1);
	assert(lya_ufs_host_ack_hce_notify(&f.host,PRE_CHANGE)==0);
	assert(lya_ufs_host_ack_hce_notify(&f.host,POST_CHANGE)==0);
	assert(f.host.phase==LYA_UFS_HOST_HCE_READY && soc_calls==1);cases++;
	const unsigned int required[]={UFSHCD_QUIRK_PRE_LINK_ERRORS_FATAL,UFSHCD_QUIRK_VOPS_ERRORS_FATAL};
	for(unsigned int i=0;i<sizeof(required)/sizeof(required[0]);i++) {
		init(&f);f.hba.quirks&=~required[i];
		assert(lya_ufs_host_ack_init(&f.host)==-EOPNOTSUPP && !soc_calls && !f.hba.reads);cases++;
	}
	init(&f);f.hba.quirks|=UFSHCD_QUIRK_BROKEN_UIC_CMD;
	assert(lya_ufs_host_ack_init(&f.host)==-EOPNOTSUPP && !f.hba.reads);cases++;
	init(&f);f.hba.quirks|=UFSHCI_QUIRK_BROKEN_HCE;
	assert(lya_ufs_host_ack_init(&f.host)==-EOPNOTSUPP && !f.hba.reads);cases++;
	const unsigned int busy_regs[]={REG_CONTROLLER_ENABLE, REG_UTP_TRANSFER_REQ_LIST_RUN_STOP,
		REG_UTP_TASK_REQ_LIST_RUN_STOP, REG_UTP_TRANSFER_REQ_DOOR_BELL,REG_UTP_TASK_REQ_DOOR_BELL};
	for(unsigned int i=0;i<5;i++)for(unsigned int bit=0;bit<32;bit++) {
		if(i<3 && bit)continue;
		init(&f);f.regs[busy_regs[i]/4]=1U<<bit;
		assert(lya_ufs_host_ack_init(&f.host)==-EBUSY && !soc_calls);
		assert(!f.soc.faulted && f.host.phase==LYA_UFS_HOST_COLD);cases++;
	}
	for(unsigned int which=0;which<8;which++) {
		init(&f);
		switch(which) {
		case 0:f.lock.locked=0;break;
		case 1:f.hba.outstanding_reqs=1;break;
		case 2:f.hba.outstanding_tasks=1;break;
		case 3:f.hba.active_uic_cmd=&f;break;
		case 4:f.hba.link_off=false;break;
		case 5:f.clk.health=-EIO;break;
		case 6:f.soc.faulted=true;break;
		case 7:f.hba.mmio_base=NULL;break;
		}
		assert(lya_ufs_host_ack_init(&f.host)<0 && !soc_calls && !f.hba.reads);cases++;
	}
	init(&f);soc_error=-ETIMEDOUT;
	assert(lya_ufs_host_ack_init(&f.host)==-ETIMEDOUT && soc_calls==1);
	assert(f.soc.faulted && f.host.phase==LYA_UFS_HOST_FAILED);
	assert(lya_ufs_host_ack_init(&f.host)==-EUCLEAN && soc_calls==1);cases++;
	for(unsigned int phase=0;phase<=LYA_UFS_HOST_FAILED;phase++)for(unsigned int stage=0;stage<2;stage++) {
		init(&f);f.host.phase=phase;f.soc.subsystem_clock_held=true;
		int ret=lya_ufs_host_ack_hce_notify(&f.host,stage?POST_CHANGE:PRE_CHANGE);
		if((phase==LYA_UFS_HOST_SOC_READY&&!stage)||(phase==LYA_UFS_HOST_HCE_PRE&&stage))
			assert(!ret && !f.soc.faulted);
		else assert(ret<0 && f.soc.faulted && f.host.phase==LYA_UFS_HOST_FAILED);
		assert(!soc_calls);cases++;
	}
	init(&f);f.host.phase=LYA_UFS_HOST_SOC_READY;
	assert(lya_ufs_host_ack_hce_notify(&f.host,PRE_CHANGE)==-EUCLEAN && f.soc.faulted);cases++;
	init(&f);assert(lya_ufs_host_ack_init(&f.host)==0);
	assert(lya_ufs_host_ack_hce_notify(&f.host,PRE_CHANGE)==0);
	f.regs[REG_CONTROLLER_STATUS/4]=0;
	assert(lya_ufs_host_ack_hce_notify(&f.host,POST_CHANGE)==-EIO && f.soc.faulted);cases++;
	init(&f);assert(lya_ufs_host_ack_hce_notify(&f.host,(enum ufs_notify_change_status)99)==-EINVAL);
	assert(!f.hba.reads && !f.soc.faulted);cases++;
	for(unsigned int which=0;which<5;which++) {
		init(&f);f.host.phase=LYA_UFS_HOST_SOC_READY;f.soc.subsystem_clock_held=true;
		switch(which) {
		case 0:f.hba.outstanding_tasks=1;break;
		case 1:f.hba.outstanding_reqs=1;break;
		case 2:f.hba.active_uic_cmd=&f;break;
		case 3:f.clk.health=-EIO;break;
		case 4:f.regs[REG_UTP_TRANSFER_REQ_DOOR_BELL/4]=1;break;
		}
		assert(lya_ufs_host_ack_hce_notify(&f.host,PRE_CHANGE)<0);
		assert(f.soc.faulted && f.host.phase==LYA_UFS_HOST_FAILED && !soc_calls);cases++;
	}
	printf("ACTUAL_HOST_ADAPTER_TEST_PASS %u cases\n",cases);
}
