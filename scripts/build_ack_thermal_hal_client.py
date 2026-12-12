#!/usr/bin/env python3
"""Build a real Binder query/callback client against the pinned HAL's generated API."""
import argparse,hashlib,json,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--revision',type=int,choices=[1,2],default=1)
args=parser.parse_args()
suffix='' if args.revision==1 else '-v'+str(args.revision)
OUT=ROOT/('work/ack-thermal-hal-v'+str(args.revision))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
build=json.loads((ROOT/('reports/ack-thermal-hal-build'+suffix+'.json')).read_text())
for path,digest in build['inputs'].items():assert sha(ROOT/path)==digest,path
command=next(c for c in build['commands'] if '-c' in c)
flags=command[:command.index('-c')]
source=ROOT/'scripts/tests/ack-thermal-hal-client.cpp';obj=OUT/'client.o';binary=OUT/'lya-thermal-hal-client'
compile_cmd=[*flags,'-c',str(source),'-o',str(obj)];subprocess.run(compile_cmd,check=True)
objects=[str(OUT/(str(i)+'.o'))for i in range(len(list((OUT/'generated').rglob('*.cpp'))))]
product=ROOT/'work/out-vanilla/target/product/lya/system/lib64'
link_cmd=[*flags,'-fuse-ld=lld',*objects,str(obj),'-L'+str(product),'-Wl,-rpath-link,'+str(product),'-lbinder_ndk','-llog','-o',str(binary)]
subprocess.run(link_cmd,check=True)
report={'status':'real_binder_thermal_query_callback_client_built','device_tested':False,'binary':str(binary.relative_to(ROOT)),'binary_sha256':sha(binary),
        'commands':[compile_cmd,link_cmd],'inputs':{str(p.relative_to(ROOT)):sha(p)for p in [Path(__file__).resolve(),source,ROOT/('reports/ack-thermal-hal-build'+suffix+'.json')]}}
(ROOT/('reports/ack-thermal-hal-client-build'+suffix+'.json')).write_text(json.dumps(report,indent=2)+'\n');print('THERMAL_BINDER_CLIENT_BUILT',sha(binary))
