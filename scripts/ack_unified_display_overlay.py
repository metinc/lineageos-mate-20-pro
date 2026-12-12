#!/usr/bin/env python3
"""Stage maintained display and PM sources in the locked unified build tree."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil

from ack_rmi_hwlock import replace_once
from ack_rmi_touch import prepare_i2c_touch_bus, prepare_irq_handling, prepare_read_retry

ROOT = Path(__file__).resolve().parents[1]
KERNEL = ROOT / 'work/kernel-ack-6.18/keymint-kernel'
DISPLAY = ROOT / 'device/huawei/lya/ack/display'
HI1105 = 'drivers/lya-hi1103/hi1105/'
WIFI_LOG_DEFAULTS = (
    ('platform/oal/pcie/pcie_host.c', 'g_hipcie_loglevel', 'PCI_LOG_INFO', 'PCI_LOG_WARN'),
    ('platform/oal/oal_dft.c', 'g_hi11xx_loglevel', 'HI11XX_LOG_INFO', 'HI11XX_LOG_WARN'),
    ('platform/inc/oal/oal_util.h', 'HI11XX_LOG_MODULE_NAME_VAR', 'HI11XX_LOG_INFO', 'HI11XX_LOG_WARN'),
    ('bfgx/bfgx_user_ctrl.c', 'g_hi110x_loglevel', 'PLAT_LOG_INFO', 'PLAT_LOG_WARNING'),
)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def sources(bus_drain=False):
    files = {'drivers/gpu/drm/sysfb/lya-boot-display.c': DISPLAY / 'lya-dss-display.c',
             'drivers/gpu/drm/sysfb/lya-boot-display-core.h': DISPLAY / 'lya-boot-display-core.h'}
    for name in ('dma', 'hold', 'kms-direct', 'vblank', 'observe', 'commit-tail', 'panel', 'retain', 'pm'):
        name = 'lya-dss-' + name + '.inc'
        files['drivers/gpu/drm/sysfb/' + name] = DISPLAY / name
    for name in ('direct', 'fence', 'irq', 'resv', 'submit', 'lpae-map'):
        name = 'lya-dss-' + name + '.c'
        files['drivers/soc/hisilicon/' + name] = DISPLAY / name
    for name in ('direct', 'fence', 'irq', 'resv', 'submit', 'lpae', 'format'):
        name = 'lya-dss-' + name + '.h'
        files['drivers/soc/hisilicon/' + name] = DISPLAY / name
    for name in ('direct', 'fence', 'irq', 'resv', 'format', 'frame-observe',
                 'ldi-window', 'vactive-token', 'porch-window'):
        name = 'lya-dss-' + name + '.h'
        files['include/linux/' + name] = DISPLAY / name
    for name in ('lya-boe-scanout.h', 'lya-dsi-command.h', 'lya-boe-r66451-commands.h', 'lya-panel-brightness.h', 'lya-dsi-ulps.h', 'lya-boe-dsc.h', 'lya-boe-dphy-profile.h', 'lya-boe-dphy.h', 'lya-boe-dsi-host.h', 'lya-boe-ldi.h', 'lya-boe-dpp-dbuf.h', 'lya-boe-lp-policy.h', 'lya-boe-post-color.h', 'lya-boe-post-scf.h', 'lya-boe-color-lut.h', 'lya-boe-hiace.h', 'lya-boe-mctl.h', 'lya-boe-ovl.h', 'lya-boe-dfc.h', 'lya-boe-rdma.h', 'lya-boe-mif.h', 'lya-boe-aif.h', 'lya-boe-channel.h'):
        files['drivers/gpu/drm/sysfb/' + name] = DISPLAY / name
    for name in ('lya-panel-power.c', 'lya-panel-power.h', 'lya-panel-power-core.h', 'lya-panel-gpio-clocks.c'):
        files['drivers/gpu/drm/sysfb/' + name] = DISPLAY / name
    files['drivers/gpu/drm/sysfb/lya-boe-r66451-hbm.h'] = DISPLAY / 'lya-boe-r66451-hbm.h'
    files['include/linux/lya-fingerprint-hbm.h'] = DISPLAY.parent / 'fingerprint/lya-fingerprint-hbm.h'
    files['drivers/soc/hisilicon/lya-vivobus-dvfs-core.h'] = ROOT / 'device/huawei/lya/ack/usb/lya-vivobus-dvfs-core.h'
    files['drivers/soc/hisilicon/lya-vivobus-dvfs-owner.inc'] = DISPLAY / 'lya-vivobus-dvfs-owner.inc'
    files['include/linux/lya-vivobus-dvfs.h'] = DISPLAY / 'lya-vivobus-dvfs.h'
    files['drivers/soc/hisilicon/lya-usb-gates.h'] = ROOT / 'device/huawei/lya/ack/usb/lya-usb-gates.h'
    files['include/linux/soc/hisilicon/lya-usb-gates.h'] = ROOT / 'device/huawei/lya/ack/usb/lya-usb-gates.h'
    files['drivers/soc/hisilicon/lya-usb-gates.c'] = ROOT / 'device/huawei/lya/ack/usb/lya-usb-gates.c'
    files['drivers/soc/hisilicon/lya-usb-gates-core.h'] = ROOT / 'device/huawei/lya/ack/usb/lya-usb-gates-core.h'
    files['drivers/soc/hisilicon/lya-modem-mailbox-owner.inc'] = ROOT / 'device/huawei/lya/ack/usb/lya-modem-mailbox-owner.inc'
    files['drivers/soc/hisilicon/lya-boe-pctrl.h'] = DISPLAY / 'lya-boe-pctrl.h'
    files['drivers/soc/hisilicon/lya-dsi0-pctrl-owner.inc'] = ROOT / 'device/huawei/lya/ack/usb/lya-dsi0-pctrl-owner.inc'
    files['drivers/soc/hisilicon/lya-dsi0-clocks-owner.inc'] = ROOT / 'device/huawei/lya/ack/usb/lya-dsi0-clocks-owner.inc'
    files['drivers/soc/hisilicon/lya-dsi-resources-core.h'] = DISPLAY / 'lya-dsi-resources-core.h'
    files['include/linux/lya-dsi0-resources.h'] = DISPLAY / 'lya-dsi0-resources.h'
    for name in ('lya-dss-clocks.inc', 'lya-dss-power.c', 'lya-dss-power.h', 'lya-dss-power-chain.h', 'lya-dss-power-vote.h'):
        files['drivers/gpu/drm/sysfb/' + name] = DISPLAY / name
    files['arch/arm64/boot/dts/hisilicon/kirin980-lya-dss-power.dtsi'] = DISPLAY / 'kirin980-lya-dss-power.dtsi'
    if bus_drain:
        files['arch/arm64/boot/dts/hisilicon/kirin980-lya-panel-power.dtsi'] = DISPLAY / 'kirin980-lya-panel-power.dtsi'
    for name in ('lya-usb2-glue.c', 'lya-usb2-phy.c', 'lya-usb2-phy-core.h', 'lya-usb2-phy.h', 'lya-usb2-bc12.h', 'lya-usb2-source.inc'):
        files['drivers/phy/hisilicon/' + name] = ROOT / 'device/huawei/lya/ack/usb' / name
    for name in ('lya-ufs-platform.c', 'lya-ufs-pm.inc'):
        files['drivers/ufs/host/' + name] = ROOT / 'device/huawei/lya/ack/ufs' / name
    for name in ('lya-pcie-host.c', 'lya-pcie-root-state.h'):
        files['drivers/lya-hi1103/' + name] = ROOT / 'device/huawei/lya/ack/wifi' / name
    files['drivers/rtc/rtc-lya.c'] = ROOT / 'device/huawei/lya/ack/rtc/rtc-lya.c'
    files['drivers/lya-hi1103/hi1105/bfgx/lya-gnss-rtc.inc'] = DISPLAY.parent / 'gnss/lya-gnss-rtc.inc'
    files['drivers/input/misc/lya-pmic-powerkey.c'] = ROOT / 'device/huawei/lya/ack/input/lya-pmic-powerkey.c'
    files['arch/arm64/boot/dts/hisilicon/kirin980-lya-volume-keys.dtsi'] = (
        ROOT / 'device/huawei/lya/ack/input/kirin980-lya-volume-keys.dtsi')
    files['include/linux/lya-pmic-vbus.h'] = ROOT / 'device/huawei/lya/ack/input/lya-pmic-vbus.h'
    files['include/linux/lya-ldi-clock-core.h'] = DISPLAY / 'lya-ldi-clock-core.h'
    files['drivers/soc/hisilicon/lya-dss-bus-drain.h'] = DISPLAY / 'lya-dss-bus-drain.h'
    files['drivers/soc/hisilicon/lya-dss-bus-owner.inc'] = DISPLAY / 'lya-dss-bus-owner.inc'
    files['include/linux/lya-dss-bus-drain-api.h'] = DISPLAY / 'lya-dss-bus-drain-api.h'
    files['include/linux/lya-gpu-diag-gate.h'] = ROOT / 'device/huawei/lya/ack/gpu/lya-gpu-diag-gate.h'
    if bus_drain:
        files['arch/arm64/boot/dts/hisilicon/kirin980-lya-dss-bus-drain.dtsi'] = DISPLAY / 'kirin980-lya-dss-bus-drain.dtsi'
    return files


def stage_bfgx_rtc(data, kernel):
    source = HI1105 + 'bfgx/bfgx_user_ctrl.c'
    text = (kernel / source).read_bytes().decode('latin1')
    start = '#ifdef CONFIG_HISI_PMU_RTC_READCOUNT\nSTATIC ssize_t show_hisi_gnss_ext_rtc_count'
    end = 'STATIC struct kobj_attribute g_plat_exception_info'
    before, rtc = text.split(start)
    _, after = rtc.split(end, 1)
    text = before + '#include "lya-gnss-rtc.inc"\n' + end + after
    text = replace_once(text,
        '#ifdef CONFIG_HISI_PMU_RTC_READCOUNT\n'
        'extern unsigned long hisi_pmu_rtc_readcount(void);\n'
        '#elif defined(CONFIG_PMU_RTC_READCOUNT)\n'
        'extern unsigned long pmu_rtc_readcount(void);\n'
        '#endif\n', '')
    config = '#if defined(CONFIG_HISI_PMU_RTC_READCOUNT) || defined(CONFIG_PMU_RTC_READCOUNT)\n'
    text = replace_once(text, config +
        'STATIC struct kobj_attribute g_hisi_gnss_ext_rtc =\n'
        '    __ATTR(gnss_ext_rtc, 0444, (void *)show_hisi_gnss_ext_rtc_count, NULL);\n'
        '#endif\n', '')
    text = replace_once(text, config + '    &g_hisi_gnss_ext_rtc.attr,\n',
                        '#if IS_BUILTIN(CONFIG_SPMI)\n    &g_hisi_gnss_ext_rtc.attr,\n')
    data[source] = text.encode('latin1')


def stage_wifi_quiet_logs(data, kernel):
    for relative, variable, initial, warnings in WIFI_LOG_DEFAULTS:
        path = HI1105 + relative
        content = data[path] if path in data else (kernel / path).read_bytes()
        before = f'int32_t {variable} = {initial};'.encode()
        after = f'int32_t {variable} = {warnings};'.encode()
        data[path] = replace_once(content, before, after)


OWNER_PATHS = ('drivers/soc/hisilicon/lya-usb-voltage.c',
               'drivers/soc/hisilicon/lya-usb-voltage.h',
               'include/linux/soc/hisilicon/lya-usb-voltage.h')


def stage_poweroff(data, kernel, inputs):
    name = 'drivers/power/reset/lya-restart.c'
    text = (kernel / name).read_text()
    changes = {
        '#include <linux/io.h>\n': '#include <linux/io.h>\n#include <linux/gpio/consumer.h>\n#include <linux/slab.h>\n',
        'static int lya_restart(struct sys_off_data *data)':
            '#include "lya-poweroff.inc"\n\nstatic int lya_restart(struct sys_off_data *data)',
        '\t\treason = 0x01;\n': '\t\treason = 0x01;\n\telse if (data->cmd && !strcmp(data->cmd, "chargereboot"))\n'
                                '\t\treason = 0x06;\n',
        '\tret = lya_pmic_call(LYA_PMIC_READ, 0);\n'
        '\tif (ret < 0 || ret > 0xff)\n\t\tgoto failed;\n'
        '\tret = lya_pmic_call(LYA_PMIC_WRITE, reason);\n'
        '\tif (ret)\n\t\tgoto failed;\n'
        '\tret = lya_pmic_call(LYA_PMIC_READ, 0);\n'
        '\tif (ret != reason)\n\t\tgoto failed;\n':
            '\tret = lya_set_reboot_reason(reason);\n\tif (ret)\n\t\tgoto failed;\n',
        '\tctrl = devm_platform_ioremap_resource(pdev, 0);\n':
            '\tif (of_device_is_compatible(pdev->dev.of_node, "huawei,lya-poweroff"))\n'
            '\t\treturn lya_poweroff_probe(pdev);\n\tctrl = devm_platform_ioremap_resource(pdev, 0);\n',
        '\t{ .compatible = "huawei,lya-restart" },\n':
            '\t{ .compatible = "huawei,lya-restart" },\n\t{ .compatible = "huawei,lya-poweroff" },\n',
    }
    for before, after in changes.items():
        text = replace_once(text, before, after)
    data[name] = text.encode()
    path = DISPLAY.parent / 'battery/lya-poweroff.inc'
    data['drivers/power/reset/' + path.name] = path.read_bytes()
    inputs[str(path.relative_to(ROOT))] = digest(data['drivers/power/reset/' + path.name])


def extend_modem_mailbox_owner(data):
    """Add modem channels while preserving generated voltage-owner clients."""
    name = OWNER_PATHS[0]
    text = data[name].decode()
    if '#include "lya-modem-mailbox-owner.inc"' in text:
        return
    changes = {
        '#include <linux/io.h>\n': '#include <linux/io.h>\n#include <linux/iopoll.h>\n',
        'static int lya_voltage_probe(': '#include "lya-modem-mailbox-owner.inc"\n\nstatic int lya_voltage_probe(',
    }
    for before, after in changes.items():
        if text.count(before) != 1:
            raise SystemExit('Unexpected modem mailbox owner anchor: ' + before)
        text = text.replace(before, after)
    data[name] = text.encode()
    source = (ROOT / 'device/huawei/lya/ack/usb/lya-usb-voltage.h').read_text()
    api = source[source.index('enum lya_modem_mailbox_route'):source.index('\n#endif')]
    for name in OWNER_PATHS[1:]:
        text = data[name].decode()
        if text.count('\n#endif') != 1:
            raise SystemExit('Unexpected mailbox API header: ' + name)
        data[name] = text.replace('\n#endif', '\n#include <linux/types.h>\n\n' + api + '\n#endif').encode()


def extend_owner(data):
    """Preserve generated CPU/GPU/ADC clients of the single PMCTRL owner."""
    name = OWNER_PATHS[0]
    text = data[name].decode()
    changes = {
        '#include "lya-usb-voltage.h"\n': '#include "lya-usb-voltage.h"\n#include "lya-dss-bus-drain.h"\n',
        '\tbool ldi_failed;\n': '\tbool ldi_failed;\n\tbool dss_bus_failed;\n\tunsigned int dss_bus_drains;\n',
        'EXPORT_SYMBOL_GPL(lya_ldi_voltage_health);\n': 'EXPORT_SYMBOL_GPL(lya_ldi_voltage_health);\n\n#include "lya-dss-bus-owner.inc"\n',
    }
    for before, after in changes.items():
        if text.count(before) != 1 or after in text:
            raise SystemExit('Unexpected shared PMCTRL owner anchor: ' + before)
        text = text.replace(before, after)
    text = text.replace('#include "lya-usb-voltage.h"\n', '#include "lya-usb-voltage.h"\n#include "lya-vivobus-dvfs-core.h"\n')
    text = text.replace('\tbool ldi_failed;\n', '\tbool ldi_failed;\n\tstruct lya_vivobus_dvfs_state vivobus_dvfs;\n')
    text += '\n#include "lya-vivobus-dvfs-owner.inc"\n'
    data[name] = text.encode()
    for name in OWNER_PATHS[1:]:
        text = data[name].decode()
        if text.count('\n#endif') != 1:
            raise SystemExit('Unexpected PMCTRL public header: ' + name)
        data[name] = text.replace('\n#endif', '\n#include <linux/lya-dss-bus-drain-api.h>\n\n#endif').encode()


def preserve_diagnostic_gate(data):
    name = 'drivers/soc/hisilicon/lya-dss-irq.c'
    text = data[name].decode()
    before = '#include <linux/device.h>'
    anchor = '\t    !of_property_read_bool(dev->of_node, "huawei,experimental-dss-irq"))\n\t\treturn -ENODEV;'
    if text.count(before) != 1 or text.count(anchor) != 1 or 'lya_gpu_diag_probe_allowed' in text:
        raise SystemExit('Unexpected DSS diagnostic gate anchors')
    text = text.replace(before, before + '\n#include <linux/lya-gpu-diag-gate.h>')
    text = text.replace(anchor, anchor + '\n\tif (!lya_gpu_diag_probe_allowed(dev))\n\t\treturn -EPROBE_DEFER;')
    data[name] = text.encode()


def stage(backup, kernel=KERNEL, bus_drain=False, panel_sleep=False, panel_ulps=False, panel_power=False, usb_system_pm=False, usb_bc12_diagnostic=False, usb_source_managed=False, ufs_system_pm=False, rtc_wake=False, power_key=False, boe_dsc=False, boe_dphy=False, boe_dsi_host=False, boe_ldi=False, vivobus_dvfs=False, dss_power=False, dsi_resources=False, dsi_pctrl=False, dss_clocks=False, dpp_dbuf=False, lp_policy=False, post_color=False, post_scf=False, color_lut=False, hiace=False, mctl_route=False, ovl=False, dfc=False, rdma=False, mif=False, aif=False, channel_reset=False, porch_window=False, stopped_handoff=False, latch_present=False, fhd_scanout=False):
    if panel_sleep and not bus_drain:
        raise SystemExit("Panel sleep requires NoC drain")
    if panel_ulps and not panel_sleep:
        raise SystemExit("Panel ULPS requires panel sleep")
    if panel_power and not panel_ulps:
        raise SystemExit("Panel power requires checked ULPS")
    if power_key and not panel_power:
        raise SystemExit("Power key requires the native GPIO22 provider")
    if boe_dsc and not panel_power:
        raise SystemExit("Native BOE DSC requires native panel power and checked ULPS")
    if ufs_system_pm and not usb_system_pm:
        raise SystemExit("UFS PM trials require the bounded USB PM profile")
    if latch_present and not stopped_handoff:
        raise SystemExit('Latched present requires stopped-frame handoff')
    if porch_window and stopped_handoff:
        raise SystemExit('Select one programming-window experiment')
    if (porch_window or stopped_handoff) and not (bus_drain and channel_reset and dss_clocks and boe_ldi):
        raise SystemExit('Programming window requires the native pipeline and clocks')
    if channel_reset and not aif:
        raise SystemExit('D2 channel reset requires native AIF/MIF/RDMA/DFC')
    if aif and not mif:
        raise SystemExit('native AIF routing requires native MIF')
    if mif and not rdma:
        raise SystemExit("MIF requires native RDMA")
    if rdma and not dfc:
        raise SystemExit("RDMA requires native DFC")
    if dfc and not mctl_route:
        raise SystemExit("DFC requires native MCTL routing")
    if ovl and not mctl_route:
        raise SystemExit("OVL requires native MCTL routing")
    if mctl_route and not dpp_dbuf:
        raise SystemExit("MCTL route requires native DPP/DBUF pipeline")
    if hiace and not dpp_dbuf:
        raise SystemExit("HIACE requires native DPP/DBUF pipeline")
    if color_lut and not dpp_dbuf:
        raise SystemExit("Color LUT requires native DPP/DBUF pipeline")
    if fhd_scanout and not (channel_reset and post_scf and ovl and bus_drain):
        raise SystemExit('FHD scanout requires native D2, OVL, post-scaler and drained retirement')
    if post_scf and not dpp_dbuf:
        raise SystemExit("Post-scaler requires native DPP/DBUF pipeline")
    if post_color and not dpp_dbuf:
        raise SystemExit("CSC/dither requires native DPP/DBUF pipeline")
    if lp_policy and not dpp_dbuf:
        raise SystemExit("LP policy requires native DPP/DBUF pipeline")
    if dpp_dbuf and (not dss_clocks or not boe_ldi or not dsi_resources):
        raise SystemExit("DPP/DBUF requires DSS clocks, native LDI and DSI resources")
    if dss_clocks and not dss_power:
        raise SystemExit("DSS clocks require native power")
    if dsi_pctrl and not dsi_resources:
        raise SystemExit("PCTRL initialization requires DSI resources")
    if dsi_resources and (not dss_power or not boe_dsi_host):
        raise SystemExit('DSI resources require native power and host initialization')
    if boe_ldi and not boe_dsi_host:
        raise SystemExit("Native BOE LDI requires native DSI host")
    if boe_dsi_host and not boe_dphy:
        raise SystemExit("Native BOE DSI host requires native DPHY")
    if boe_dphy and not boe_dsc:
        raise SystemExit("Native BOE DPHY requires native DSC and panel power")
    if backup.exists():
        raise SystemExit('Display overlay backup already exists')
    files = sources(bus_drain)
    data = {name: source.read_bytes() for name, source in files.items()}
    inputs = {str(files[name].relative_to(ROOT)): digest(content)
              for name, content in data.items()}
    stage_bfgx_rtc(data, kernel)
    wifi_quiet_logs = os.environ.get('LYA_QUIET_BOOT') == '1'
    if wifi_quiet_logs:
        stage_wifi_quiet_logs(data, kernel)
    inputs['scripts/ack_unified_display_overlay.py'] = digest(Path(__file__).read_bytes())
    if fhd_scanout:
        name = 'drivers/gpu/drm/sysfb/lya-boe-scanout.h'
        data[name] = b'#define LYA_BOE_FHD_SCANOUT 1\n' + data[name]
    name = 'drivers/input/rmi4/rmi_driver.c'
    data[name] = prepare_irq_handling((kernel / name).read_text()).encode()
    name = 'drivers/input/rmi4/rmi_i2c.c'
    data[name] = prepare_read_retry((kernel / name).read_text()).encode()
    name = 'scripts/ack_rmi_touch.py'
    inputs[name] = digest((ROOT / name).read_bytes())
    from ack_usb_rebind_overlay import transform as usb_rebind_transform
    name = 'drivers/usb/gadget/udc/core.c'
    data[name] = usb_rebind_transform((kernel / name).read_text()).encode()
    name = 'drivers/usb/gadget/udc/udc-rebind-suspend.inc'
    source = ROOT / 'device/huawei/lya/ack/usb/udc-rebind-suspend.inc'
    data[name] = source.read_bytes()
    inputs[str(source.relative_to(ROOT))] = digest(data[name])
    name = 'scripts/ack_usb_rebind_overlay.py'
    inputs[name] = digest((ROOT / name).read_bytes())
    # The native-to-Android handoff deletes its gadget before Android creates
    # android0. Device unregistration can sleep and must run outside opts_lock.
    name = 'drivers/usb/gadget/android_configfs_uevent.c'
    uevent = (kernel / name).read_text()
    teardown = """\tspin_lock_irqsave(&opts_lock, flags);
