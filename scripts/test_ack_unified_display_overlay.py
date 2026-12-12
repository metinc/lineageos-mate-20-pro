#!/usr/bin/env python3
"""Verify display staging restores originals and preserves unexpected edits."""
import json
import os
from pathlib import Path
import tempfile

import ack_unified_display_overlay as overlay


def owner_fixture(kernel):
    originals = {}
    makefile = kernel / "drivers/gpu/drm/sysfb/Makefile"
    makefile.parent.mkdir(parents=True, exist_ok=True)
    makefile.write_text("# frozen Makefile\n")
    rtc_makefile = kernel / 'drivers/rtc/Makefile'
    rtc_makefile.parent.mkdir(parents=True, exist_ok=True)
    rtc_makefile.write_text('# frozen RTC Makefile\n')
    input_makefile = kernel / 'drivers/input/misc/Makefile'
    input_makefile.parent.mkdir(parents=True, exist_ok=True)
    input_makefile.write_text('# frozen input Makefile\n')
    (input_makefile.parent / 'Kconfig').write_text('# frozen input Kconfig\n')
    for name in overlay.OWNER_PATHS:
        path = kernel / name
        path.parent.mkdir(parents=True, exist_ok=True)
        content = (b'#include <linux/io.h>\n#include "lya-usb-voltage.h"\n'
                   b'struct owner {\n\tbool ldi_failed;\n};\n'
                   b'EXPORT_SYMBOL_GPL(lya_ldi_voltage_health);\nint lya_cpu_vote_set(void);\n'
                   b'static int lya_voltage_probe(struct platform_device *pdev) { return 0; }\n'
                   if name.endswith('.c') else
                   b'#ifndef OWNER_H\n#define OWNER_H\nint lya_cpu_vote_set(void);\n#endif\n')
        path.write_bytes(content)
        originals[name] = content
    for name in ('drivers/usb/gadget/udc/core.c', 'drivers/usb/gadget/android_configfs_uevent.c',
                 'drivers/usb/gadget/configfs.c', 'drivers/input/rmi4/rmi_driver.c',
                 'drivers/input/rmi4/rmi_i2c.c', 'drivers/power/reset/lya-restart.c'):
        (kernel / name).parent.mkdir(parents=True, exist_ok=True)
        (kernel / name).write_bytes((overlay.KERNEL / name).read_bytes())
    wifi = overlay.ROOT / 'work/lya-hi1103-kbuild/hi1105'
    for relative, *_ in overlay.WIFI_LOG_DEFAULTS:
        path = kernel / overlay.HI1105 / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes((wifi / relative).read_bytes())
    return originals


