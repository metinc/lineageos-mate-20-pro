#!/usr/bin/env python3
"""Stage the pinned Mali Job Manager sources for the bounded LYA probe."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tarfile

from ack_rmi_hwlock import replace_once
from ack_unified_battery_overlay import ROOT

ARCHIVE = '4fe591b2607a57e2b090b11ce95e17f722584a8766d6701b8ebe9584739a902e'
COMMIT = 'c009f0a10bf01666ee94f7a3f96e8ad1f122a2ed'
PATCH = ROOT / 'patches/ack-graphics/r52-kbase-ack-6.18.patch'
SCRAMBLE_PATCH = PATCH.with_name('r52-huawei-scrambled-native.patch')
R16_ATOM_PATCH = PATCH.with_name('r52-huawei-r16-atoms.patch')
RUNTIME_PM_PATCH = PATCH.with_name('r52-lya-runtime-pm.patch')
HUAWEI_IMPORT = ROOT / 'device/huawei/lya/ack/gpu/kbase-huawei-import.h'
KBUILD = '''CONFIG_MALI_MIDGARD := y
CONFIG_MALI_REAL_HW := y
CONFIG_MALI_CSF_SUPPORT := n
CONFIG_MALI_DEVFREQ := n
CONFIG_MALI_KUTF := n
CONFIG_MALI_GATOR_SUPPORT := n
CONFIG_MALI_PLATFORM_NAME = "devicetree"
LYA_MALI_NO_PAGE_MIGRATION := y
subdir-ccflags-y += -D__ANDROID_COMMON_KERNEL__ -DLYA_MALI_NO_PAGE_MIGRATION
subdir-ccflags-y += -DCONFIG_MALI_MIDGARD=1 -DCONFIG_MALI_REAL_HW=1
'''


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def adapt_core(core):
    text = core.read_text()
    text = replace_once(text, '#include <linux/miscdevice.h>',
                        '#include <linux/miscdevice.h>\n#include <linux/lya-gpu-diag-gate.h>')
    text = replace_once(text, 'static int kbase_api_mem_flags_change(',
                        '#include "kbase-huawei-import.h"\n\nstatic int kbase_api_mem_flags_change(')
    text = replace_once(text, '\tcase KBASE_IOCTL_MEM_IMPORT:', '''	case LYA_KBASE_HUAWEI_IMPORT:
		if (kbase_file_get_api_version(kfile) > KBASE_API_VERSION(11, 38))
			return -ENOTTY;
		KBASE_HANDLE_IOCTL_INOUT(LYA_KBASE_HUAWEI_IMPORT, lya_kbase_huawei_import,
					 struct lya_kbase_huawei_import, kctx);
		break;
	case KBASE_IOCTL_MEM_IMPORT:''')
    start = text.index('int power_control_init(struct kbase_device *kbdev)\n{')
    end = text.index('\nvoid power_control_term', start)
    text = text[:start] + '''int power_control_init(struct kbase_device *kbdev)
{
	struct device *dev = kbdev->dev;
	struct clk *clock;
	int ret;

	/* The LYA firmware owner sets the guarded clock and supply. Hold both
	 * references for this native probe, with no second OPP/voltage owner.
	 */
	clock = devm_clk_get_enabled(dev, NULL);
	if (IS_ERR(clock))
		return dev_err_probe(dev, PTR_ERR(clock), "guarded GPU clock unavailable\\n");
	kbdev->gpu_props.gpu_freq_khz_max = clk_get_rate(clock) / 1000;
	ret = devm_regulator_get_enable(dev, "mali");
	if (ret || !IS_ENABLED(CONFIG_MALI_DEVFREQ))
		return ret;

	/* Register frequency choices only. Firmware owns the voltage vote. */
	ret = devm_pm_opp_of_add_table(dev);
	if (ret)
		return dev_err_probe(dev, ret, "guarded GPU OPPs unavailable\\n");
	kbdev->clocks[0] = clock;
	kbdev->nr_clocks = 1;
	return 0;
}
''' + text[end:]
    start = text.index('void power_control_term(struct kbase_device *kbdev)\n{')
    end = text.index('\n}\n', start) + len('\n}\n')
    text = text[:start] + '''void power_control_term(struct kbase_device *kbdev)
{
	/* The device-managed supply is released before the clock. */
}
''' + text[end:]
    anchor = '\tmali_kbase_print_cs_experimental();'
    text = replace_once(text, anchor, '''	if (!of_machine_is_compatible("huawei,lya") ||
	    !of_property_read_bool(pdev->dev.of_node, "huawei,diagnostic-defer-until-armed"))
		return -ENODEV;
	if (!lya_gpu_diag_probe_allowed(&pdev->dev))
		return -EPROBE_DEFER;

''' + anchor)
    start = text.index('static const struct of_device_id kbase_dt_ids[]')
    end = text.index('MODULE_DEVICE_TABLE(of, kbase_dt_ids);', start)
    text = text[:start] + '''static const struct of_device_id kbase_dt_ids[] = {
	{ .compatible = "huawei,lya-kbase-probe" }, { }
};
''' + text[end:]
    text = replace_once(text, '''#ifdef CONFIG_MALI_DEVFREQ
#if IS_ENABLED(CONFIG_DEVFREQ_THERMAL)
	if (kbdev->devfreq)
		kbase_ipa_debugfs_init(kbdev);
#endif /* CONFIG_DEVFREQ_THERMAL */
#endif /* CONFIG_MALI_DEVFREQ */

''', '')
    core.write_text(text)


def adapt_devfreq(devfreq):
    text = replace_once(devfreq.read_text(), '#include <linux/devfreq_cooling.h>',
                        '#include <linux/devfreq_cooling.h>\n#include <linux/energy_model.h>')
    # The OPP model uses devfreq utilization. KBase's separate model would
    # start its own temperature polling thread even with no allocator enabled.
    text = replace_once(text, '''#if IS_ENABLED(CONFIG_DEVFREQ_THERMAL)
	err = kbase_ipa_init(kbdev);
	if (err) {
		dev_err(kbdev->dev, "IPA initialization failed");
		goto ipa_init_failed;
	}
#endif

''', '')
    text = replace_once(text, '''#if IS_ENABLED(CONFIG_DEVFREQ_THERMAL)
	kbase_ipa_term(kbdev);
ipa_init_failed:
#endif
''', '')
    text = replace_once(text, '''\n#if IS_ENABLED(CONFIG_DEVFREQ_THERMAL)
	kbase_ipa_term(kbdev);
#endif
''', '')
    text = replace_once(text, '''#if MALI_USE_CSF && defined CONFIG_DEVFREQ_THERMAL
	kbase_ipa_reset_data(kbdev);
#endif

''', '')
    text = replace_once(text, '''\tkbdev->devfreq_cooling = of_devfreq_cooling_register_power(
\t\tkbdev->dev->of_node, kbdev->devfreq, &kbase_ipa_power_model_ops);''', '''\t/* LYA supplies stock OPP power data and devfreq utilization. */
\tkbdev->devfreq_cooling = devfreq_cooling_em_register(kbdev->devfreq, NULL);
\tif (!IS_ERR_OR_NULL(kbdev->devfreq_cooling) && !em_pd_get(kbdev->dev)) {
\t\tdevfreq_cooling_unregister(kbdev->devfreq_cooling);
\t\tkbdev->devfreq_cooling = ERR_PTR(-EINVAL);
\t}''')
    devfreq.write_text(text)


def stage(archive, backup, max_mhz=None, runtime_pm=False):
    if not backup.is_relative_to(ROOT / 'work') or backup.exists():
        raise ValueError('Expected a new KBase staging directory inside work/')
    if runtime_pm and max_mhz is None:
        raise ValueError('KBase runtime PM requires guarded GPU OPP scaling')
    if sha(archive) != ARCHIVE:
        raise ValueError('KBase source archive does not match the pinned Google commit')
    backup.mkdir(mode=0o700)
    with tarfile.open(archive, 'r:gz') as source:
        parts = (entry for entry in source if entry.name.split('/')[0] in ('common', 'mali_kbase'))
        source.extractall(backup, members=parts, filter='data')
    for patch in (PATCH, SCRAMBLE_PATCH, R16_ATOM_PATCH):
        subprocess.run(['patch', '--batch', '--forward', '-s', '-p1', '-i', str(patch)],
                       check=True, cwd=backup)
    mali = backup / 'mali_kbase'
    kbuild = mali / 'Kbuild'
    text = kbuild.read_text()
    # The Google integration selected Pixel unconditionally in its Kbuild.
    text = replace_once(text, 'CONFIG_MALI_PLATFORM_NAME="pixel"', '')
    flags = KBUILD
    if max_mhz is not None:
        flags = flags.replace('CONFIG_MALI_DEVFREQ := n', 'CONFIG_MALI_DEVFREQ := y')
        flags += 'subdir-ccflags-y += -DCONFIG_MALI_DEVFREQ=1\n'
    kbuild.write_text(flags + text)
    (mali / HUAWEI_IMPORT.name).write_bytes(HUAWEI_IMPORT.read_bytes())
    adapt_core(mali / 'mali_kbase_core_linux.c')
    devfreq = mali / 'backend/gpu/mali_kbase_devfreq.c'
    adapt_devfreq(devfreq)
    if max_mhz is not None:
        pm = mali / 'platform/devicetree/mali_kbase_runtime_pm.c'
        text = pm.read_text()
        begin = text.index('static void enable_gpu_power_control(')
        end = text.index('static int pm_callback_power_on(', begin)
        pm.write_text(text[:begin] + '''/* Probe holds the guarded supply and clock for its lifetime. */
static void enable_gpu_power_control(struct kbase_device *kbdev) { }
static void disable_gpu_power_control(struct kbase_device *kbdev) { }

''' + text[end:])
    if runtime_pm:
        subprocess.run(['patch', '--batch', '--forward', '-s', '-p1',
                        '-i', str(RUNTIME_PM_PATCH)], check=True, cwd=backup)
    (backup / 'Makefile').write_text('obj-y += mali_kbase/\n')
    metadata = {'commit': COMMIT, 'archive_sha256': ARCHIVE, 'patch_sha256': sha(PATCH),
                'scramble_patch_sha256': sha(SCRAMBLE_PATCH),
                'r16_atom_patch_sha256': sha(R16_ATOM_PATCH),
                'adapter_sha256': sha(Path(__file__)), 'kbuild_sha256': sha(kbuild),
                'core_sha256': sha(mali / 'mali_kbase_core_linux.c'),
                'devfreq_sha256': sha(devfreq),
                'huawei_import_sha256': sha(HUAWEI_IMPORT), 'gpu_max_mhz': max_mhz}
    if runtime_pm:
        metadata['runtime_pm_patch_sha256'] = sha(RUNTIME_PM_PATCH)
    (backup / 'manifest.json').write_text(json.dumps(metadata, indent=2) + '\n')


def verify_dtb(dtb, max_mhz=None):
    from collect_lya_usb_reference import fdt_nodes

    nodes = fdt_nodes(dtb.read_bytes())
    gpu = nodes['/gpu@e82c0000']
    supplier = nodes['/lya-gpu-power']
    if (gpu.get('compatible') != b'huawei,lya-kbase-probe\0' or
            gpu.get('status') != b'okay\0' or supplier.get('status') != b'okay\0' or
            any('huawei,diagnostic-defer-until-armed' not in node for node in (gpu, supplier)) or
            gpu.get('clocks') != supplier.get('phandle') or
            gpu.get('mali-supply') != supplier.get('phandle') or
            gpu.get('interrupt-names') != b'JOB\0MMU\0GPU\0'):
        raise ValueError('Unexpected KBase diagnostic GPU power or gate DT')
    if max_mhz is None:
        if 'operating-points-v2' in gpu or 'huawei,max-gpu-opp-khz' in supplier:
            raise ValueError('Fixed KBase probe received a DVFS configuration')
        return
    table = nodes['/opp-table-gpu']
    frequencies = [int.from_bytes(props['opp-hz'], 'big') for name, props in nodes.items()
                   if name.startswith('/opp-table-gpu/opp-')]
    if (gpu.get('operating-points-v2') != table.get('phandle') or
            int.from_bytes(supplier.get('huawei,max-gpu-opp-khz', b''), 'big') != max_mhz * 1000 or
            not frequencies or min(frequencies) != 139_000_000 or max(frequencies) != max_mhz * 1_000_000):
        raise ValueError('KBase OPP table and firmware vote ceiling differ')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest='action', required=True)
    prepare = subparsers.add_parser('stage')
    prepare.add_argument('archive', type=Path)
    prepare.add_argument('backup', type=Path)
    prepare.add_argument('--max-mhz', type=int)
    prepare.add_argument('--runtime-pm', action='store_true')
    check = subparsers.add_parser('verify-dtb')
    check.add_argument('dtb', type=Path)
    check.add_argument('--max-mhz', type=int)
    args = parser.parse_args()
    if args.action == 'stage':
        stage(args.archive.resolve(), args.backup.resolve(), args.max_mhz, args.runtime_pm)
    else:
        verify_dtb(args.dtb, args.max_mhz)


if __name__ == '__main__':
    main()
