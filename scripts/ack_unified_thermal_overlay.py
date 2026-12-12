#!/usr/bin/env python3
"""Stage optional Linux thermal zones in the locked unified kernel build."""
import argparse
import json
from pathlib import Path

from ack_rmi_hwlock import replace_once
from ack_battery_adc import prepare_board_ntc
from ack_stock_ipa import prepare as prepare_stock_ipa
from ack_unified_battery_overlay import KERNEL, ROOT, digest, restore

FILES = ROOT/'device/huawei/lya/ack/thermal'
CPU_VOTE_DT = 'arch/arm64/boot/dts/hisilicon/kirin980-lya-cpu-vote.dtsi'
PSCI_IDLE = 'drivers/cpuidle/cpuidle-psci.c'
PSCI_IDLE_KCONFIG = 'drivers/cpuidle/Kconfig.arm'
PSCI_FIRMWARE = 'drivers/firmware/psci/psci.c'
ARM64_SLEEP = 'arch/arm64/kernel/sleep.S'
ARM64_SMP = 'arch/arm64/include/asm/smp.h'
ARM64_LINKER = 'arch/arm64/kernel/vmlinux.lds.S'
ADC_HEADER = 'drivers/soc/hisilicon/lya-battery-adc-core.h'
BASE_ADC_HEADER_SHA = 'edf7ce3ac223306b0cfff553d43bd50baf5151675de80ae9c88b550f7e3cc698'
CPU_VOTE_SOURCE = 'drivers/soc/hisilicon/lya-cpu-vote-clock.c'
CPU_VOTE_GUARD = 'drivers/soc/hisilicon/lya-cpu-vote-guard.h'
BASE_CPU_VOTE_SHA = '382ff1cfc7a85f8bc841d7f1844fef4c550ef1238d01c4ee9303c3a3d4dc7dba'
BASE_CPU_GUARD_SHA = '597d42729f49c816a5353924e035f418a203b33efda350b7aefaffea22461618'
PATHS = ('drivers/soc/hisilicon/Makefile', 'drivers/soc/hisilicon/Kconfig',
         CPU_VOTE_SOURCE, CPU_VOTE_GUARD,
         'drivers/soc/hisilicon/lya-usb-voltage.c',
         'drivers/soc/hisilicon/lya-usb-voltage.h',
         'include/linux/soc/hisilicon/lya-usb-voltage.h',
         CPU_VOTE_DT,
         'arch/arm64/boot/dts/hisilicon/kirin980-lya-ufs-native.dts')
OPTIONS = ('THERMAL', 'THERMAL_OF', 'CPU_THERMAL', 'THERMAL_GOV_STEP_WISE',
           'THERMAL_DEFAULT_GOV_STEP_WISE', 'HUAWEI_LYA_THERMAL')
IPA_OPTIONS = ('ENERGY_MODEL', 'THERMAL_GOV_POWER_ALLOCATOR', 'DEVFREQ_THERMAL')
GPU_PCTRL_HEADER = 'include/linux/soc/hisilicon/lya-gpu-pctrl.h'
GPU_PATHS = ('drivers/soc/hisilicon/lya-gpu-resources.c',
             'drivers/soc/hisilicon/lya-gpu-vote.h',
             'drivers/soc/hisilicon/lya-usb-voltage.c',
             'drivers/soc/hisilicon/lya-usb-voltage.h',
             'include/linux/soc/hisilicon/lya-usb-voltage.h',
             GPU_PCTRL_HEADER)
PANFROST_PATHS = tuple('drivers/gpu/drm/panfrost/panfrost_' + name
                       for name in ('devfreq.c', 'devfreq.h', 'device.c'))
DEVFREQ_MAKEFILE = 'drivers/devfreq/Makefile'
SCENE_AWARE_SOURCE = 'governor_lya_scene_aware.c'
GPU_OPPS_MHZ = (139, 208, 277, 332, 415, 490, 538, 586, 644, 682, 720)
SCHED_FAIR = 'kernel/sched/fair.c'
FOREGROUND_SCHED_OPTIONS = ('UCLAMP_TASK', 'UCLAMP_TASK_GROUP')