def main():
    # Use the maintained base files without staging anything in the build tree.
    os.environ['LYA_SPEAKER'] = '0'
    os.environ['LYA_QUIET_BOOT'] = '0'
    with tempfile.TemporaryDirectory() as temporary:
        directory = Path(temporary)
        kernel = directory / 'kernel'
        files = overlay.sources()
        for name in files:
            (kernel / name).parent.mkdir(parents=True, exist_ok=True)
        names = list(files)
        owner = owner_fixture(kernel)
        bfgx = kernel / 'drivers/lya-hi1103/hi1105/bfgx/bfgx_user_ctrl.c'
        original_bfgx = bfgx.read_bytes()
        original = kernel / names[0]
        original.write_bytes(b'frozen generated driver\n')
        backup = directory / 'backup'
        try:
            overlay.stage(backup, kernel, ufs_system_pm=True)
        except SystemExit:
            pass
        else:
            raise AssertionError('Unbounded UFS PM profile was accepted')
        assert not backup.exists()
        assert original.read_bytes() == b'frozen generated driver\n'
        try:
            overlay.stage(backup, kernel, power_key=True)
        except SystemExit:
            pass
        else:
            raise AssertionError('Power key without the GPIO22 provider was accepted')
        assert not backup.exists()
        try:
            overlay.stage(backup, kernel, dfc=True)
        except SystemExit:
            pass
        else:
            raise AssertionError('DFC without native MCTL routing was accepted')
        assert not backup.exists()
        try:
            overlay.stage(backup, kernel, rdma=True)
        except SystemExit:
            pass
        else:
            raise AssertionError('RDMA without native DFC was accepted')
        assert not backup.exists()
        try:
            overlay.stage(backup, kernel, mif=True)
        except SystemExit:
            pass
        else:
            raise AssertionError('MIF without native RDMA was accepted')
        assert not backup.exists()
        try:
            overlay.stage(backup, kernel, aif=True)
        except SystemExit:
            pass
        else:
            raise AssertionError('AIF without native MIF was accepted')
        assert not backup.exists()
        try:
            overlay.stage(backup, kernel, channel_reset=True)
        except SystemExit:
            pass
        else:
            raise AssertionError('Channel reset without AIF/MIF/RDMA/DFC was accepted')
        assert not backup.exists()
        try:
            overlay.stage(backup, kernel, porch_window=True)
        except SystemExit:
            pass
        else:
            raise AssertionError('Porch window without native/drained profile accepted')
        assert not backup.exists()
        try:
            overlay.stage(backup, kernel, latch_present=True)
        except SystemExit:
            pass
        else:
            raise AssertionError('Latched present without held handoff accepted')
        assert not backup.exists()
        try:
            overlay.stage(backup, kernel, fhd_scanout=True)
        except SystemExit:
            pass
        else:
            raise AssertionError('FHD scanout without drained, owned display pipeline accepted')
        assert not backup.exists()
        overlay.stage(backup, kernel)
        rmi = 'drivers/input/rmi4/rmi_driver.c'
        touch = (kernel / rmi).read_text()
        assert 'dev_err_ratelimited(dev, "Failed to read irqs' in touch
        assert 'if (ret == -EREMOTEIO && of_machine_is_compatible("huawei,lya"))\n\t\tmsleep(25);' in touch
        assert overlay.prepare_irq_handling(touch) == touch
        transport = (kernel / 'drivers/input/rmi4/rmi_i2c.c').read_text()
        assert 'attempt < 3 && retval == -EREMOTEIO' in transport
        assert overlay.prepare_read_retry(transport) == transport
        assert b'#include "lya-gnss-rtc.inc"' in bfgx.read_bytes()
        assert b'g_hi110x_loglevel = PLAT_LOG_INFO;' in bfgx.read_bytes()
        assert not json.loads((backup / 'manifest.json').read_text())['porch_window']
        assert not json.loads((backup / 'manifest.json').read_text())['stopped_handoff']
        assert not json.loads((backup / 'manifest.json').read_text())['latch_present']
        for name, source in files.items():
            if name != 'drivers/soc/hisilicon/lya-dss-irq.c':
                assert (kernel / name).read_bytes() == source.read_bytes()
        irq = (kernel / 'drivers/soc/hisilicon/lya-dss-irq.c').read_text()
        assert irq.index('lya_gpu_diag_probe_allowed') < irq.index('d = devm_kzalloc')
        for name in owner:
            assert b'lya_cpu_vote_set' in (kernel / name).read_bytes()
        assert b'dss_bus_failed' in (kernel / overlay.OWNER_PATHS[0]).read_bytes()
        assert b'#include "lya-modem-mailbox-owner.inc"' in (kernel / overlay.OWNER_PATHS[0]).read_bytes()
        assert all(b'lya_modem_mailbox_xfer' in (kernel / name).read_bytes()
                   for name in overlay.OWNER_PATHS[1:])
        # Restoration preflights every path, even a late path in the manifest.
        changed = kernel / names[-1]
        changed.write_bytes(b'concurrent edit\n')
        try:
            overlay.restore(backup, kernel)
        except SystemExit:
            pass
        else:
            raise AssertionError('Concurrent edit was overwritten')
        assert original.read_bytes() == files[names[0]].read_bytes()
        assert changed.read_bytes() == b'concurrent edit\n'
        assert backup.exists()
        changed.write_bytes(files[names[-1]].read_bytes())
        overlay.restore(backup, kernel)
        assert bfgx.read_bytes() == original_bfgx
        assert (kernel / rmi).read_bytes() == (overlay.KERNEL / rmi).read_bytes()
        uevent = 'drivers/usb/gadget/android_configfs_uevent.c'
        assert (kernel / uevent).read_bytes() == (overlay.KERNEL / uevent).read_bytes()
        assert original.read_bytes() == b'frozen generated driver\n'
        assert all(not (kernel / name).exists() for name in names[1:])
        assert all((kernel / name).read_bytes() == content for name, content in owner.items())
        # Simulate interruption halfway through staging, with other paths
        # already back at their original contents or still absent.
        overlay.stage(backup, kernel)
        original.write_bytes(b'frozen generated driver\n')
        (kernel / names[1]).unlink()
        overlay.restore(backup, kernel)
        assert original.read_bytes() == b'frozen generated driver\n'
        assert all(not (kernel / name).exists() for name in names[1:])
        original.unlink()
        original.symlink_to(directory / 'unrelated')
        try:
            overlay.stage(backup, kernel)
        except SystemExit:
            pass
        else:
            raise AssertionError('Symlink was followed')
        assert not backup.exists()
        kernel = directory / 'drain-kernel'
        for name in overlay.sources(True):
            (kernel / name).parent.mkdir(parents=True, exist_ok=True)
        dt = kernel / 'arch/arm64/boot/dts/hisilicon/kirin980-lya-ufs-native.dts'
        dt.write_bytes(b'/dts-v1/;\n')
        owner_fixture(kernel)
        profile = dict(bus_drain=True, panel_sleep=True, panel_ulps=True, panel_power=True, usb_system_pm=True, ufs_system_pm=True, rtc_wake=True, power_key=True, boe_dsc=True, boe_dphy=True, boe_dsi_host=True, boe_ldi=True, vivobus_dvfs=True, dss_power=True, dsi_resources=True, dsi_pctrl=True, dss_clocks=True, dpp_dbuf=True, lp_policy=True, post_color=True, post_scf=True, color_lut=True, hiace=True, mctl_route=True, ovl=True, dfc=True, rdma=True, mif=True, aif=True, channel_reset=True, porch_window=True)
        overlay.stage(backup, kernel, usb_source_managed=True, **profile)
        assert b'/include/ "kirin980-lya-dss-bus-drain.dtsi"' in dt.read_bytes()
        assert b'huawei,experimental-boe-sleep;' in dt.read_bytes()
        assert b'huawei,experimental-boe-ulps;' in dt.read_bytes()
        assert b'hisilicon,system-sleep-cold-reentry;' in dt.read_bytes()
        configfs = kernel / 'drivers/usb/gadget/configfs.c'
        assert b'strcmp(name, "ff100000.dwc3") != 0' in configfs.read_bytes()
        assert b'hisilicon,system-sleep-hibern8;' in dt.read_bytes()
        assert b'rtc@fff04000' in dt.read_bytes()
        assert b'interrupts = <0 46 4>;' in dt.read_bytes()
        assert b'wakeup-source;' in dt.read_bytes()
        assert b'/include/ "kirin980-lya-panel-power.dtsi"' in dt.read_bytes()
        assert b'compatible = "huawei,lya-pmic-powerkey";' in dt.read_bytes()
        assert b'huawei,native-boe-dsc;' in dt.read_bytes()
        assert b'huawei,native-boe-dphy;' in dt.read_bytes()
        assert b'huawei,native-boe-dsi-host;' in dt.read_bytes()
        assert b'huawei,porch-program-window;' in dt.read_bytes()
        assert json.loads((backup / 'manifest.json').read_text())['porch_window']
        assert b'huawei,native-boe-ldi;' in dt.read_bytes()
        assert b'huawei,native-dss-lp-policy;' in dt.read_bytes()
        assert b'huawei,native-post-color;' in dt.read_bytes()
        assert b'huawei,native-post-scf;' in dt.read_bytes()
        assert b'huawei,native-color-lut;' in dt.read_bytes()
        assert b'huawei,native-hiace;' in dt.read_bytes()
        assert b'huawei,native-mctl-route;' in dt.read_bytes()
        assert b'huawei,native-channel-reset;' in dt.read_bytes()
        assert b'huawei,native-aif;' in dt.read_bytes()
        assert b'huawei,native-mif;' in dt.read_bytes()
        assert b'huawei,native-rdma;' in dt.read_bytes()
        assert b'huawei,native-dfc;' in dt.read_bytes()
        assert b'huawei,native-ovl;' in dt.read_bytes()
        assert b'huawei,native-dpp-dbuf;' in dt.read_bytes()
        assert b'huawei,native-dss-clocks;' in dt.read_bytes()
        assert b'huawei,native-dsi0-pctrl;' in dt.read_bytes()
        assert b'hisilicon,enable-dsi0-pctrl;' in dt.read_bytes()
        assert b'huawei,pin-vivobus-dvfs;' in dt.read_bytes()
        assert b'huawei,native-dsi0-resources;' in dt.read_bytes()
        assert b'/include/ "kirin980-lya-dss-power.dtsi"' in dt.read_bytes()
        assert json.loads((backup / 'manifest.json').read_text())['vivobus_dvfs']
        assert b'interrupts = <1 8>;' in dt.read_bytes()
        assert b'irq-gpios = <&lya_panel_gpio22 1 1>;' in dt.read_bytes()
        assert b'lya-pmic-powerkey.o' in (kernel / 'drivers/input/misc/Makefile').read_bytes()
        assert b'select REGMAP_IRQ' in (kernel / 'drivers/input/misc/Kconfig').read_bytes()
        overlay.restore(backup, kernel)
        assert dt.read_bytes() == b'/dts-v1/;\n'
        assert configfs.read_bytes() == (overlay.KERNEL / 'drivers/usb/gadget/configfs.c').read_bytes()
        assert (kernel / 'drivers/rtc/Makefile').read_text() == '# frozen RTC Makefile\n'
        assert (kernel / 'drivers/input/misc/Makefile').read_text() == '# frozen input Makefile\n'
        assert (kernel / 'drivers/input/misc/Kconfig').read_text() == '# frozen input Kconfig\n'
        try:
            overlay.stage(backup, kernel, **dict(profile, stopped_handoff=True))
        except SystemExit:
            pass
        else:
            raise AssertionError('Conflicting handoff/porch profiles accepted')
        assert not backup.exists()
        overlay.stage(backup, kernel, **dict(profile, porch_window=False, stopped_handoff=True, latch_present=True))
        assert b'huawei,latched-present-event;' in dt.read_bytes()
        assert json.loads((backup / 'manifest.json').read_text())['latch_present']
        assert b'huawei,stopped-frame-handoff;' in dt.read_bytes()
        assert b'huawei,porch-program-window;' not in dt.read_bytes()
        assert json.loads((backup / 'manifest.json').read_text())['stopped_handoff']
        overlay.restore(backup, kernel)
        overlay.stage(backup, kernel, **profile, fhd_scanout=True)
        assert json.loads((backup / 'manifest.json').read_text())['fhd_scanout']
        scanout = kernel / 'drivers/gpu/drm/sysfb/lya-boe-scanout.h'
        assert scanout.read_bytes().startswith(b'#define LYA_BOE_FHD_SCANOUT 1\n')
        overlay.restore(backup, kernel)
        assert all(not (kernel / name).exists() for name in overlay.sources(True))
        os.environ['LYA_QUIET_BOOT'] = '1'
        overlay.stage(backup, kernel)
        assert json.loads((backup / 'manifest.json').read_text())['wifi_quiet_logs']
        for relative, variable, _, warnings in overlay.WIFI_LOG_DEFAULTS:
            path = kernel / overlay.HI1105 / relative
            assert f'{variable} = {warnings};'.encode() in path.read_bytes()
        assert b'#include "lya-gnss-rtc.inc"' in (kernel / overlay.HI1105 / 'bfgx/bfgx_user_ctrl.c').read_bytes()
        overlay.restore(backup, kernel)
        for relative, variable, initial, _ in overlay.WIFI_LOG_DEFAULTS:
            path = kernel / overlay.HI1105 / relative
            assert f'{variable} = {initial};'.encode() in path.read_bytes()
    print('ACK_UNIFIED_DISPLAY_OVERLAY_HOST_PASS')


if __name__ == '__main__':
    main()
