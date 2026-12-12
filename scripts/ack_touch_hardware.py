"""Opt-in LYA touchscreen overlays; keeps USB/UFS baseline sources untouched."""
import subprocess
from pathlib import Path

from ack_rmi_touch import prepare as prepare_rmi, prepare_irq_handling
from ack_rmi_hwlock import replace_once

ROOT = Path(__file__).resolve().parents[1]
FILES = ROOT / 'device/huawei/lya/ack/touch'


def prepare(overlays, common, pin, packed_widths=False):
    inputs = [Path(__file__).resolve(), ROOT / 'scripts/ack_rmi_touch.py',
              ROOT / 'scripts/ack_rmi_hwlock.py']
    name = 'drivers/input/rmi4/rmi_i2c.c'
    data = subprocess.check_output(['git', '-C', str(common), 'show', pin + ':' + name])
    overlays[name] = prepare_rmi(data)
    name = 'drivers/input/rmi4/rmi_driver.c'
    text = subprocess.check_output(['git', '-C', str(common), 'show', pin + ':' + name],
                                   text=True)
    overlays[name] = prepare_irq_handling(text).encode()
    for file in ('lya-touch-resources.c', 'lya-touch-power.c'):
        path = FILES / file
        overlays['drivers/soc/hisilicon/' + file] = path.read_bytes()
        inputs.append(path)
    name = 'drivers/soc/hisilicon/Makefile'
    overlays[name] += b'\nobj-$(CONFIG_HUAWEI_LYA_TOUCH_RESOURCES) += lya-touch-resources.o lya-touch-power.o\n'
    name = 'drivers/soc/hisilicon/Kconfig'
    text = replace_once(overlays[name].decode(), 'endmenu', '''config HUAWEI_LYA_TOUCH_RESOURCES
\tbool "Mate20Pro I2C7/GPIO touch clocks, reset and supplies"
\tdepends on ARM64 && OF && HUAWEI_LYA_DIAG && COMMON_CLK && REGULATOR && SPMI
\tdepends on RESET_CONTROLLER && REGMAP
\thelp
\t  LYA-specific resources for the upstream Synaptics RMI4 I2C driver.
\t  Requires the existing LYA USB/UFS PPLL0 and secure SPMI providers.
\t  Leaves touch clocks and supplies on during early bring-up.

endmenu''')
    overlays[name] = text.encode()
    path = FILES / 'kirin980-lya-touch.dtsi'
    tree = path.read_bytes()
    if packed_widths:
        from ack_rmi_f12_widths import prepare as prepare_widths
        name = 'drivers/input/rmi4/rmi_f12.c'
        data = subprocess.check_output(['git', '-C', str(common), 'show', pin + ':' + name])
        overlays[name] = prepare_widths(data)
        inputs.append(ROOT / 'scripts/ack_rmi_f12_widths.py')
        tree = replace_once(tree.decode(), 'reg = <0x12>;',
                            'reg = <0x12>;\n\t\t\t\tsyna,packed-widths;').encode()
    overlays['arch/arm64/boot/dts/hisilicon/' + path.name] = tree
    inputs.append(path)
    name = 'arch/arm64/boot/dts/hisilicon/kirin980-lya-ufs-native.dts'
    assert b'kirin980-lya-touch' not in overlays[name]
    overlays[name] += b'\n/include/ "kirin980-lya-touch.dtsi"\n'
    fragment = FILES / 'lya-touch.fragment'
    inputs.append(fragment)
    return fragment.read_text(), inputs