def prepare_foreground_sched(overlays):
    header = ROOT / 'device/huawei/lya/ack/cpufreq/lya-prefer-idle.h'
    overlays[str(Path(SCHED_FAIR).with_name(header.name))] = header.read_bytes()
    text = overlays[SCHED_FAIR].decode()
    anchor = '/*\n * select_task_rq_fair:'
    text = replace_once(text, anchor, f'#include "{header.name}"\n\n' + anchor)
    anchor = '\t\tif (!is_rd_overutilized(this_rq()->rd)) {'
    text = replace_once(text, anchor, '''		if (!sync) {
			target_cpu = lya_preferred_idle_cpu(p, prev_cpu);
			if (target_cpu >= 0)
				return target_cpu;
		}

''' + anchor)
    overlays[SCHED_FAIR] = text.encode()
    return [header, KERNEL / SCHED_FAIR]


def gpu_devfreq_prepare(overlays, inputs, max_mhz):
    """Keep the power switch in Panfrost and let the firmware own DVFS voltage."""
    for name in PANFROST_PATHS:
        overlays[name] = overlays[name].replace(b'opp_of_table_added', b'opp_manages_regulators')
    name = PANFROST_PATHS[0]
    source = overlays[name].decode()
    source = replace_once(source, '#include <linux/platform_device.h>',
                          '#include <linux/of.h>\n#include <linux/platform_device.h>')
    source = replace_once(source, '\tunsigned long freq = ULONG_MAX;\n',
                          '\tunsigned long freq = ULONG_MAX;\n'
                          '\tbool firmware_dvfs = of_device_is_compatible(dev->of_node,\n'
                          '\t\t\t\t\t\t\t      "hisilicon,kirin980-mali");\n')
    start = source.index('\tret = devm_pm_opp_set_regulators(')
    end = source.index('\n\n\tret = devm_pm_opp_of_add_table(', start)
    regulators = source[start:end]
    source = source[:start] + '\tif (!firmware_dvfs) {\n' + '\n'.join(
        '\t' + line if line else '' for line in regulators.splitlines()
    ) + '\n\t}' + source[end:]
    source = replace_once(source, 'opp_manages_regulators = true;',
                          'opp_manages_regulators = !firmware_dvfs;')
    overlays[name] = source.encode()
    inputs.extend(KERNEL / name for name in PANFROST_PATHS)

    nodes = '\n'.join(
        f'\t\topp-{mhz * 1_000_000} {{ opp-hz = /bits/ 64 <{mhz * 1_000_000}>; }};'
        for mhz in GPU_OPPS_MHZ if mhz <= max_mhz
    )
    overlays[PATHS[-1]] += f'''
&lya_gpu_power {{ huawei,max-gpu-opp-khz = <{max_mhz * 1000}>; }};
&{{/gpu@e82c0000}} {{ operating-points-v2 = <&lya_gpu_opps>; }};
/ {{
	lya_gpu_opps: opp-table-gpu {{
		compatible = "operating-points-v2";
{nodes}
	}};
}};
'''.encode()


