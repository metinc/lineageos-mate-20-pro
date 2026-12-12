"""Stage I2C3 and the LYA direct-charge hardware and protocol trials."""
import hashlib
from pathlib import Path

from ack_rmi_hwlock import replace_once

ROOT = Path(__file__).resolve().parents[1]
BATTERY = ROOT / 'device/huawei/lya/ack/battery'


def patch_resources(text, i2c4):
    clock_id = 6 if i2c4 else 4
    uses_i2c = 'clock->id != 0 && clock->id != 3'
    parent = 'i == 0 || i == 3'
    names_tail = '"lya_gpio9" };' if i2c4 else '"lya_i2c6" };'
    if i2c4:
        uses_i2c += ' && clock->id != 4'
        parent += ' || i == 4'
    else:
        uses_i2c = 'clock->id && clock->id != 3'
    text = replace_once(text, f'#define LYA_TOUCH_CLOCKS {clock_id}',
                        f'#define LYA_TOUCH_CLOCKS {clock_id + 2}')
    assert text.count(f'if ({uses_i2c})') == 2
    text = text.replace(f'if ({uses_i2c})', f'if ({uses_i2c} && clock->id != {clock_id})')
    text = replace_once(text, '__clk_get_hw(' + parent + ' ? r->pll : r->apb)',
                        f'__clk_get_hw({parent} || i == {clock_id} ? r->pll : r->apb)')
    text = replace_once(text, names_tail, names_tail.replace(' };', ', "lya_i2c3", "lya_gpio21" };'))
    text = replace_once(text, '\t*mask = clock->id == 3 ? BIT(30)', f'''\tif (clock->id == {clock_id}) {{
		*mask = BIT(7);
		return r->crg + 0x20;
	}}
	if (clock->id == {clock_id + 1}) {{
		*mask = BIT(21);
		return r->crg + 0x10;
	}}
	*mask = clock->id == 3 ? BIT(30)''')
    text = replace_once(text, '''u32 mask, status;

	if (id > 1)
		return -EINVAL;
	mask = BIT(id ? 19 : 14);
	writel(mask, r->crg + (assert ? 0x60 : 0x64));
	return readl_poll_timeout(r->crg + 0x68, status,''', '''u32 mask, status;
	void __iomem *reset;

	if (id > 2)
		return -EINVAL;
	reset = r->crg + (id == 2 ? 0x78 : 0x60);
	mask = BIT(id == 2 ? 7 : id == 1 ? 19 : 14);
	writel(mask, reset + (assert ? 0 : 4));
	return readl_poll_timeout(reset + 8, status,''')
    return replace_once(text, 'r->reset.nr_resets = 2;', 'r->reset.nr_resets = 3;'), clock_id


def apply(data, kernel, inputs, i2c4):
    def stage(target, path):
        data[target] = path.read_bytes()
        inputs[str(path.relative_to(ROOT))] = hashlib.sha256(data[target]).hexdigest()

    name = 'drivers/soc/hisilicon/lya-touch-resources.c'
    resources = data[name] if name in data else (kernel / name).read_bytes()
    text, clock_id = patch_resources(resources.decode(), i2c4)
    data[name] = text.encode()
    stage('drivers/soc/hisilicon/lya-scp-hardware.c', BATTERY / 'lya-scp-hardware.c')
    stage('drivers/soc/hisilicon/lya-scp-auth.c', BATTERY / 'lya-scp-auth.c')
    stage('drivers/soc/hisilicon/lya-scp-cable.c', BATTERY / 'lya-scp-cable.c')
    name = 'drivers/soc/hisilicon/Makefile'
    makefile = data[name] if name in data else (kernel / name).read_bytes()
    data[name] = makefile + b'''
obj-$(CONFIG_HUAWEI_LYA_SCP_HARDWARE) += lya-scp-hardware.o lya-scp-cable.o
obj-$(CONFIG_HUAWEI_LYA_SCP_AUTH) += lya-scp-auth.o
'''
    name = 'drivers/soc/hisilicon/Kconfig'
    kconfig = data[name] if name in data else (kernel / name).read_bytes()
    data[name] = replace_once(kconfig.decode(), 'endmenu', '''config HUAWEI_LYA_SCP_HARDWARE
	bool "Huawei LYA direct-charge hardware"
	depends on ARM64 && OF && I2C && GPIOLIB && HUAWEI_LYA_DIAG
	select REGMAP_I2C
	default y

config HUAWEI_LYA_SCP_AUTH
	bool "Huawei LYA SCP authentication trial"
	depends on HUAWEI_LYA_SCP_HARDWARE && HUAWEI_LYA_BATTERY_POWER && NET
	default y

endmenu''').encode()
    base = 'arch/arm64/boot/dts/hisilicon/'
    filename = 'kirin980-lya-scp-hardware.dtsi'
    stage(base + filename, BATTERY / filename)
    data[base + 'kirin980-lya-ufs-native.dts'] += f'''
/include/ "{filename}"

&lya_scp_i2c3 {{
	clocks = <&lya_touch_resources {clock_id}>, <&lya_touch_apb>;
}};

&lya_scp_gpio21 {{
	clocks = <&lya_touch_resources {clock_id + 1}>;
}};
'''.encode()
    path = Path(__file__).resolve()
    inputs[str(path.relative_to(ROOT))] = hashlib.sha256(path.read_bytes()).hexdigest()
