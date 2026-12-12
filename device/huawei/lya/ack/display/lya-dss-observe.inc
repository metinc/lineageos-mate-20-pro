/* SPDX-License-Identifier: GPL-2.0-only */
/* Optional read-only observation of the retained D2 translation state. The
 * caller has already checked the boot display identity. Logical channel D2
 * and physical D2 do not occupy the same index in the reference V501 tables:
 * inspect both logical D2's streams 0..3 and physical D2's stream 21. The
 * property is absent
 * by default: safe access with the bootloader's clock state is not yet proven.
 * No register is written and this does not establish DMA-BUF coherency.
 */
static void lya_report_d2_smmu(struct device *dev, struct lya_boot_display *lya)
{
	void __iomem *smmu;
	u32 scr, smr[4], physical_d2_smr, ctrl;
	unsigned int i;

	if (!of_property_read_bool(dev->of_node, "huawei,diagnostic-d2-smmu-read"))
		return;
	smmu = devm_ioremap(dev, 0xe8680000, 0x1000);
	if (!smmu) {
		dev_warn(dev, "D2 SMMU diagnostic map failed\n");
		return;
	}
	ctrl = readl(lya->rdma + 0x1c);
	scr = readl(smmu);
	for (i = 0; i < ARRAY_SIZE(smr); i++)
		smr[i] = readl(smmu + 0x20 + i * 4);
	physical_d2_smr = readl(smmu + 0x20 + 21 * 4);
	dev_info(dev, "D2 diagnostic: rdma_ctrl=%08x smmu_scr=%08x logical_d2=%08x,%08x,%08x,%08x physical_d2=%08x\n",
		 ctrl, scr, smr[0], smr[1], smr[2], smr[3], physical_d2_smr);
}
