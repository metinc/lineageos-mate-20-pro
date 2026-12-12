#!/usr/bin/env python3
"""Prepare the EMUI 9 foreground power-allocation inputs without voltage votes."""
from pathlib import Path
import re
import struct

from collect_lya_usb_reference import fdt_nodes

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = ROOT / 'work/touch-battery-reference/live.dtb'
CPU_DT = 'arch/arm64/boot/dts/hisilicon/kirin980-lya-cpu-vote.dtsi'
SOC_DT = 'arch/arm64/boot/dts/hisilicon/kirin980-lya-ufs-native.dts'
IPA_DT = 'kirin980-lya-stock-ipa.dtsi'


def cpu_microwatts(frequency_hz, voltage_uv, coefficient):
    mhz, mv = frequency_hz // 1_000_000, voltage_uv // 1_000
    return coefficient * mhz * mv * mv // 1_000_000_000 * 1_000


def gpu_microwatts(frequency_hz, voltage_uv, coefficient):
    mhz, mv = frequency_hz // 1_000_000, voltage_uv // 1_000
    return coefficient * (mv * mv // 1_000) * mhz // 1_000_000 * 1_000


def emit_power(block, points, coefficient, calculate):
    def replace(match):
        prefix, frequency = match.group(0), int(match.group(1))
        if frequency not in points:
            raise ValueError(f'Stock power inputs unavailable for {frequency} Hz')
        return f'{prefix} opp-microwatt = <{calculate(frequency, points[frequency], coefficient)}>;'

    block, count = re.subn(r'opp-hz = /bits/ 64 <(\d+)>;', replace, block)
    if not count:
        raise ValueError('No ACK operating points in the selected table')
    return block


def prepare(overlays):
    nodes = fdt_nodes(REFERENCE.read_bytes())
    coefficients = nodes['/capacitances']
    cpu_caps = struct.unpack('>3I', coefficients['hisilicon,cluster_dyn_capacitance'])
    gpu_cap, = struct.unpack('>I', coefficients['hisilicon,gpu_dyn_capacitance'])
    cpu_text = overlays[CPU_DT].decode()
    for cluster, coefficient in enumerate(cpu_caps):
        base = f'/cpus/opp_table{cluster}/'
        points = {
            struct.unpack('>Q', data['opp-hz'])[0]: struct.unpack('>I', data['opp-microvolt'])[0]
            for name, data in nodes.items() if name.startswith(base)
        }
        pattern = rf'(lya_cpu_opp{cluster}: lya-cpu-opp-{cluster} \{{\n.*?\n    \}};)'
        cpu_text, count = re.subn(pattern, lambda m: emit_power(m[0], points, coefficient,
                                                              cpu_microwatts), cpu_text,
                                  flags=re.S)
        if count != 1:
            raise ValueError(f'Cannot locate ACK cluster {cluster} OPP table')
    overlays[CPU_DT] = cpu_text.encode()

    points = {khz * 1_000: voltage for khz, voltage in struct.iter_unpack(
        '>II', nodes['/mali@E82C0000']['operating-points'])}
    soc_text, count = re.subn(r'(lya_gpu_opps: opp-table-gpu \{\n.*?\n\t\};)',
                              lambda m: emit_power(m[0], points, gpu_cap, gpu_microwatts),
                              overlays[SOC_DT].decode(), flags=re.S)
    if count != 1:
        raise ValueError('Stock IPA requires the guarded GPU OPP table')
    overlays[SOC_DT] = (soc_text + f'\n/include/ "{IPA_DT}"\n').encode()
    dts = ROOT / 'device/huawei/lya/ack/thermal' / IPA_DT
    overlays[str(Path(SOC_DT).parent / IPA_DT)] = dts.read_bytes()
    return [Path(__file__).resolve(), REFERENCE, dts]
