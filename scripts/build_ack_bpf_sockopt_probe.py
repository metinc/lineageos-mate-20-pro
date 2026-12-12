#!/usr/bin/env python3
"""Build the owned-cgroup socket contract probe; no device action."""
from pathlib import Path
import json
import subprocess
from build_ack_bpf_probe import ROOT, BASE, sha, elf_info


def main():
    out=BASE/'bpf-sockopt-probe'
    out.mkdir(exist_ok=True)
    source=ROOT/'device/huawei/lya/ack/runtime/bpf-sockopt-probe.c'
    compiler=BASE/'prebuilts/clang/host/linux-x86/clang-r584948c/bin/clang'
    binary=out/'lya-bpf-sockopt-probe';deps=out/'probe.d'
    command=[str(compiler),'--target=aarch64-linux-gnu','-O2','-Wall','-Wextra','-Werror',
             '-ffreestanding','-fno-builtin','-fno-stack-protector','-nostdlib','-static','-fuse-ld=lld',
             '-Wl,--build-id=none,-e,_start,-z,noexecstack,-z,max-page-size=4096',
             '-MD','-MF',str(deps),'-I'+str(BASE/'android-boot/primitives/uapi/include'),
             str(source),'-o',str(binary)]
    subprocess.run(command,check=True)
    info=elf_info(binary);assert not info['needed'] and not info['interpreter']
    headers=[Path(p).resolve() for p in deps.read_text().replace('\\\n',' ').split(':',1)[1].split()]
    client_source=source.with_name('bpf-sockopt-client.c')
    client=out/'lya-bpf-sockopt-client';client_deps=out/'client.d'
    client_command=[x.replace(str(source),str(client_source)).replace(str(binary),str(client)).replace(str(deps),str(client_deps)) for x in command]
    subprocess.run(client_command,check=True)
    client_info=elf_info(client);assert not client_info['needed'] and not client_info['interpreter']
    headers += [Path(p).resolve() for p in client_deps.read_text().replace('\\\n',' ').split(':',1)[1].split()]
    reference=ROOT/'work/android/packages/modules/Connectivity/bpf/netd/BpfHandler.cpp'
    storage=ROOT/'work/android/packages/modules/Connectivity/bpf/progs/netd.h'
    options=ROOT/'work/android/packages/modules/Connectivity/bpf/progs/include/internal_net_api.h'
    assert 'static void getsockoptTest()' in reference.read_text()
    assert 'STRUCT_SIZE(SkStorageValue, 8 + 4 + 4 + 8 + 40 + 32 + 32)' in storage.read_text()
    assert 'SO_ANDROID_BASE = 0xAD01D00,' in options.read_text()
    inputs=[Path(__file__),ROOT/'scripts/build_ack_bpf_probe.py',source,client_source,compiler,reference,storage,options,*headers]
    report=dict(status='static_arm64_owned_cgroup_sockopt_probe_built_not_runtime_verified',
                binary=dict(path=str(binary.relative_to(ROOT)),sha256=sha(binary),bytes=binary.stat().st_size,elf=info),
                client=dict(path=str(client.relative_to(ROOT)),sha256=sha(client),bytes=client.stat().st_size,elf=client_info),
                client_compile_command=client_command,
                inputs={str(p.relative_to(ROOT)):sha(p) for p in inputs},compile_command=command,
                scope='Owned child cgroup only: socket storage creation and lookup, real IPv6 UDP socket, '
                      '8-byte custom getsockopt reply and 7-byte EINVAL rejection, detach/move/unmount cleanup. '
                      'No connections, packets or pinned programs. PID1 mode is for isolated QEMU and powers it off.')
    (ROOT/'reports/kernel-ack-bpf-sockopt-probe-build.json').write_text(json.dumps(report,indent=2)+'\n')
    print(report['binary'])


if __name__=='__main__':main()
