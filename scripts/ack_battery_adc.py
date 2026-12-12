"""Explicit temperature-query overlay sharing LYA's existing USB/IPC owner."""
from pathlib import Path
import struct

from ack_rmi_hwlock import replace_once

ROOT = Path(__file__).resolve().parents[1]
FILES = ROOT / 'device/huawei/lya/ack/battery'

PROVIDER_API = '''
/* Fixed battery channel 10, serialized with the existing USB/CFC IPC owner. */
struct lya_usb_voltage *devm_lya_battery_adc_get(struct device *consumer);
int lya_battery_adc_read(struct lya_usb_voltage *voltage, int *sample);
'''

PROVIDER = '''
struct lya_usb_voltage *devm_lya_battery_adc_get(struct device *consumer)
{
\tstruct lya_usb_voltage *v;

\tv = devm_lya_voltage_get(consumer, "hisilicon,battery-adc");
\tif (IS_ERR(v))
\t\treturn v;
\treturn v->adc_enabled ? v : ERR_PTR(-ENODEV);
}
EXPORT_SYMBOL_GPL(devm_lya_battery_adc_get);

int lya_battery_adc_read(struct lya_usb_voltage *v, int *sample)
{
\tint ret;

\tif (!v || !sample)
\t\treturn -EINVAL;
\tmutex_lock(&v->mutex);
\tif (!v->adc_enabled) {
\t\tret = -ENODEV;
\t\tgoto out;
\t}
\tret = lya_battery_adc_transaction(&v->io, &v->adc_state, sample);
\tif (ret)
\t\tdev_err_ratelimited(v->dev,
\t\t\t"battery ADC error %d tx=%#x rx=%#x header=%#x payload=%#x uncertain=%u\\n",
\t\t\tret, v->adc_state.tx_mode, v->adc_state.rx_mode,
\t\t\tv->adc_state.rx_header, v->adc_state.rx_payload, v->adc_state.uncertain);
out:
\tmutex_unlock(&v->mutex);
\treturn ret;
}
EXPORT_SYMBOL_GPL(lya_battery_adc_read);
'''

TEMPERATURE = '''
static ssize_t battery_temperature_show(struct device *dev, struct device_attribute *attr,
\t\t\t\t\t char *buf)
{
\tstruct lya_coul_observer *o = dev_get_drvdata(dev);
\tint adc, millic, ret;

\tif (!o->adc)
\t\treturn -EOPNOTSUPP;
\tret = lya_battery_adc_read(o->adc, &adc);
\tif (ret)
\t\treturn ret;
\tret = lya_battery_ntc_millic(adc, &millic);
\tif (ret) {
\t\tdev_err_ratelimited(dev, "battery NTC raw ADC %d outside physical curve\\n", adc);
\t\treturn ret;
\t}
\t/* Raw battery NTC only: no current compensation or fallback temperature. */
\treturn sysfs_emit(buf, "adc_raw=%d ntc_millic=%d\\n", adc, millic);
}
static DEVICE_ATTR_RO(battery_temperature);
'''


def prepare_adc_transport(overlays):
    """Keep the request lock and unresolved-reply latch with the IPC owner."""
    header = FILES/'lya-battery-adc-core.h'
    overlays['drivers/soc/hisilicon/'+header.name] = header.read_bytes()
    name = 'drivers/soc/hisilicon/lya-usb-voltage.c'
    text = overlays[name].decode()
    if '#include "lya-battery-adc-core.h"' not in text:
        text = replace_once(text, '#include "lya-usb-voltage.h"\n',
                            '#include "lya-usb-voltage.h"\n#include "lya-battery-adc-core.h"\n')
    if '\tstruct lya_adc_state adc_state;\n' not in text:
        text = replace_once(text, '\tbool cfc_failed;\n',
                            '\tbool cfc_failed;\n\tstruct lya_adc_state adc_state;\n')
    overlays[name] = text.encode()
    return header


def prepare_board_ntc(overlays):
    header = prepare_adc_transport(overlays)
    name = 'drivers/soc/hisilicon/lya-usb-voltage.c'
    provider = '''
int lya_board_ntc_adc_read(struct lya_usb_voltage *v, unsigned int channel,
                          int *sample)
{
\tbool was_uncertain;
\tint ret;

\tif (!v || !sample || !lya_adc_board_ntc_channel(channel))
\t\treturn -EINVAL;
\tmutex_lock(&v->mutex);
\twas_uncertain = v->adc_state.uncertain;
\tret = lya_adc_transaction(&v->io, &v->adc_state, channel, sample);
\tif (ret && !was_uncertain && v->adc_state.uncertain)
\t\tdev_err_ratelimited(v->dev,
\t\t\t"board NTC channel %u unresolved: %d tx=%#x rx=%#x header=%#x payload=%#x\\n",
\t\t\tchannel, ret, v->adc_state.tx_mode, v->adc_state.rx_mode,
\t\t\tv->adc_state.rx_header, v->adc_state.rx_payload);
\tmutex_unlock(&v->mutex);
\treturn ret;
}
EXPORT_SYMBOL_GPL(lya_board_ntc_adc_read);
'''
    overlays[name] = replace_once(overlays[name].decode(),
        'static int lya_voltage_probe(struct platform_device *pdev)',
        provider+'\nstatic int lya_voltage_probe(struct platform_device *pdev)').encode()
    for name in ('drivers/soc/hisilicon/lya-usb-voltage.h',
                 'include/linux/soc/hisilicon/lya-usb-voltage.h'):
        overlays[name] = replace_once(overlays[name].decode(), '\n#endif',
            '\nint lya_board_ntc_adc_read(struct lya_usb_voltage *v, unsigned int channel,\n'
            '                          int *sample);\n\n#endif').encode()
    return [Path(__file__).resolve(), header]


