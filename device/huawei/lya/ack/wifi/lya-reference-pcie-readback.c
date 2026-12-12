#include <linux/module.h>
#include <linux/kallsyms.h>
#include <linux/iommu.h>
#include "pcie-kirin.h"

static int __init lya_readback_init(void)
{
    struct kirin_pcie *p = (void *)kallsyms_lookup_name("g_kirin_pcie");
    u32 (*rd)(struct pcie_port *, u32) = (void *)kallsyms_lookup_name("kirin_pcie_readl_rc");
    unsigned int i, j;
    if (!p || !rd) return -ENOENT;
    mutex_lock(&p->pm_lock);
    if (!atomic_read(&p->is_power_on) || atomic_read(&p->usr_suspend)) {
        mutex_unlock(&p->pm_lock);
        return -EBUSY;
    }
    if (p->ep_dev) {
        struct device *dev = &p->ep_dev->dev;
        struct pci_dev *root = pci_upstream_bridge(p->ep_dev);
        struct dma_map_ops *ops = get_dma_ops(dev);
        void *swiotlb = (void *)kallsyms_lookup_name("swiotlb_dma_ops");
        void *iommu = (void *)kallsyms_lookup_name("iommu_dma_ops");

        pr_info("LYA_PCIE_DMA pci=%s vendor=%04x device=%04x swiotlb=%d iommu_ops=%d iommu_domain=%d coherent=%d pfn_offset=%lx mask=%llx\n",
                pci_name(p->ep_dev), p->ep_dev->vendor, p->ep_dev->device,
                swiotlb && ops == swiotlb, iommu && ops == iommu,
                iommu_get_domain_for_dev(dev) != NULL, is_device_dma_coherent(dev),
                dev->dma_pfn_offset, (unsigned long long)dma_get_mask(dev));
        if (root) {
            u32 config[8] = { [0 ... 7] = ~0U };
            int ret = 0;

            for (i = 0; i < ARRAY_SIZE(config); i++)
                ret |= pci_read_config_dword(root, 0x10 + 4 * i, &config[i]);
            pr_info("LYA_PCIE_ROOT_CONFIG ret=%d 10=%08x 14=%08x 18=%08x 1c=%08x 20=%08x 24=%08x 28=%08x 2c=%08x\n",
                    ret, config[0], config[1], config[2], config[3],
                    config[4], config[5], config[6], config[7]);
        }
    } else {
        pr_info("LYA_PCIE_DMA endpoint unavailable\n");
    }
    pr_info("LYA_PCIE_CHECK id=%08x viewport=%08x ob0ctrl=%08x ob1ctrl=%08x\n", rd(&p->pp, 0), rd(&p->pp, 0x900), rd(&p->pp, 0x300004), rd(&p->pp, 0x300204));
    for (i = 0; i < 4; i++) {
        u32 v[8];
        for (j = 0; j < 8; j++) v[j] = rd(&p->pp, 0x300100 + i * 0x200 + j * 4);
        pr_info("LYA_PCIE_IB %u %08x %08x %08x %08x %08x %08x %08x %08x\n", i, v[0], v[1], v[2], v[3], v[4], v[5], v[6], v[7]);
    }
    mutex_unlock(&p->pm_lock);
    return 0;
}
static void __exit lya_readback_exit(void) { }
module_init(lya_readback_init);
module_exit(lya_readback_exit);
MODULE_LICENSE("GPL");
