#!/usr/bin/env python3
"""Include HI6403 speaker playback and microphone capture in the unified kernel."""
import hashlib
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AUDIO = ROOT / 'device/huawei/lya/ack/audio'


def apply(data, kernel):
    if os.environ.get('LYA_SPEAKER', '1') != '1':
        return
    inputs = json.loads((AUDIO / 'inputs.json').read_text())
    for name, sha in inputs.items():
        if hashlib.sha256((ROOT / name).read_bytes()).hexdigest() != sha:
            raise RuntimeError('Audio reference input changed: ' + name)
    base = 'drivers/soc/hisilicon/'
    for path in AUDIO.iterdir():
        if path.suffix in ('.c', '.h', '.inc'):
            data[base + path.name] = path.read_bytes()
    for name in inputs:
        path = ROOT / name
        if path.name in ('csmi.c', 'cps_bm.c'):
            data[base + 'lya-speaker-' + path.name] = path.read_bytes()
        elif path.suffix == '.h':
            data[base + path.name] = path.read_bytes()
    name = base + 'Makefile'
    data[name] = data.get(name, (kernel / name).read_bytes()) + b'\nobj-y += lya-speaker.o lya-speaker-csmi.o lya-speaker-cps_bm.o\n'
    if os.environ.get('LYA_FRAMEWORK_AUDIO') == '1':
        data[name] += b'CFLAGS_lya-speaker.o += -DLYA_FRAMEWORK_AUDIO=1\n'
    name = 'arch/arm64/boot/dts/hisilicon/kirin980-lya-ufs-native.dts'
    hifi = b''
    if os.environ.get('LYA_CELLULAR_SOURCE_PROBE'):
        hifi = (b'memory-region = <&{/reserved-memory/hifi-data@2e980000}>; '
                b'receiver-reset-gpios = <&lya_wifi_gpio32 1 0>; '
                b'pinctrl-names = "default"; pinctrl-0 = <&lya_receiver_reset_mux>;')
        data[name] += (b'\n&lya_wifi_mux31_33 { lya_receiver_reset_mux: receiver-reset-pins '
                       b'{ pinctrl-single,pins = <0x14 0>; }; };\n')
    data[name] += (b'\n/ { lya-speaker { compatible = "huawei,lya-speaker"; '
                   b'hisilicon,pmic = <&{/spmi/pmic@9}>; interrupts = <0 150 4>; '
                   + hifi + b' }; };\n')
