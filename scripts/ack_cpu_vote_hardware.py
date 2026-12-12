"""Opt-in CPU vote API on the existing LYA PMCTRL owner; no consumer yet."""
from pathlib import Path
from ack_rmi_hwlock import replace_once

ROOT = Path(__file__).resolve().parents[1]
API = '''
/* Fixed Huawei LYA CPU vote domains, serialized by the existing PMCTRL owner. */
struct lya_usb_voltage *devm_lya_cpu_vote_get(struct device *consumer);
int lya_cpu_vote_read(struct lya_usb_voltage *v, unsigned int domain, unsigned int *khz);
int lya_cpu_vote_set(struct lya_usb_voltage *v, unsigned int domain, unsigned int khz);
'''
IMPLEMENTATION = '''
struct lya_usb_voltage *devm_lya_cpu_vote_get(struct device *consumer)
{
	struct lya_usb_voltage *v = devm_lya_voltage_get(consumer, "hisilicon,cpu-vote-owner");

	if (IS_ERR(v))
		return v;
	return v->cpu_vote_enabled ? v : ERR_PTR(-ENODEV);
}
EXPORT_SYMBOL_GPL(devm_lya_cpu_vote_get);

int lya_cpu_vote_read(struct lya_usb_voltage *v, unsigned int domain, unsigned int *khz)
{
	int ret;

	if (!v || !khz || domain >= 3)
		return -EINVAL;
	mutex_lock(&v->mutex);
	if (!v->cpu_vote_enabled || v->cpu_vote_faulted)
		ret = -EIO;
	else
		ret = lya_cpu_vote_result(domain, readl(v->pmctrl + 0x2dc), khz);
	mutex_unlock(&v->mutex);
	return ret;
}
EXPORT_SYMBOL_GPL(lya_cpu_vote_read);

int lya_cpu_vote_set(struct lya_usb_voltage *v, unsigned int domain, unsigned int khz)
{
	u32 offset, value, actual;
	int ret;

	if (!v)
		return -EINVAL;
	ret = lya_cpu_vote_encode(domain, khz, &offset, &value);
	if (ret)
		return ret;
	mutex_lock(&v->mutex);
	if (!v->cpu_vote_enabled || v->cpu_vote_faulted) {
		ret = -EIO;
		goto out;
	}
	/* Hardware write mask preserves other vote sources in the same word. */
	writel(value, v->pmctrl + offset);
	actual = readl(v->pmctrl + offset);
	if ((actual & 0xff) != (value & 0xff)) {
		v->cpu_vote_faulted = true;
		ret = -EIO;
	}
out:
	mutex_unlock(&v->mutex);
	return ret;
}
EXPORT_SYMBOL_GPL(lya_cpu_vote_set);
'''

def prepare(overlays):
    inputs = [Path(__file__).resolve(), ROOT/'scripts/ack_rmi_hwlock.py']
    path=ROOT/'device/huawei/lya/ack/cpufreq/lya-cpu-vote.h'
    overlays['drivers/soc/hisilicon/lya-cpu-vote.h']=path.read_bytes()
    inputs.append(path)
    name='drivers/soc/hisilicon/lya-usb-voltage.c'
    text=replace_once(overlays[name].decode(), '#include "lya-usb-voltage.h"\n',
                      '#include "lya-usb-voltage.h"\n#include "lya-cpu-vote.h"\n')
    text=replace_once(text, '\tbool cfc_failed;\n',
                      '\tbool cfc_failed;\n\tbool cpu_vote_enabled;\n\tbool cpu_vote_faulted;\n')
    text=replace_once(text, 'static int lya_voltage_probe(struct platform_device *pdev)',
                      IMPLEMENTATION+'\nstatic int lya_voltage_probe(struct platform_device *pdev)')
    text=replace_once(text, '\tv->dev = dev;\n',
                      '\tv->dev = dev;\n\tv->cpu_vote_enabled = of_property_read_bool(dev->of_node, "huawei,enable-cpu-vote");\n')
    overlays[name]=text.encode()
    for name in ('drivers/soc/hisilicon/lya-usb-voltage.h',
                 'include/linux/soc/hisilicon/lya-usb-voltage.h'):
        overlays[name]=replace_once(overlays[name].decode(), '\n#endif', API+'\n#endif').encode()
    return inputs
