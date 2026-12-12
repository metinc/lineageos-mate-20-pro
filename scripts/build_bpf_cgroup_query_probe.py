#!/usr/bin/env python3
"""Build isolated cgroup-query fixtures; never deploy or run them."""
import datetime
import hashlib
import json
import re
from pathlib import Path
import subprocess
ROOT=Path(__file__).resolve().parents[1]
def main():
 stamp=datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S.%fZ');run=ROOT/'work/kernel-bpf-query/probe'/stamp;inc=run/'include/linux';inc.mkdir(parents=True)
 source=ROOT/'tests/kernel/bpf_cgroup_query_probe.c';frozen=run/source.name;frozen.write_bytes(source.read_bytes());header=ROOT/'work/kernel-screen-log/kernel/source/include/uapi/linux/bpf.h';(inc/'bpf.h').write_bytes(header.read_bytes())
 clang=ROOT/'work/android/prebuilts/clang/host/linux-x86/clang-r596125/bin/clang';uapi=ROOT/'work/android/bionic/libc/kernel/uapi';variants={};sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
 flags_header=uapi/'asm-arm64/asm/fcntl.h';directory_flag=re.search(r'^#define O_DIRECTORY (0[0-7]+)$',flags_header.read_text(),re.M)[1];assert int(directory_flag,8)==0x4000
 for mode,jit in [('interpreter',0),('jit',1),('hardened',1)]:
  binary=run/('cgroup-query-'+mode+'-arm64');argv=[str(clang),'--target=aarch64-linux-android','-fuse-ld=lld','-std=gnu11','-Oz','-Wall','-Wextra','-Werror','-static','-nostdlib','-nostdinc','-ffreestanding','-fno-builtin','-fno-stack-protector','-fno-pie','-Wl,-no-pie,-e,_start,--build-id=none','-I'+str(inc.parent),'-I'+str(uapi/'asm-arm64'),'-I'+str(uapi),'-DQUERY_O_DIRECTORY='+directory_flag,'-DEXPECT_JIT='+str(jit),str(frozen),'-o',str(binary)];subprocess.run(argv,check=True)
  variants[mode]={'path':str(binary.relative_to(ROOT)),'binary_sha256':sha(binary),'expect_jit':jit,'expect_harden':2 if mode=='hardened' else 0,'argv':argv}
 report={'status':'cross_compiled_not_executed','source':str(source.relative_to(ROOT)),'source_sha256':sha(source),'frozen_source':str(frozen.relative_to(ROOT)),'header_sha256':sha(header),'open_flags_header_sha256':sha(flags_header),'target_O_DIRECTORY':int(directory_flag,8),'variants':variants,'scope':'Only exclusively created empty test cgroups; no task migration, no traffic, no root-cgroup attach/detach. Runner must remove owned directories and restore sysctls even on failure.'};payload=json.dumps(report,indent=2)+'\n';(run/'report.json').write_text(payload);(ROOT/'reports/kernel-bpf-query-probe.json').write_text(payload);print('CGROUP_QUERY_PROBES_BUILT')
if __name__=='__main__':main()
