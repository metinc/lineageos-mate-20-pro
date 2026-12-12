#!/usr/bin/env python3
"""Run the real socket contract syscalls on the pinned unmodified ACK in QEMU."""
from pathlib import Path
import argparse
import gzip
import json
import stat
import subprocess
from build_ack_bpf_probe import ROOT, BASE, sha
from prepare_ack_usb_initramfs import archive


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-keys',action='store_true')
    args=parser.parse_args()
    out=BASE/'bpf-sockopt-probe'
    spec_path=ROOT/'reports/kernel-ack-bpf-sockopt-probe-build.json'
    spec=json.loads(spec_path.read_text())
    for name,digest in spec['inputs'].items():assert sha(ROOT/name)==digest,name
    binary=ROOT/spec['binary']['path'];assert sha(binary)==spec['binary']['sha256']
    control_path=ROOT/'reports/kernel-ack-bpf-runtime-qemu.json'
    control=json.loads(control_path.read_text())['runs']['39']['result']
    target='lya_runtime_bpf_data_39_test' if args.data_keys else 'lya_runtime_bpf_39_test'
    kernel=BASE/'bazel-bin/devices/huawei/lya/runtime-bpf-test'/target/'Image'
    extra_inputs=[]
    if args.data_keys:
        image=kernel.read_bytes()
        config=gzip.decompress(image[image.index(b'IKCFG_ST')+8:image.index(b'IKCFG_ED')]).decode().splitlines()
        for setting in ['CONFIG_HUAWEI_LYA_HHEE_STATIC_KEYS_DATA=y','# CONFIG_JUMP_LABEL is not set',
                        '# CONFIG_HUAWEI_LYA_DIAG is not set']:
            assert setting in config,setting
        # Kconfig omits this dependent symbol entirely when DIAG=n.
        assert not any(line.startswith('CONFIG_HUAWEI_LYA_HHEE_JIT=') for line in config)
        manifest_path=BASE/'keymint-test-v14/kernel-inputs.json'
        manifest=json.loads(manifest_path.read_text())
        for name,digest in manifest['prepared_files'].items():assert sha(BASE/'keymint-kernel'/name)==digest,name
        extra_inputs=[manifest_path,ROOT/'device/huawei/lya/ack/runtime-bpf-test/BUILD.bazel',
                      ROOT/'device/huawei/lya/ack/runtime-bpf-test/runtime-data-keys.fragment']
    else:
        assert sha(kernel)==control['kernel_sha256']
    entries=[(name,stat.S_IFDIR|0o755,b'',0,0) for name in ['dev','proc','tmp']]
    entries += [('dev/console',stat.S_IFCHR|0o600,b'',5,1),
                ('init',stat.S_IFREG|0o755,binary.read_bytes(),0,0)]
    cpio=out/'sockopt-qemu.cpio';cpio.write_bytes(archive(entries))
    log=out/('qemu-data-keys.log' if args.data_keys else 'qemu.log')
    command=['qemu-system-aarch64','-machine','virt,dtb-randomness=off','-cpu','cortex-a76',
             '-m','2048','-nographic','-monitor','none','-net','none',
             '-kernel',str(kernel),'-initrd',str(cpio),
             '-append','console=ttyAMA0 rdinit=/init panic=-1']
    with log.open('wb') as stream:
        result=subprocess.run(command,stdin=subprocess.DEVNULL,stdout=stream,
                              stderr=subprocess.STDOUT,timeout=90)
    content=log.read_text(errors='replace')
    passed=result.returncode==0 and 'ACK_BPF_SOCKOPT_CONTRACT_RESULT=0' in content
    inputs=[Path(__file__),ROOT/'scripts/prepare_ack_usb_initramfs.py',spec_path,control_path,*extra_inputs]
    report=dict(status='qemu_owned_cgroup_socket_contract_passed' if passed else 'qemu_owned_cgroup_socket_contract_failed',
                data_static_keys=args.data_keys,
                physical_device_used=False,huawei_firmware_present=False,command=command,
                kernel_sha256=sha(kernel),cpio_sha256=sha(cpio),log_sha256=sha(log),
                probe_sha256=sha(binary),returncode=result.returncode,
                inputs={str(p.relative_to(ROOT)):sha(p) for p in inputs})
    report_name='kernel-ack-bpf-sockopt-data-keys-qemu.json' if args.data_keys else 'kernel-ack-bpf-sockopt-qemu.json'
    (ROOT/'reports'/report_name).write_text(json.dumps(report,indent=2)+'\n')
    for line in content.splitlines():
        if any(x in line for x in ['RESULT=','VALUE=','JIT_BYTES=','START_CGROUP=','LOAD_ERROR=']):print(line)
    assert passed,log


if __name__=='__main__':main()