def gpu_prepare(overlays, inputs):
    """Extend the one existing PMCTRL owner; preserve GPU diagnostic gating."""
    from ack_gpu_power import IMPLEMENTATION
    original = IMPLEMENTATION[IMPLEMENTATION.index('int lya_gpu_vote_min('):].strip()
    generic = original.replace('int lya_gpu_vote_min(struct lya_usb_voltage *v, unsigned int *result_khz)',
        'int lya_gpu_vote_set(struct lya_usb_voltage *v, unsigned int khz, unsigned int *result_khz)')
    generic = generic.replace('lya_gpu_min_vote(LYA_GPU_SELECTED_KHZ, &encoded)', 'lya_gpu_vote_encode(khz, &encoded)')
    generic = generic.replace('EXPORT_SYMBOL_GPL(lya_gpu_vote_min);', 'EXPORT_SYMBOL_GPL(lya_gpu_vote_set);')
    wrapper = '''int lya_gpu_vote_min(struct lya_usb_voltage *v, unsigned int *result_khz)
{
\treturn lya_gpu_vote_set(v, LYA_GPU_SELECTED_KHZ, result_khz);
}
EXPORT_SYMBOL_GPL(lya_gpu_vote_min);'''
    name = GPU_PATHS[2]
    overlays[name] = replace_once(overlays[name].decode(), original, generic+'\n\n'+wrapper).encode()
    for name in GPU_PATHS[3:-1]:
        overlays[name] = replace_once(overlays[name].decode(), '\n#endif',
            '\nint lya_gpu_vote_set(struct lya_usb_voltage *v, unsigned int khz, unsigned int *result_khz);\n\n#endif').encode()
    directory = ROOT/'device/huawei/lya/ack/gpu'
    path = directory/Path(GPU_PCTRL_HEADER).name
    overlays[GPU_PCTRL_HEADER] = path.read_bytes()
    inputs.append(path)
    for name in ('lya-gpu-resources.c', 'lya-gpu-vote.h', 'lya-gpu-thermal.h'):
        path = directory/name
        data = path.read_text()
        if name.endswith('.c'):
            data = replace_once(data, '#include <linux/device.h>',
                '#include <linux/device.h>\n#include <linux/lya-gpu-diag-gate.h>')
            data = replace_once(data, '\t    !of_property_read_bool(dev->of_node, "huawei,experimental-gpu-resources"))\n\t\treturn -ENODEV;',
                '\t    !of_property_read_bool(dev->of_node, "huawei,experimental-gpu-resources"))\n\t\treturn -ENODEV;\n\tif (!lya_gpu_diag_probe_allowed(dev))\n\t\treturn -EPROBE_DEFER;')
            # Accept the pinned older generated kernel or a fresh preparation.
            original = overlays[GPU_PATHS[0]]
            assert original == data.encode() or digest(original) == (
                '1482f648a9e43a1fe5bf4ab5e85d9e6ac5b2dd4eed79636e83a77063a44427d6')
        overlays['drivers/soc/hisilicon/'+name] = data.encode()
        inputs.append(path)
    path = FILES/'kirin980-lya-gpu-cooling.dtsi'
    overlays['arch/arm64/boot/dts/hisilicon/'+path.name] = path.read_bytes()
    overlays[PATHS[-1]] += b'\n/include/ "kirin980-lya-gpu-cooling.dtsi"\n'
    inputs.extend((path, ROOT/'scripts/ack_gpu_power.py'))


def prepare_cluster_idle(overlays, source):
    kconfig = overlays[PSCI_IDLE_KCONFIG].decode()
    kconfig = replace_once(kconfig, 'config ARM_PSCI_CPUIDLE\n',
                           'config ARM_PSCI_CPUIDLE\n\tselect ARCH_NEEDS_CPU_IDLE_COUPLED\n')
    overlays[PSCI_IDLE_KCONFIG] = kconfig.encode()
    source = replace_once(source, '#include <linux/cpu_cooling.h>',
                          '#include <linux/cpu_cooling.h>\n#include <linux/topology.h>')
    source = replace_once(source, '\t{ },\n};\n\nint psci_dt_parse_state_node', '''	{ .compatible = "arm,coupled-idle-state",
	  .data = psci_enter_idle_state },
	{ },
};

int psci_dt_parse_state_node''')
    source = replace_once(source, '\tconst char *enable_method;\n', '''	const char *enable_method;
	const struct cpumask *coupled = NULL;
	struct device_node *first_state __free(device_node) = NULL;
''')
    source = replace_once(source, '\tof_node_put(cpu_node);\n\tif (ret)', '''	first_state = of_get_cpu_state_node(cpu_node, 0);
	if (first_state && of_device_is_compatible(first_state, "arm,coupled-idle-state")) {
		coupled = topology_cluster_cpumask(cpu);
		if (cpumask_weight(coupled) != 2)
			ret = -EINVAL;
	}
	of_node_put(cpu_node);
	if (ret)''')
    source = replace_once(source, '\tret = cpuidle_register(drv, NULL);', '''	if (coupled) {
		drv->safe_state_index = 0;
		drv->states[1].flags |= CPUIDLE_FLAG_COUPLED;
	}
	ret = cpuidle_register(drv, coupled);''')
    dtsi = ROOT/'device/huawei/lya/ack/cpufreq/kirin980-lya-cluster-idle.dtsi'
    overlays[str(Path(CPU_VOTE_DT).with_name(dtsi.name))] = dtsi.read_bytes()
    return source, dtsi


