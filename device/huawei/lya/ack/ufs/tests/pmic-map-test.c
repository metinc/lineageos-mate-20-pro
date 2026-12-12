/* SPDX-License-Identifier: GPL-2.0-only */
#include <assert.h>
#include <stdio.h>
#include "lya-ufs-pmic-ack.c"
int main(void)
{
 struct spmi_device dev={.usid=9};struct regmap shared={0};
 assert(lya_ufs_pmic_map(&dev)==ERR_PTR(-EPROBE_DEFER));
 test_joint_map=&shared;
 assert(lya_ufs_pmic_map(&dev)==ERR_PTR(-EPROBE_DEFER));
 dev.dev.bound=true;
 assert(lya_ufs_pmic_map(&dev)==&shared);
 for(unsigned int sid=0;sid<16;sid++)if(sid!=9){dev.usid=sid;assert(lya_ufs_pmic_map(&dev)==ERR_PTR(-EINVAL));}
 dev.usid=9;test_machine_lya=false;assert(lya_ufs_pmic_map(&dev)==ERR_PTR(-EINVAL));
 assert(lya_ufs_pmic_map(0)==ERR_PTR(-EINVAL));
 puts("ACTUAL_PMIC_MAP_TEST_PASS SID, board, deferred supplier, same shared map");
}