def prepare(overlays):
    inputs = [Path(__file__).resolve(), ROOT/'scripts/ack_rmi_hwlock.py',
              prepare_adc_transport(overlays)]
    header = FILES/'lya-battery-ntc.h'
    overlays['drivers/soc/hisilicon/'+header.name] = header.read_bytes()
    inputs.append(header)
    name = 'drivers/soc/hisilicon/lya-usb-voltage.c'
    text = overlays[name].decode()
    text = replace_once(text, '\tbool cfc_failed;\n',
                        '\tbool cfc_failed;\n\tbool adc_enabled;\n')
    text = replace_once(text, 'static int lya_voltage_probe(struct platform_device *pdev)',
                        PROVIDER+'\nstatic int lya_voltage_probe(struct platform_device *pdev)')
    text = replace_once(text, '\tv->dev = dev;\n', '\tv->dev = dev;\n\tv->adc_enabled = of_property_read_bool(dev->of_node, "huawei,enable-battery-adc");\n')
    overlays[name] = text.encode()
    for name in ('drivers/soc/hisilicon/lya-usb-voltage.h',
                 'include/linux/soc/hisilicon/lya-usb-voltage.h'):
        overlays[name] = replace_once(overlays[name].decode(), '\n#endif', PROVIDER_API+'\n#endif').encode()
    name = 'drivers/soc/hisilicon/lya-coul-observe.c'
    text = replace_once(overlays[name].decode(), '#include "lya-coul-v700.h"\n',
                        '#include "lya-coul-v700.h"\n#include "lya-battery-ntc.h"\n#include <linux/soc/hisilicon/lya-usb-voltage.h>\n')
    text = replace_once(text, '\tstruct spmi_device *pmic;\n', '\tstruct spmi_device *pmic;\n\tstruct lya_usb_voltage *adc;\n')
    text = replace_once(text, 'static DEVICE_ATTR_RO(sample);\n',
                        'static DEVICE_ATTR_RO(sample);\n'+TEMPERATURE)
    text = replace_once(text, '&dev_attr_sample.attr, NULL }',
                        '&dev_attr_sample.attr, &dev_attr_battery_temperature.attr, NULL }')
    text = replace_once(text, '\tdev_set_drvdata(dev, o);\n', '''\tif (of_property_read_bool(dev->of_node, "huawei,battery-temperature")) {
\t\to->adc = devm_lya_battery_adc_get(dev);
\t\tif (IS_ERR(o->adc))
\t\t\treturn PTR_ERR(o->adc);
\t}
\tdev_set_drvdata(dev, o);
''')
    text = replace_once(text, 'SOC, battery temperature and charging status not implemented',
                        'optional IPC battery NTC; SOC and charging status not implemented')
    overlays[name] = text.encode()
    name = 'arch/arm64/boot/dts/hisilicon/kirin980-lya-coul.dtsi'
    text = replace_once(overlays[name].decode(), '\t\thuawei,observe-coul;\n',
                        '\t\thuawei,observe-coul;\n\t\thuawei,battery-temperature;\n\t\thisilicon,battery-adc = <&usb_voltage>;\n')
    overlays[name] = (text+'\n&usb_voltage { huawei,enable-battery-adc; };\n').encode()
    return inputs


def verify_tree(nodes):
    """Validate/remove only the two explicit ADC opt-ins and supplier link."""
    result = {name: dict(props) for name,props in nodes.items()}
    owners = [name for name,props in nodes.items()
              if props.get('compatible') == b'hisilicon,kirin980-usb-voltage\0']
    assert len(owners) == 1
    owner = owners[0]
    phandle = struct.unpack('>I', result['/coul-observer'].pop('hisilicon,battery-adc'))[0]
    assert phandle == struct.unpack('>I', nodes[owner]['phandle'])[0]
    assert result[owner].pop('huawei,enable-battery-adc') == b''
    assert result['/coul-observer'].pop('huawei,battery-temperature') == b''
    return result