def prepare_core_idle(overlays, cluster_idle=False):
    source = overlays[PSCI_IDLE].decode()
    # Keep the new powerdown states disabled until the restored native boot
    # explicitly enables each one.
    source = replace_once(source, '\tret = cpuidle_register(drv, NULL);', '''\tif (of_machine_is_compatible("huawei,lya")) {
\t\tfor (int index = 1; index < drv->state_count; index++)
\t\t\tdrv->states[index].flags |= CPUIDLE_FLAG_OFF;
\t}

\tret = cpuidle_register(drv, NULL);''')
    source = replace_once(source, '\tfor_each_present_cpu(cpu) {\n\t\tret = psci_idle_init_cpu', '''\tcpumask_t registered;
\tbool lya_core_trial = of_machine_is_compatible("huawei,lya");

\tcpumask_clear(&registered);
\tfor_each_present_cpu(cpu) {
\t\tif (lya_core_trial) {
\t\t\tstruct device_node *node __free(device_node) = of_cpu_device_node_get(cpu);

\t\t\tif (node && !of_property_present(node, "cpu-idle-states"))
\t\t\t\tcontinue;
\t\t}
\t\tret = psci_idle_init_cpu''')
    source = replace_once(source, '''\t\tif (ret)
\t\t\tgoto out_fail;
\t}

\tpsci_idle_init_syscore();''', '''\t\tif (ret)
\t\t\tgoto out_fail;
\t\tcpumask_set_cpu(cpu, &registered);
\t}

\tpsci_idle_init_syscore();''')
    source = replace_once(source, '\twhile (--cpu >= 0) {', '\tfor_each_cpu(cpu, &registered) {')
    firmware = overlays[PSCI_FIRMWARE].decode()
    firmware = replace_once(firmware, '''\terr = invoke_psci_fn(fn, state, entry_point, 0);
\treturn psci_to_linux_errno(err);''', '''\terr = invoke_psci_fn(fn, state, entry_point, 0);
\tif (unlikely(err && fn == 0xc4000001 &&
\t\t     (state == 0x10000 || state == 0x1010000)))
\t\tpr_warn_once("LYA idle state %#x rejected by PSCI: %d at %#lx\\n",
\t\t\t     state, err, entry_point);
\treturn psci_to_linux_errno(err);''')
    firmware = replace_once(firmware, '''\treturn ret;
}
#endif

static int psci_system_suspend''', '''\tif (unlikely(ret && (state == 0x10000 || state == 0x1010000)))
\t\tpr_warn_once("LYA idle state %#x Linux error: %d\\n", state, ret);
\treturn ret;
}
#endif

static int psci_system_suspend''')
    overlays[PSCI_FIRMWARE] = firmware.encode()
    # Stock uses SGI 3 for the broadcast timer. Preserve the stop NMI on SGI 4.
    overlays[ARM64_SMP] = replace_once(overlays[ARM64_SMP].decode(),
                                        '\tIPI_CPU_STOP_NMI,\n\tIPI_TIMER,',
                                        '\tIPI_TIMER,\n\tIPI_CPU_STOP_NMI,').encode()
    # Keep the whole resume path inside executable text as in Huawei's linker.
    # IDMAP_TEXT retains its alignment and bounds for the identity mapping.
    linker = replace_once(overlays[ARM64_LINKER].decode(), '\t\tIDMAP_TEXT\n', '')
    overlays[ARM64_LINKER] = replace_once(linker, '\t\t\tHYPERVISOR_TEXT\n',
                                          '\t\t\tHYPERVISOR_TEXT\n\t\t\tIDMAP_TEXT\n').encode()
    # Like secondary boot, resume has no initial stack. Keep the existing
    # secondary flag across both helpers and restore the actual EL afterwards.
    sleep = replace_once(overlays[ARM64_SLEEP].decode(), '''SYM_CODE_START(cpu_resume)
	mov	x0, xzr
	bl	init_kernel_el
	mov	x19, x0''', '''SYM_CODE_START(cpu_resume)
	mov	x19, #2			// skip primary boot diagnostics
	mov	x0, xzr
	bl	init_kernel_el
	mov	x20, x0''')
    sleep = replace_once(sleep, '''	bl	__enable_mmu
	ldr	x8, =_cpu_resume''', '''	bl	__enable_mmu
	mov	x19, x20			// preserve the resume EL for finalise_el2
	ldr	x8, =_cpu_resume''')
    overlays[ARM64_SLEEP] = sleep.encode()
    dtsi = ROOT/'device/huawei/lya/ack/cpufreq/kirin980-lya-core-idle.dtsi'
    overlays[str(Path(CPU_VOTE_DT).with_name(dtsi.name))] = dtsi.read_bytes()
    overlays[PATHS[-1]] += f'\n/include/ "{dtsi.name}"\n'.encode()
    inputs = [KERNEL/PSCI_IDLE, KERNEL/PSCI_FIRMWARE,
              KERNEL/ARM64_LINKER, KERNEL/ARM64_SLEEP, KERNEL/ARM64_SMP, dtsi]
    if cluster_idle:
        source, cluster_dtsi = prepare_cluster_idle(overlays, source)
        overlays[PATHS[-1]] += f'\n/include/ "{cluster_dtsi.name}"\n'.encode()
        inputs.extend((KERNEL/PSCI_IDLE_KCONFIG, cluster_dtsi))
    overlays[PSCI_IDLE] = source.encode()
    return inputs


