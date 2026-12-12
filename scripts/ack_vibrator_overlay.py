"""Stage the LYA PMIC vibrator and its firmware-mediated I2C4 resources."""
import hashlib
from pathlib import Path

from ack_rmi_hwlock import replace_once

ROOT = Path(__file__).resolve().parents[1]
FILES = ROOT / 'device/huawei/lya/ack/vibrator'


def apply(data, kernel, inputs, *, vibrator, torch, camera_rails, nfc=False):
    def stage(name, path):
        data[name] = path.read_bytes()
        inputs[str(path.relative_to(ROOT))] = hashlib.sha256(data[name]).hexdigest()

    name = 'drivers/soc/hisilicon/lya-touch-resources.c'
    text = (kernel / name).read_text()
    text = replace_once(text, '#define LYA_TOUCH_CLOCKS 4', '#define LYA_TOUCH_CLOCKS 6')
    assert text.count('if (clock->id && clock->id != 3)') == 2
    text = text.replace('if (clock->id && clock->id != 3)',
                        'if (clock->id != 0 && clock->id != 3 && clock->id != 4)')
    text = replace_once(text, '\t*mask = clock->id == 3 ? BIT(30)',
                        '''\tif (clock->id == 4) {
		*mask = BIT(27);
		return r->crg + 0x20;
	}
	if (clock->id == 5) {
		*mask = BIT(9);
		return r->crg + 0x10;
	}
	*mask = clock->id == 3 ? BIT(30)''')
    text = replace_once(text, '"lya_i2c6" };', '"lya_i2c6", "lya_i2c4", "lya_gpio9" };')
    text = replace_once(text, '__clk_get_hw(i == 0 || i == 3 ? r->pll : r->apb)',
                        '__clk_get_hw(i == 0 || i == 3 || i == 4 ? r->pll : r->apb)')
    data[name] = text.encode()

    name = 'drivers/i2c/busses/i2c-designware-platdrv.c'
    text = (kernel / name).read_text()
    mark = 'static int dw_i2c_plat_request_regs'
    text = replace_once(text, mark, '#include "lya-i2c4-secure.inc"\n\n' + mark)
    mark = '\tif (device_is_compatible(dev->dev, "intel,xe-i2c"))'
    text = replace_once(text, mark, '''\tif (device_is_compatible(dev->dev, "hisilicon,kirin980-i2c4-secure"))
		return lya_i2c4_request_regs(dev);

''' + mark)
    mark = '\tret = i2c_dw_probe(dev);'
    text = replace_once(text, mark, """\tif (device_is_compatible(device, "hisilicon,kirin980-i2c4-secure")) {
		ret = lya_i2c4_check(dev);
		if (ret)
			goto exit_probe;
	}

""" + mark)
    mark = '\t{ .compatible = "snps,designware-i2c", },'
    text = replace_once(text, mark, mark + '\n\t{ .compatible = "hisilicon,kirin980-i2c4-secure" },')
    data[name] = text.encode()
    stage('drivers/i2c/busses/lya-i2c4-secure.inc', FILES / 'lya-i2c4-secure.inc')

    if vibrator or camera_rails:
        stage('drivers/input/misc/lya-pmic-vibrator.c', FILES / 'lya-pmic-vibrator.c')
        name = 'drivers/input/misc/Makefile'
        data[name] = data.get(name, (kernel / name).read_bytes()) + b'\nobj-$(CONFIG_HUAWEI_LYA_PMIC_VIBRATOR) += lya-pmic-vibrator.o\n'

        name = 'drivers/input/misc/Kconfig'
        data[name] = data.get(name, (kernel / name).read_bytes()) + b"""
config HUAWEI_LYA_PMIC_VIBRATOR
	bool "Huawei LYA PMIC vibrator"
	depends on INPUT_MISC && I2C && SPMI && GPIOLIB && REGULATOR
	select REGMAP_I2C
	default y
"""

    base = 'arch/arm64/boot/dts/hisilicon/'
    filename = 'kirin980-lya-vibrator.dtsi'
    stage(base + filename, FILES / filename)
    dts = base + 'kirin980-lya-ufs-native.dts'
    data[dts] += f'\n/include/ "{filename}"\n'.encode()
    if not vibrator and not camera_rails:
        data[dts] += b'\n&{/i2c@fdf0d000/vibrator@20} { status = "disabled"; };\n'
    if nfc:
        filename = 'kirin980-lya-nfc.dtsi'
        stage(base + filename, FILES.parent / 'nfc' / filename)
        data[dts] += f'\n/include/ "{filename}"\n'.encode()
        name = 'drivers/i2c/busses/lya-pn80t.c'
        stage(name, FILES.parent / 'nfc' / 'lya-pn80t.c')
        name = 'drivers/i2c/busses/Makefile'
        data[name] = data.get(name, (kernel / name).read_bytes()) + b'\nobj-y += lya-pn80t.o\n'
    if camera_rails:
        filename = 'kirin980-lya-camera-rails.dtsi'
        stage(base + filename, FILES.parent / 'camera' / filename)
        data[dts] += f'\n/include/ "{filename}"\n'.encode()
        if not vibrator:
            data[dts] += b'\n&{/i2c@fdf0d000/vibrator@20} { huawei,disable-haptics; };\n'
    if torch:
        name = 'drivers/leds/leds-lya-mp3331.c'
        stage(name, FILES.parent / 'camera/leds-lya-mp3331.c')
        name = 'drivers/leds/Makefile'
        data[name] = (kernel / name).read_bytes() + b'\nobj-$(CONFIG_LEDS_LYA_MP3331) += leds-lya-mp3331.o\n'
        name = 'drivers/leds/Kconfig'
        data[name] = (kernel / name).read_bytes() + b"""
config LEDS_LYA_MP3331
	bool "Huawei LYA MP3331 torch"
	depends on I2C && LEDS_CLASS
	select REGMAP_I2C
	default y
"""
        data[dts] += b"""
&{/i2c@fdf0d000} {
    led-controller@67 {
        compatible = "huawei,lya-mp3331-torch";
        reg = <0x67>;
    };
};
"""

    path = Path(__file__).resolve()
    inputs[str(path.relative_to(ROOT))] = hashlib.sha256(path.read_bytes()).hexdigest()