\tif (opts->device_id >= 0)
\t\tida_free(&android_ida, opts->device_id);

\tandroid_opts = NULL;
\tida_destroy(&opts->function_ida);
\tdevice_destroy(dev->class, dev->devt);
\tspin_unlock_irqrestore(&opts_lock, flags);"""
    if uevent.count(teardown) != 1:
        raise SystemExit('Unexpected ACK Android USB gadget teardown')
    data[name] = uevent.replace(teardown, """\tdevice_unregister(dev);

\tspin_lock_irqsave(&opts_lock, flags);
\tif (android_opts == opts)
\t\tandroid_opts = NULL;
\tspin_unlock_irqrestore(&opts_lock, flags);
\tida_destroy(&opts->function_ida);
\tif (opts->device_id >= 0)
\t\tida_free(&android_ida, opts->device_id);""").encode()
    from ack_boe_color_profile import header
    profile_data, profile_inputs = header()
    data['drivers/gpu/drm/sysfb/lya-boe-color-profile.h'] = profile_data
    inputs.update(profile_inputs)
    for name in OWNER_PATHS:
        data[name] = (kernel / name).read_bytes()
    extend_modem_mailbox_owner(data)
    extend_owner(data)
    preserve_diagnostic_gate(data)
    if bus_drain or usb_system_pm or rtc_wake:
        name = 'arch/arm64/boot/dts/hisilicon/kirin980-lya-ufs-native.dts'
        data[name] = (kernel / name).read_bytes()
    if bus_drain:
        data[name] += b'\n/include/ "kirin980-lya-dss-bus-drain.dtsi"\n'
    if panel_sleep:
        data[name] += b'\n&{/boot-display@e8650000} { huawei,experimental-boe-sleep; };\n'
    if panel_ulps:
        data[name] += b'\n&{/boot-display@e8650000} { huawei,experimental-boe-ulps; };\n'
    if boe_dsc:
        data[name] += b'\n&{/boot-display@e8650000} { huawei,native-boe-dsc; };\n'
    if boe_dphy:
        data[name] += b'\n&{/boot-display@e8650000} { huawei,native-boe-dphy; };\n'
    if boe_dsi_host:
        data[name] += b'\n&{/boot-display@e8650000} { huawei,native-boe-dsi-host; };\n'
    if boe_ldi:
        data[name] += b'\n&{/boot-display@e8650000} { huawei,native-boe-ldi; };\n'
    if latch_present:
        data[name] += b'\n&{/boot-display@e8650000} { huawei,latched-present-event; };\n'
    if stopped_handoff:
        data[name] += b'\n&{/boot-display@e8650000} { huawei,stopped-frame-handoff; };\n'
    if porch_window:
        data[name] += b'\n&{/boot-display@e8650000} { huawei,porch-program-window; };\n'
    if channel_reset:
        data[name] += b'\n&{/boot-display@e8650000} { huawei,native-channel-reset; };\n'
    if aif:
        data[name] += b'\n&{/boot-display@e8650000} { huawei,native-aif; };\n'
    if mif:
        data[name] += b'\n&{/boot-display@e8650000} { huawei,native-mif; };\n'
    if rdma:
        data[name] += b'\n&{/boot-display@e8650000} { huawei,native-rdma; };\n'
    if dfc:
        data[name] += b'\n&{/boot-display@e8650000} { huawei,native-dfc; };\n'
    if ovl:
        data[name] += b'\n&{/boot-display@e8650000} { huawei,native-ovl; };\n'
    if mctl_route:
        data[name] += b'\n&{/boot-display@e8650000} { huawei,native-mctl-route; };\n'
    if hiace:
        data[name] += b'\n&{/boot-display@e8650000} { huawei,native-hiace; };\n'
    if color_lut:
        data[name] += b'\n&{/boot-display@e8650000} { huawei,native-color-lut; };\n'
    if post_scf:
        data[name] += b'\n&{/boot-display@e8650000} { huawei,native-post-scf; };\n'
    if post_color:
        data[name] += b'\n&{/boot-display@e8650000} { huawei,native-post-color; };\n'
    if lp_policy:
        data[name] += b'\n&{/boot-display@e8650000} { huawei,native-dss-lp-policy; };\n'
    if dpp_dbuf:
        data[name] += b'\n&{/boot-display@e8650000} { huawei,native-dpp-dbuf; };\n'
    if dsi_resources:
        data[name] += b'\n&usb_clocks { hisilicon,enable-dsi0-resources; };\n&{/boot-display@e8650000} { huawei,native-dsi0-resources; };\n'
    if dsi_pctrl:
        data[name] += b'\n&usb_clocks { hisilicon,enable-dsi0-pctrl; };\n&{/boot-display@e8650000} { huawei,native-dsi0-pctrl; };\n'
    if dss_power:
        if not panel_sleep:
            raise SystemExit('DSS power trial requires panel sleep')
        data[name] += b'\n/include/ "kirin980-lya-dss-power.dtsi"\n'
    if dss_clocks:
        data[name] += b'\n&lya_dss_power { huawei,native-dss-clocks; clocks = <&usb_clocks 5>, <&usb_clocks 9>; clock-names = "ppll0", "ppll2"; };\n'
    if vivobus_dvfs:
        if not panel_sleep:
            raise SystemExit('VIVOBUS pin trial requires panel sleep')
        data[name] += b'\n&{/boot-display@e8650000} { huawei,pin-vivobus-dvfs; };\n'
    if usb_source_managed and not power_key:
        raise ValueError('Live source management requires the PMIC IRQ owner')
    if usb_source_managed and usb_bc12_diagnostic:
        raise ValueError('Live and boot-only BC1.2 modes are mutually exclusive')
    if usb_source_managed:
        data[name] += b'\n&{/usb2-dwc3} { hisilicon,bc12-source-managed; hisilicon,coul = <&{/coul-observer}>; hisilicon,vbus-events = <&{/pmic-powerkey}>; };\n&{/usb2-dwc3/dwc3@ff100000} { huawei,rebind-after-suspend; };\n&{/battery-power} { huawei,bc12-source-managed; hisilicon,vbus-events = <&{/pmic-powerkey}>; };\n'
        configfs = 'drivers/usb/gadget/configfs.c'
        text = (kernel / configfs).read_text()
        data[configfs] = replace_once(text, '\t\tgi->composite.gadget_driver.udc_name = name;\n',
            '\t\tgi->composite.gadget_driver.udc_name = name;\n'
            '\t\t/* A charger or unplugged boot has no DWC3 child yet. */\n'
            '\t\tgi->composite.gadget_driver.match_existing_only =\n'
            '\t\t\tstrcmp(name, "ff100000.dwc3") != 0;\n').encode()
    if usb_bc12_diagnostic:
        data[name] += b'\n&{/usb2-dwc3} { hisilicon,initial-bc12-diagnostic; hisilicon,coul = <&{/coul-observer}>; };\n'
    if usb_system_pm:
        data[name] += b'\n&{/usb2-dwc3} { hisilicon,system-sleep-cold-reentry; };\n'
    if ufs_system_pm:
        data[name] += b'\n&{/ufs@ff3c0000} { hisilicon,system-sleep-hibern8; };\n'
    if rtc_wake:
        data[name] += b'''\n/ {
    rtc@fff04000 {
        compatible = "huawei,lya-kirin980-rtc";
        reg = <0 0xfff04000 0 0x1000>;
        interrupt-parent = <&gic>;
        interrupts = <0 46 4>;
        wakeup-source;
    };
};\n'''
    if panel_power:
        data[name] += b'\n/include/ "kirin980-lya-panel-power.dtsi"\n'
        stage_poweroff(data, kernel, inputs)
    data[name] += b'\n/include/ "kirin980-lya-volume-keys.dtsi"\n'
    if os.environ.get('LYA_SP805_WATCHDOG') == '1':
        data[name] += b'''
/ {
    lya_watchdog_clock: watchdog-clock {
        compatible = "fixed-clock";
        #clock-cells = <0>;
        clock-frequency = <32764>;
    };

    watchdog@e8a06000 {
        compatible = "arm,sp805", "arm,primecell";
        reg = <0 0xe8a06000 0 0x1000>;
        interrupt-parent = <&gic>;
        interrupts = <0 44 4>;
        /* Firmware already supplies the watchdog and APB clocks. */
        clocks = <&lya_watchdog_clock>, <&lya_watchdog_clock>;
        clock-names = "wdog_clk", "apb_pclk";
        timeout-sec = <24>;
    };
};
'''
        watchdog = 'drivers/watchdog/sp805_wdt.c'
        anchor = '\twdt->load_val = load;\n'
        source = (kernel / watchdog).read_text()
        inputs[str((kernel / watchdog).relative_to(ROOT))] = digest(source.encode())
        data[watchdog] = replace_once(source, anchor, anchor +
            '\t/* Service the watchdog before its first-stage FIQ. */\n'
            '\twdd->max_hw_heartbeat_ms = div_u64((load + 1) * MSEC_PER_SEC, rate);\n').encode()
    if power_key:
        data[name] += b'''\n/ {
    pmic-powerkey {
        compatible = "huawei,lya-pmic-powerkey";
        hisilicon,pmic = <&{/spmi/pmic@9}>;
        interrupt-parent = <&lya_panel_gpio22>;
        interrupts = <1 8>;
        irq-gpios = <&lya_panel_gpio22 1 1>;
        wakeup-source;
    };
};\n'''
    if usb_source_managed:
        data[name] += b'\n&{/pmic-powerkey} { huawei,vbus-events; };\n'
    name = 'drivers/gpu/drm/sysfb/Makefile'
    data[name] = (kernel / name).read_bytes() + b'\nobj-$(CONFIG_DRM_LYA_BOOT_DISPLAY) += lya-panel-power.o lya-panel-gpio-clocks.o lya-dss-power.o\n'
    name = 'drivers/rtc/Makefile'
    data[name] = (kernel / name).read_bytes() + b'\nobj-$(CONFIG_RTC_CLASS) += rtc-lya.o\n'
    if power_key:
        name = 'drivers/input/misc/Makefile'
        data[name] = (kernel / name).read_bytes() + b'\nobj-$(CONFIG_HUAWEI_LYA_PMIC_POWERKEY) += lya-pmic-powerkey.o\n'
        name = 'drivers/input/misc/Kconfig'
        data[name] = (kernel / name).read_bytes() + b'''\nconfig HUAWEI_LYA_PMIC_POWERKEY
    bool "Huawei LYA native PMIC power key"
    depends on INPUT_MISC && SPMI && GPIOLIB
    select REGMAP_IRQ
    default y
'''
    from ack_speaker_overlay import apply as apply_speaker
    apply_speaker(data, kernel)
    vibrator = os.environ.get("LYA_PMIC_VIBRATOR") == "1"
    torch = os.environ.get("LYA_TORCH") == "1"
    nfc = os.environ.get("LYA_NFC") == "1"
    fingerprint_enabled = os.environ.get("LYA_FINGERPRINT") == "1"
    motion_capture = os.environ.get("LYA_MOTION_CALIBRATION")
    light_capture = os.environ.get("LYA_LIGHT_CALIBRATION")
    proximity_capture = os.environ.get("LYA_PROXIMITY_CALIBRATION")
    pressure_capture = os.environ.get("LYA_PRESSURE_CALIBRATION")
    magnetometer_capture = os.environ.get("LYA_MAGNETOMETER_CALIBRATION")
    sar_capture = os.environ.get("LYA_SAR_CALIBRATION")
    nvme_sensors = set(os.environ.get("LYA_NVME_SENSORS", "").split(','))
    motion_enabled = bool(motion_capture) or 'sensors' in nvme_sensors
    if any((light_capture, proximity_capture, pressure_capture, magnetometer_capture, sar_capture)) and not motion_capture:
        raise ValueError('Optional sensors require the LYA motion sensor hub')
    if fingerprint_enabled or motion_enabled:
        fingerprint = DISPLAY.parent / 'fingerprint'
        motion = DISPLAY.parent / 'motion'
        shared_files = [
            (fingerprint / 'lya-iomcu-boot.c', 'drivers/input/misc/'),
            (fingerprint / 'lya-iomcu-fingerprinthub.inc', 'drivers/input/misc/'),
            (fingerprint / 'lya-iomcu-mailbox.c', 'drivers/mailbox/'),
            (fingerprint / 'lya-iomcu-mailbox.h', 'include/linux/'),
            (fingerprint / 'kirin980-lya-iomcu.dtsi', 'arch/arm64/boot/dts/hisilicon/'),
            (motion / 'lya-iomcu-motion.inc', 'drivers/input/misc/'),
            (motion / 'lya-iomcu-sar.inc', 'drivers/input/misc/'),
            (motion / 'lya-motion.h', 'include/linux/'),
        ]
        dts = 'arch/arm64/boot/dts/hisilicon/kirin980-lya-ufs-native.dts'
        data[dts] += b'\n/include/ "kirin980-lya-iomcu.dtsi"\n'
        if fingerprint_enabled:
            if not panel_power:
                raise ValueError('Fingerprint needs the LYA panel GPIO clock provider')
            name = 'drivers/input/misc/Kconfig'
            data[name] = data.get(name, (kernel / name).read_bytes()) + b'''
config HUAWEI_LYA_FINGERPRINT
	bool "Huawei LYA fingerprint sensor"
	depends on INPUT_MISC && GPIOLIB && OF && SPMI
	default y
'''
            name = 'drivers/i2c/busses/i2c-designware-master.c'
            data[name] = prepare_i2c_touch_bus((kernel / name).read_text()).encode()
            shared_files.extend([
                (fingerprint / 'lya-fingerprint.c', 'drivers/input/misc/'),
                (fingerprint / 'kirin980-lya-fingerprint.dtsi', 'arch/arm64/boot/dts/hisilicon/'),
            ])
            data[dts] += b'\n/include/ "kirin980-lya-fingerprint.dtsi"\n'

        if motion_enabled:
            if 'sensors' in nvme_sensors:
                # Optional hub features use presence-only DT properties.
                calibration = {'als-offset': None, 'tof-offset': None}
                if 'pressure' in nvme_sensors:
                    calibration['airpress-offset'] = None
                if 'magnetometer' in nvme_sensors:
                    calibration['mag-offset'] = None
            else:
                from capture_lya_motion_calibration import calibration_data
                from capture_lya_light_calibration import calibration_data as optional_sensor_data

                capture = Path(motion_capture).resolve()
                calibration = calibration_data(capture)
                inputs[str(capture.relative_to(ROOT))] = digest(capture.read_bytes())
                for path, property_name, options in (
                    (light_capture, 'als-offset', {}),
                    (proximity_capture, 'tof-offset', {'proximity': True}),
                    (pressure_capture, 'airpress-offset', {'pressure': True}),
                    (magnetometer_capture, 'mag-offset', {'magnetometer': True}),
                    (sar_capture, 'sx9323-offset', {'sar': True}),
                ):
                    if not path:
                        continue
                    capture = Path(path).resolve()
                    calibration[property_name] = optional_sensor_data(capture, **options)
                    inputs[str(capture.relative_to(ROOT))] = digest(capture.read_bytes())
            data[dts] += b'''
&lya_iomcu_mailbox { wakeup-source; };

&lya_iomcu_boot {
	huawei,lsm6dsm;
	huawei,step-events;
'''
            resources = '<0 0x119bf000 0 0x1000>, <0 0xfff08000 0 0x2000>, <0 0x11904c00 0 0x1da00>'
            names = '"config", "counter", "sensor-data"'
            if sar_capture:
                resources += ', <0 0x11922600 0 0x1da00>'
                names += ', "rpc-config"'
            data[dts] += f'\treg = {resources};\n\treg-names = {names};\n'.encode()
            for name, value in calibration.items():
                prop = f'\thuawei,{name}'
                if value is not None:
                    prop += f' = [{value.hex(" ")}]'
                data[dts] += (prop + ';\n').encode()
            data[dts] += b'};\n'

        for path, target in shared_files:
            data[target + path.name] = path.read_bytes()
            inputs[str(path.relative_to(ROOT))] = digest(data[target + path.name])
        for directory, objects in (
            ('drivers/input/misc/', 'lya-iomcu-boot.o' +
             (' lya-fingerprint.o' if fingerprint_enabled else '')),
            ('drivers/mailbox/', 'lya-iomcu-mailbox.o'),
        ):
            name = directory + 'Makefile'
            data[name] = data.get(name, (kernel / name).read_bytes()) + f'\nobj-y += {objects}\n'.encode()
    camera_rails = os.environ.get('LYA_IMX600_POWER') == '1'
    i2c4 = vibrator or torch or camera_rails or nfc
    if i2c4:
        from ack_vibrator_overlay import apply as apply_vibrator
        apply_vibrator(data, kernel, inputs, vibrator=vibrator, torch=torch, camera_rails=camera_rails,
                       nfc=nfc)
    if os.environ.get('LYA_SCP_HARDWARE') == '1':
        from ack_scp_hardware import apply as apply_scp_hardware
        apply_scp_hardware(data, kernel, inputs, i2c4)
    if camera_rails:
        base = 'drivers/regulator/'
        path = DISPLAY.parent / 'camera' / 'lya-camera-iovdd.c'
        data[base + path.name] = path.read_bytes()
        inputs[str(path.relative_to(ROOT))] = digest(data[base + path.name])
        name = base + 'Makefile'
        data[name] = (kernel / name).read_bytes() + b'\nobj-y += lya-camera-iovdd.o\n'
    isp_memory = os.environ.get('LYA_HISP200_MEMORY') == '1'
    isp_clock_trial = os.environ.get('LYA_HISP200_CLOCK_TRIAL') == '1'
    isp_boot_trial = os.environ.get('LYA_HISP200_BOOT_TRIAL') == '1'
    isp_video = os.environ.get('LYA_HISP200_VIDEO') == '1'
    imx600_clock_trial = os.environ.get('LYA_IMX600_CLOCK_TRIAL') == '1'
    imx600_sensor_trial = os.environ.get('LYA_IMX600_SENSOR_TRIAL') == '1'
    if isp_boot_trial and not (isp_memory and isp_clock_trial):
        raise ValueError('The HISP200 boot trial needs the memory and clock trial options')
    if isp_video and not (isp_boot_trial and imx600_sensor_trial):
        raise ValueError('HISP200 video needs the calibrated rear sensor and ISP boot paths')
    if imx600_clock_trial and not (isp_clock_trial and dss_clocks):
        raise ValueError('The IMX600 clock trial needs the shared clock owner and HISP200 clock trial')
    if imx600_sensor_trial and not (imx600_clock_trial and camera_rails and panel_power):
        raise ValueError('The IMX600 sensor trial needs the camera rails and shared GPIO and clock owners')
    if imx600_sensor_trial:
        path = DISPLAY.parent / 'camera' / 'kirin980-lya-imx600-sequence.dtsi'
        base = 'arch/arm64/boot/dts/hisilicon/'
        data[base + path.name] = path.read_bytes()
        inputs[str(path.relative_to(ROOT))] = digest(data[base + path.name])
        data[base + 'kirin980-lya-ufs-native.dts'] += f'\n/include/ "{path.name}"\n'.encode()
    if isp_memory:
        base = 'drivers/soc/hisilicon/'
        camera = DISPLAY.parent / 'camera'
        for basename in ('lya-hisp200-memory.c', 'lya-hisp200-memory.h'):
            path = camera / basename
            data[base + basename] = path.read_bytes()
            inputs[str(path.relative_to(ROOT))] = digest(data[base + basename])
        name = base + 'Makefile'
        data[name] = data.get(name, (kernel / name).read_bytes())
        data[name] += b'\nobj-y += lya-hisp200-memory.o\n'
    if isp_clock_trial or os.environ.get('LYA_HISP200_CLOCK_AUDIT') == '1':
        if not dss_power:
            raise ValueError('The HISP200 clock audit requires the shared MEDIA1 power owner')
        name = 'drivers/gpu/drm/sysfb/Makefile'
        data[name] += b'\nCFLAGS_lya-dss-power.o += -DLYA_HISP200_CLOCK_AUDIT\n'
        if isp_clock_trial:
            data[name] += b'CFLAGS_lya-dss-power.o += -DLYA_HISP200_CLOCK_TRIAL\n'
        if imx600_clock_trial:
            path = DISPLAY.parent / 'camera' / 'lya-imx600-clocks.inc'
            target = 'drivers/gpu/drm/sysfb/' + path.name
            data[target] = path.read_bytes()
            inputs[str(path.relative_to(ROOT))] = digest(data[target])
            data[name] += b'CFLAGS_lya-dss-power.o += -DLYA_IMX600_CLOCK_TRIAL\n'
        if imx600_sensor_trial:
            path = DISPLAY.parent / 'camera' / 'lya-imx600-sequence.inc'
            target = 'drivers/gpu/drm/sysfb/' + path.name
            data[target] = path.read_bytes()
            inputs[str(path.relative_to(ROOT))] = digest(data[target])
            data[name] += b'CFLAGS_lya-dss-power.o += -DLYA_IMX600_SENSOR_TRIAL\n'
        name = 'arch/arm64/boot/dts/hisilicon/kirin980-lya-dss-power.dtsi'
        regs = '<0 0xfff35000 0 0x1000>'
        names = '"pericrg"'
        if isp_clock_trial:
            regs += ', <0 0xfff31000 0 0x1000>'
            names += ', "pmctrl"'
        if isp_boot_trial:
            data['drivers/gpu/drm/sysfb/Makefile'] += (
                b'CFLAGS_lya-dss-power.o += -DLYA_HISP200_BOOT_TRIAL '
                b'-I$(srctree)/drivers/soc/hisilicon\n')
            path = DISPLAY.parent / 'camera' / 'lya-hisp200-boot.inc'
            data['drivers/gpu/drm/sysfb/lya-hisp200-boot.inc'] = path.read_bytes()
            inputs[str(path.relative_to(ROOT))] = digest(data['drivers/gpu/drm/sysfb/lya-hisp200-boot.inc'])
            if isp_video:
                path = DISPLAY.parent / 'camera' / 'lya-hisp200-v4l2.inc'
                target = 'drivers/gpu/drm/sysfb/' + path.name
                data[target] = path.read_bytes()
                inputs[str(path.relative_to(ROOT))] = digest(data[target])
                data['drivers/gpu/drm/sysfb/Makefile'] += (
                    b'CFLAGS_lya-dss-power.o += -DLYA_HISP200_VIDEO\n')
                if os.environ.get('LYA_HISP200_RELEASE') == '1':
                    data['drivers/gpu/drm/sysfb/Makefile'] += (
                        b'CFLAGS_lya-dss-power.o += -DLYA_HISP200_RELEASE\n')
                kconfig = 'drivers/gpu/drm/sysfb/Kconfig'
                data[kconfig] = (kernel / kconfig).read_bytes() + b'''
config HUAWEI_LYA_HISP200_VIDEO
    def_bool DRM_LYA_BOOT_DISPLAY && VIDEO_DEV
    select VIDEOBUF2_VMALLOC
'''
            regs += ', <0 0xe8400000 0 0x200000>, <0 0xe87b0000 0 0x1000>'
            names += ', "isp-core", "isp-noc"'
        data[name] += f'''
&lya_dss_power {{
    reg = <0 0xfff0a000 0 0x1000>, <0 0xe87ff000 0 0x1000>, {regs};
    reg-names = "sctrl", "media1", {names};
}};
'''.encode()
    before = {}
    for name in data:
        target = kernel / name
        if target.is_symlink() or not target.parent.is_dir():
            raise SystemExit('Unexpected display target: ' + str(target))
        before[name] = target.read_bytes() if target.exists() else None
    backup.mkdir(mode=0o700, parents=True)
    manifest = {'files': {}, 'inputs': inputs, 'bus_drain': bus_drain, 'panel_sleep': panel_sleep, 'panel_ulps': panel_ulps, 'panel_power': panel_power, 'usb_system_pm': usb_system_pm, 'usb_bc12_diagnostic': usb_bc12_diagnostic, 'usb_source_managed': usb_source_managed, 'ufs_system_pm': ufs_system_pm, 'rtc_wake': rtc_wake, 'power_key': power_key, 'boe_dsc': boe_dsc, 'boe_dphy': boe_dphy, 'boe_dsi_host': boe_dsi_host, 'boe_ldi': boe_ldi, 'vivobus_dvfs': vivobus_dvfs, 'dss_power': dss_power, 'dsi_resources': dsi_resources, 'dsi_pctrl': dsi_pctrl, 'dss_clocks': dss_clocks, 'dpp_dbuf': dpp_dbuf, 'lp_policy': lp_policy, 'post_color': post_color, 'post_scf': post_scf, 'color_lut': color_lut, 'hiace': hiace, 'mctl_route': mctl_route, 'ovl': ovl, 'dfc': dfc, 'rdma': rdma, 'mif': mif, 'aif': aif, 'channel_reset': channel_reset, 'porch_window': porch_window, 'stopped_handoff': stopped_handoff, 'latch_present': latch_present, 'fhd_scanout': fhd_scanout}
    manifest['wifi_quiet_logs'] = wifi_quiet_logs
    for name, old in before.items():
        if old is not None:
            saved = backup / name
            saved.parent.mkdir(parents=True, exist_ok=True)
            saved.write_bytes(old)
        manifest['files'][name] = {'before': digest(old) if old is not None else None,
                                   'staged': digest(data[name])}
    (backup / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    for name, content in data.items():
        (kernel / name).write_bytes(content)
    print('UNIFIED_DISPLAY_OVERLAY_STAGED', flush=True)


def restore(backup, kernel=KERNEL):
    manifest = json.loads((backup / 'manifest.json').read_text())
    # Preflight all paths before restoring any. Also accept an unmodified
    # original after an interrupted stage; preserve unknown concurrent edits.
    for name, entry in manifest['files'].items():
        path = kernel / name
        if path.is_symlink():
            raise SystemExit('Display target became a symlink: ' + str(path))
        current = digest(path.read_bytes()) if path.exists() else None
        if current not in (entry['before'], entry['staged']):
            raise SystemExit('Display source changed; preserve backup: ' + str(path))
        if entry['before'] is not None and digest((backup / name).read_bytes()) != entry['before']:
            raise SystemExit('Display backup changed: ' + name)
    for name, entry in manifest['files'].items():
        path = kernel / name
        if entry['before'] is None:
            path.unlink(missing_ok=True)
        else:
            path.write_bytes((backup / name).read_bytes())
    shutil.rmtree(backup)
    print('UNIFIED_DISPLAY_OVERLAY_RESTORED', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('stage', 'restore'))
    parser.add_argument('backup', type=Path)
    parser.add_argument('--bus-drain', action='store_true')
    parser.add_argument('--panel-sleep', action='store_true')
    parser.add_argument('--panel-ulps', action='store_true')
    parser.add_argument('--panel-power', action='store_true')
    parser.add_argument('--usb-source-managed', action='store_true')
    parser.add_argument('--usb-bc12-diagnostic', action='store_true')
    parser.add_argument('--usb-system-pm', action='store_true')
    parser.add_argument('--ufs-system-pm', action='store_true')
    parser.add_argument('--rtc-wake', action='store_true')
    parser.add_argument('--power-key', action='store_true')
    parser.add_argument('--boe-dsc', action='store_true')
    parser.add_argument('--boe-dphy', action='store_true')
    parser.add_argument('--boe-dsi-host', action='store_true')
    parser.add_argument('--boe-ldi', action='store_true')
    parser.add_argument('--vivobus-dvfs', action='store_true')
    parser.add_argument('--dss-power', action='store_true')
    parser.add_argument('--dss-clocks', action='store_true')
    parser.add_argument('--dpp-dbuf', action='store_true')
    parser.add_argument('--latch-present', action='store_true')
    parser.add_argument('--stopped-handoff', action='store_true')
    parser.add_argument('--porch-window', action='store_true')
    parser.add_argument('--channel-reset', action='store_true')
    parser.add_argument('--aif', action='store_true')
    parser.add_argument('--mif', action='store_true')
    parser.add_argument('--rdma', action='store_true')
    parser.add_argument('--dfc', action='store_true')
    parser.add_argument('--ovl', action='store_true')
    parser.add_argument('--mctl-route', action='store_true')
    parser.add_argument('--hiace', action='store_true')
    parser.add_argument('--color-lut', action='store_true')
    parser.add_argument('--fhd-scanout', action='store_true')
    parser.add_argument('--post-scf', action='store_true')
    parser.add_argument('--post-color', action='store_true')
    parser.add_argument('--lp-policy', action='store_true')
    parser.add_argument('--dsi-resources', action='store_true')
    parser.add_argument('--dsi-pctrl', action='store_true')
    args = parser.parse_args()
    if not args.backup.resolve().is_relative_to(ROOT / 'work'):
        parser.error('Backup must be inside work/')
    if args.action == 'stage':
        stage(args.backup, bus_drain=args.bus_drain, panel_sleep=args.panel_sleep, panel_ulps=args.panel_ulps, panel_power=args.panel_power, usb_system_pm=args.usb_system_pm, usb_bc12_diagnostic=args.usb_bc12_diagnostic, usb_source_managed=args.usb_source_managed, ufs_system_pm=args.ufs_system_pm, rtc_wake=args.rtc_wake, power_key=args.power_key, boe_dsc=args.boe_dsc, boe_dphy=args.boe_dphy, boe_dsi_host=args.boe_dsi_host, boe_ldi=args.boe_ldi, vivobus_dvfs=args.vivobus_dvfs, dss_power=args.dss_power, dsi_resources=args.dsi_resources, dsi_pctrl=args.dsi_pctrl, dss_clocks=args.dss_clocks, dpp_dbuf=args.dpp_dbuf, lp_policy=args.lp_policy, post_color=args.post_color, post_scf=args.post_scf, color_lut=args.color_lut, hiace=args.hiace, mctl_route=args.mctl_route, ovl=args.ovl, dfc=args.dfc, rdma=args.rdma, mif=args.mif, aif=args.aif, channel_reset=args.channel_reset, porch_window=args.porch_window, stopped_handoff=args.stopped_handoff, latch_present=args.latch_present, fhd_scanout=args.fhd_scanout)
    else:
        restore(args.backup)


if __name__ == '__main__':
    main()