def prepare(overlays, diagnostic=False, gpu=False, gpu_max_mhz=None, stock_ipa=False, scene_aware=False,
            core_idle=False, cluster_idle=False, stock_gpu_cooling=False, stock_cpu_cooling=False,
            foreground_sched=False, stock_gpu_smoothing=False):
    if stock_gpu_cooling and (not stock_ipa or diagnostic):
        raise ValueError('Stock GPU cooling requires stock IPA and real temperatures')
    if stock_cpu_cooling and not stock_gpu_cooling:
        raise ValueError('Stock CPU cooling requires stock GPU cooling')
    if stock_gpu_smoothing and not stock_gpu_cooling:
        raise ValueError('Stock GPU smoothing requires stock GPU cooling')
    inputs = [Path(__file__).resolve(), ROOT/'scripts/ack_rmi_hwlock.py',
              ROOT/'scripts/ack_unified_battery_overlay.py']
    for name in ('lya-thermal.c', 'lya-system-h-ntc.h', 'lya-shell-frame.h', 'kirin980-lya-thermal.dtsi'):
        path=FILES/name
        dest='arch/arm64/boot/dts/hisilicon/' if name.endswith('.dtsi') else 'drivers/soc/hisilicon/'
        overlays[dest+name]=path.read_bytes()
        inputs.append(path)
    path=ROOT/'device/huawei/lya/ack/cpufreq/lya-cpu-vote-clock.c'
    updated=path.read_text()
    original=updated.replace('__hw_protection_trigger("LYA CPU temperature or clock vote", 5000,\n'
                             '\t\t\t\t\tHWPROT_ACT_SHUTDOWN);', 'orderly_poweroff(true);')
    assert overlays[CPU_VOTE_SOURCE] in (original.encode(), updated.encode()) or (
        digest(overlays[CPU_VOTE_SOURCE]) == BASE_CPU_VOTE_SHA), 'Unexpected CPU vote driver'
    overlays[CPU_VOTE_SOURCE]=updated.encode()
    inputs.append(path)
    path=path.with_name(Path(CPU_VOTE_GUARD).name)
    updated=path.read_bytes()
    assert overlays[CPU_VOTE_GUARD] == updated or (
        digest(overlays[CPU_VOTE_GUARD]) == BASE_CPU_GUARD_SHA), 'Unexpected CPU vote guard'
    overlays[CPU_VOTE_GUARD]=updated
    inputs.append(path)
    path = ROOT/'device/huawei/lya/ack/cpufreq'/Path(CPU_VOTE_DT).name
    overlays[CPU_VOTE_DT] = path.read_bytes()
    inputs.append(path)
    name='drivers/soc/hisilicon/Makefile'
    overlays[name]+=b'\nobj-$(CONFIG_HUAWEI_LYA_THERMAL) += lya-thermal.o\n'
    name='drivers/soc/hisilicon/Kconfig'
    overlays[name]=replace_once(overlays[name].decode(), 'endmenu', '''config HUAWEI_LYA_THERMAL
\tbool "Mate20Pro shared-owner CPU/GPU/battery thermal zones"
\tdepends on THERMAL_OF && CPU_THERMAL && HUAWEI_LYA_BATTERY_POWER && HUAWEI_LYA_CPU_TEMP_OBSERVER && HUAWEI_LYA_USB_VOLTAGE
\thelp
\t  Publish the existing calibrated sensors through Linux thermal zones
\t  and cap all three CPU policies through upstream cpufreq cooling.
\t  Existing CPU/GPU emergency guards remain active.

config HUAWEI_LYA_GPU_THERMAL
\tbool "Mate20Pro guarded GPU thermal cooling"
\tdepends on HUAWEI_LYA_THERMAL && HUAWEI_LYA_GPU_RESOURCES && !HUAWEI_LYA_GPU_208_DIAG
\thelp
\t  Reference OPP votes through the existing firmware owner, with GPU
\t  and battery cooling maps and independent sensor limits.

endmenu''').encode()
    name='arch/arm64/boot/dts/hisilicon/kirin980-lya-ufs-native.dts'
    overlays[name]+=b'\n/include/ "kirin980-lya-thermal.dtsi"\n'
    if gpu:
        gpu_prepare(overlays, inputs)
    inputs.extend(prepare_board_ntc(overlays))
    if gpu_max_mhz:
        gpu_devfreq_prepare(overlays, inputs, gpu_max_mhz)
    if scene_aware:
        if not gpu or not gpu_max_mhz:
            raise ValueError('Stock scene-aware governor requires guarded GPU OPP scaling')
        source = ROOT/'device/huawei/lya/ack/gpu'/SCENE_AWARE_SOURCE
        overlays['drivers/devfreq/'+source.name] = source.read_bytes()
        overlays[DEVFREQ_MAKEFILE] += b'\nobj-y += governor_lya_scene_aware.o\n'
        inputs.extend((source, KERNEL/DEVFREQ_MAKEFILE))
    fragment=''.join('CONFIG_'+option+'=y\n' for option in OPTIONS)
    if foreground_sched:
        inputs.extend(prepare_foreground_sched(overlays))
        fragment += ''.join(f'CONFIG_{option}=y\n' for option in FOREGROUND_SCHED_OPTIONS)
    if core_idle:
        inputs.extend(prepare_core_idle(overlays, cluster_idle))
        fragment += ('CONFIG_CPU_IDLE=y\nCONFIG_ARM_PSCI_CPUIDLE=y\n'
                     'CONFIG_NO_HZ_IDLE=y\nCONFIG_CPU_IDLE_GOV_MENU=y\nCONFIG_ARM_TIMER_SP804=y\n')
    if stock_ipa:
        if not gpu or not gpu_max_mhz:
            raise ValueError('Stock IPA requires guarded GPU OPP scaling')
        inputs.extend(prepare_stock_ipa(overlays))
        fragment+=''.join('CONFIG_'+option+'=y\n' for option in IPA_OPTIONS)
    for domain, enabled in (('gpu', stock_gpu_cooling), ('cpu', stock_cpu_cooling)):
        if enabled:
            path = FILES / f'kirin980-lya-stock-{domain}-cooling.dtsi'
            overlays[str(Path(name).with_name(path.name))] = path.read_bytes()
            overlays[name] += f'\n/include/ "{path.name}"\n'.encode()
            inputs.append(path)
    if stock_gpu_smoothing:
        overlays[name] += b'\n&lya_gpu_power { huawei,stock-gpu-smoothing; };\n'
    fragment+=('CONFIG_THERMAL_EMULATION=y\n' if diagnostic else '# CONFIG_THERMAL_EMULATION is not set\n')
    fragment+=('CONFIG_HUAWEI_LYA_GPU_THERMAL=y\n' if gpu else '# CONFIG_HUAWEI_LYA_GPU_THERMAL is not set\n')
    return fragment, inputs


