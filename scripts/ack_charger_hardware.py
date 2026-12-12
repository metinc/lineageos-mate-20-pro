"""Opt-in I2C6 resources under the existing LYA touch/clock provider."""
from pathlib import Path

from ack_rmi_hwlock import replace_once

ROOT=Path(__file__).resolve().parents[1]
FILES=ROOT/'device/huawei/lya/ack/battery'


def patch_resources(data):
    text=data.decode()
    text=replace_once(text,'#define LYA_TOUCH_CLOCKS 3','#define LYA_TOUCH_CLOCKS 4')
    assert text.count('if (clock->id)\n')==2
    text=text.replace('if (clock->id)\n','if (clock->id && clock->id != 3)\n')
    text=replace_once(text,'*mask = clock->id ? BIT(1) : BIT(31);',
                      '*mask = clock->id == 3 ? BIT(30) : clock->id ? BIT(1) : BIT(31);')
    text=replace_once(text,'''u32 status;

\tif (id)
\t\treturn -EINVAL;
\twritel(BIT(14), r->crg + (assert ? 0x60 : 0x64));
\treturn readl_poll_timeout(r->crg + 0x68, status,
\t\t\t\t !!(status & BIT(14)) == assert, 1, 1000);''',
'''u32 mask, status;

\tif (id > 1)
\t\treturn -EINVAL;
\tmask = BIT(id ? 19 : 14);
\twritel(mask, r->crg + (assert ? 0x60 : 0x64));
\treturn readl_poll_timeout(r->crg + 0x68, status,
\t\t\t\t !!(status & mask) == assert, 1, 1000);''')
    text=replace_once(text,'{ "lya_i2c7", "lya_gpio1", "lya_gpio26" }',
                      '{ "lya_i2c7", "lya_gpio1", "lya_gpio26", "lya_i2c6" }')
    text=replace_once(text,'__clk_get_hw(i ? r->apb : r->pll)',
                      '__clk_get_hw(i == 0 || i == 3 ? r->pll : r->apb)')
    text=replace_once(text,'r->reset.nr_resets = 1;','r->reset.nr_resets = 2;')
    return text.encode()


def prepare(overlays):
    name='drivers/soc/hisilicon/lya-touch-resources.c'
    overlays[name]=patch_resources(overlays[name])
    inputs=[Path(__file__).resolve(),ROOT/'scripts/ack_rmi_hwlock.py',
            ROOT/'device/huawei/lya/ack/touch/lya-touch-resources.c']
    for filename in ('lya-hi6523-observe.c','lya-hi6523.h'):
        path=FILES/filename;inputs.append(path)
        overlays['drivers/soc/hisilicon/'+filename]=path.read_bytes()
    overlays['drivers/soc/hisilicon/Makefile']+=b'\nobj-$(CONFIG_HUAWEI_LYA_HI6523_OBSERVE) += lya-hi6523-observe.o\n'
    name='drivers/soc/hisilicon/Kconfig'
    overlays[name]=replace_once(overlays[name].decode(),'endmenu','''config HUAWEI_LYA_HI6523_OBSERVE
\tbool "Mate20Pro fixed read-only Hi6523 status samples"
\tdepends on ARM64 && OF && I2C && HUAWEI_LYA_TOUCH_RESOURCES
\thelp
\t  Read chip ID and two status bytes through upstream DesignWare I2C6.
\t  No charging, watchdog, interrupt or arbitrary register write interface.

endmenu''').encode()
    path=FILES/'kirin980-lya-charger.dtsi';inputs.append(path)
    overlays['arch/arm64/boot/dts/hisilicon/'+path.name]=path.read_bytes()
    overlays['arch/arm64/boot/dts/hisilicon/kirin980-lya-ufs-native.dts']+=b'\n/include/ "kirin980-lya-charger.dtsi"\n'
    return 'CONFIG_HUAWEI_LYA_HI6523_OBSERVE=y\n',inputs