def stage(backup, diagnostic, gpu, gpu_max_mhz, stock_ipa=False, scene_aware=False,
          core_idle=False, cluster_idle=False, stock_gpu_cooling=False, stock_cpu_cooling=False,
          foreground_sched=False, stock_gpu_smoothing=False):
    if backup.exists():
        raise SystemExit('Thermal overlay backup already exists')
    paths = PATHS + (GPU_PATHS if gpu else ()) + (PANFROST_PATHS if gpu_max_mhz else ())
    if scene_aware:
        paths += (DEVFREQ_MAKEFILE,)
    if foreground_sched:
        paths += (SCHED_FAIR,)
    if core_idle:
        paths += (PSCI_IDLE, PSCI_FIRMWARE, ARM64_LINKER, ARM64_SLEEP, ARM64_SMP)
    if cluster_idle:
        paths += (PSCI_IDLE_KCONFIG,)
    overlays={name:(KERNEL/name).read_bytes() for name in paths}
    fragment,inputs=prepare(overlays, diagnostic, gpu, gpu_max_mhz, stock_ipa, scene_aware,
                            core_idle, cluster_idle, stock_gpu_cooling, stock_cpu_cooling,
                            foreground_sched, stock_gpu_smoothing)
    for name in overlays:
        path=KERNEL/name
        if path.is_symlink():
            raise SystemExit('Unexpected existing overlay path: '+name)
        if path.exists() and name not in paths:
            if name != ADC_HEADER or digest(path.read_bytes()) not in (
                    BASE_ADC_HEADER_SHA, digest(overlays[name])):
                raise SystemExit('Unexpected existing overlay path: '+name)
    backup.mkdir(mode=0o700, parents=True)
    manifest={'files':{}, 'inputs':{str(p.relative_to(ROOT)):digest(p.read_bytes()) for p in inputs},
              'settings':{'thermal_emulation_diagnostic':diagnostic, 'gpu_frequency_cooling':gpu,
                          'gpu_max_mhz':gpu_max_mhz, 'stock_foreground_ipa':stock_ipa,
                          'stock_gpu_cooling':stock_gpu_cooling,
                          'stock_gpu_smoothing':stock_gpu_smoothing,
                          'stock_cpu_cooling':stock_cpu_cooling,
                          'foreground_sched':foreground_sched,
                          'scene_aware_governor':scene_aware, 'core_idle_trial':core_idle,
                          'cluster_idle_trial':cluster_idle},
              'fragment':fragment}
    for name,data in overlays.items():
        path=KERNEL/name
        old=path.read_bytes() if path.exists() else None
        if old is not None:
            saved=backup/name
            saved.parent.mkdir(parents=True,exist_ok=True)
            saved.write_bytes(old)
        manifest['files'][name]={'before':digest(old) if old is not None else None,'staged':digest(data)}
    (backup/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    for name,data in overlays.items():
        (KERNEL/name).write_bytes(data)
    print('UNIFIED_THERMAL_OVERLAY_STAGED',flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=('stage','restore'))
    parser.add_argument('backup',type=Path)
    parser.add_argument('--diagnostic',action='store_true')
    parser.add_argument('--gpu',action='store_true')
    parser.add_argument('--gpu-max-mhz', type=int, choices=GPU_OPPS_MHZ[1:])
    parser.add_argument('--stock-ipa', action='store_true')
    parser.add_argument('--stock-gpu-cooling', action='store_true')
    parser.add_argument('--stock-gpu-smoothing', action='store_true')
    parser.add_argument('--stock-cpu-cooling', action='store_true')
    parser.add_argument('--foreground-sched', action='store_true')
    parser.add_argument('--scene-aware', action='store_true')
    parser.add_argument('--core-idle', action='store_true')
    parser.add_argument('--cluster-idle', action='store_true')
    args=parser.parse_args()
    if not args.backup.resolve().is_relative_to(ROOT/'work'):
        parser.error('Backup must be inside work/')
    if args.action=='stage':
        if args.gpu_max_mhz and not args.gpu:
            parser.error('--gpu-max-mhz requires GPU thermal cooling')
        if args.stock_ipa and not args.gpu_max_mhz:
            parser.error('--stock-ipa requires --gpu-max-mhz')
        if args.stock_gpu_cooling and (not args.stock_ipa or args.diagnostic):
            parser.error('--stock-gpu-cooling requires --stock-ipa and real temperatures')
        if args.stock_cpu_cooling and not args.stock_gpu_cooling:
            parser.error('--stock-cpu-cooling requires --stock-gpu-cooling')
        if args.stock_gpu_smoothing and not args.stock_gpu_cooling:
            parser.error('--stock-gpu-smoothing requires --stock-gpu-cooling')
        if args.scene_aware and not args.gpu_max_mhz:
            parser.error('--scene-aware requires --gpu-max-mhz')
        if args.cluster_idle and not args.core_idle:
            parser.error('--cluster-idle requires --core-idle')
        stage(args.backup, args.diagnostic, args.gpu, args.gpu_max_mhz,
              args.stock_ipa, args.scene_aware, args.core_idle, args.cluster_idle,
              args.stock_gpu_cooling, args.stock_cpu_cooling, args.foreground_sched,
              args.stock_gpu_smoothing)
    else:
        restore(args.backup)


if __name__=='__main__':
    main()
