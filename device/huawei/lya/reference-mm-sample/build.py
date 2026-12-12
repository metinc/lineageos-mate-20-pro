#!/usr/bin/env python3
"""Build/sign read-only reference sampler in private output metadata; no device access."""
import datetime,fcntl,hashlib,json,re,shutil,struct,subprocess,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
ROOT=next(p for p in HERE.parents if (p/'scripts/prepare_reference_boot_capture.py').is_file())
sys.path.insert(0,str(ROOT/'scripts'))
from prepare_reference_boot_capture import check_compiler_plugins
NAME='lya_reference_mm_sample'
SOURCE=ROOT/'work/kernel-reference-capture/kernel/source'
BUILD=ROOT/'work/kernel-reference-capture/out'
ALIAS=Path('/tmp/lyaref')
BASE=ROOT/'artifacts/kernel-reference-capture-8a541816a60aa78303e3351284b20371c2662b997d2be3dd24ddd6e043248689'
MAGIC=b'~Module signature appended~\n'
def sha(p):
 with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def require(v,msg):
 if not v:raise RuntimeError(msg)
def output(argv):return subprocess.check_output(argv,text=True,stderr=subprocess.PIPE)
def flags(p):
 command=p.read_text().splitlines()[0]
 return sorted(re.findall(r'-fplugin(?:-arg-[^=\s]+)?=[^\s;]+|-fplugin-arg-[^\s;]+|-D(?:RANDSTRUCT|STRUCTLEAK)_PLUGIN',command))
def metadata_tree(base):
 # Metadata inventory detects unintended creations/removals/rewrites of the old tree.
 records=[]
 for p in sorted(base.rglob('*')):
  st=p.lstat();records.append((str(p.relative_to(base)),st.st_mode,st.st_size,st.st_mtime_ns))
 return hashlib.sha256(json.dumps(records,separators=(',',':')).encode()).hexdigest(),len(records)
def main():
 lock=(HERE/'build.lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
 stamp=datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S.%fZ')
 run=HERE/'runs'/stamp;mod=run/'module';out=run/'out';mod.mkdir(parents=True);out.mkdir()
 report={'status':'started','phone_operations':0,'module_load_tested':False,'run':str(run.relative_to(ROOT)),'proc_path':'/proc/lya_reference_mm','proc_mode':'0400','builder_sha256':sha(Path(__file__))}
 def save():
  text=json.dumps(report,indent=2)+'\n';(run/'report.json').write_text(text);(HERE/'report.json').write_text(text)
 try:
  require(ALIAS.resolve()==SOURCE.resolve(),'Wrong reference source alias')
  baseline=json.loads((BASE/'manifest.json').read_text())
  for name,p in {'.config':BUILD/'.config','Module.symvers':BUILD/'Module.symvers','Image':BUILD/'arch/arm64/boot/Image','kernel.img':BASE/'kernel.img'}.items():
   require(sha(p)==baseline['files'][name]['sha256'],'Exact reference identity differs: '+name)
  report['reference_manifest']={'path':str((BASE/'manifest.json').relative_to(ROOT)),'sha256':sha(BASE/'manifest.json')}
  report['reference_kernel_sha256']=baseline['files']['kernel.img']['sha256']
  config=(BUILD/'.config').read_text()
  for setting in ['CONFIG_MODULES=y','CONFIG_MODULE_UNLOAD=y','CONFIG_MODULE_SIG=y','CONFIG_MODULE_SIG_FORCE=y','CONFIG_MODULE_SIG_SHA512=y','CONFIG_MODVERSIONS=y','CONFIG_GCC_PLUGIN_RANDSTRUCT=y','CONFIG_GCC_PLUGIN_RANDSTRUCT_PERFORMANCE=y','CONFIG_GCC_PLUGIN_RANDSTRUCT_OPERATIONS=y','CONFIG_GCC_PLUGIN_STRUCTLEAK=y','# CONFIG_HUAWEI_CFI is not set']:
   require(setting in config.splitlines(),'Missing retained ABI setting: '+setting)
  require(not re.search(r'^CONFIG_(?:CFI|SHADOW_CALL_STACK|SCS)=y$',config,re.M),'Unexpected CFI/SCS ABI')
  report['compiler_plugins']=check_compiler_plugins(BUILD)
  report['abi']={'config_sha256':sha(BUILD/'.config'),'symvers_sha256':sha(BUILD/'Module.symvers'),'huawei_cfi':False,'shadow_call_stack':False,'randstruct_operations':True,'randstruct_performance':True,'structleak':True,'forced_sha512_module_signing':True}
  protected=[BUILD/'.config',BUILD/'Module.symvers',BUILD/'arch/arm64/boot/Image',BUILD/'include/generated/autoconf.h',BUILD/'include/generated/utsrelease.h',BUILD/'arch/arm64/kernel/.setup.o.cmd',SOURCE/'randomize_layout_seed',SOURCE/'Makefile',SOURCE/'include/linux/mm_types.h',SOURCE/'include/linux/sched.h',SOURCE/'include/linux/fs.h',SOURCE/'include/linux/proc_fs.h',SOURCE/'include/linux/seq_file.h',SOURCE/'arch/arm64/include/asm/mmu.h',SOURCE/'arch/arm64/include/asm/sysreg.h',SOURCE/'arch/arm64/include/asm/memory.h']
  before={str(p.relative_to(ROOT)):sha(p) for p in protected}
  old_inventory={str(p.relative_to(ROOT)):metadata_tree(p) for p in [SOURCE,BUILD]}
  report['protected_inputs_before']=before
  # Independent writable copies: no hardlinks or writes into the old output.
  for relative in ['include','scripts','arch/arm64/include']:
   shutil.copytree(BUILD/relative,out/relative)
  for relative in ['.config','Module.symvers','Makefile']:
   shutil.copy2(BUILD/relative,out/relative)
  shutil.copy2(HERE/(NAME+'.c'),mod/(NAME+'.c'));shutil.copy2(HERE/'Makefile',mod/'Makefile')
  report['module_source_sha256']=sha(mod/(NAME+'.c'));report['module_makefile_sha256']=sha(mod/'Makefile')
  toolchain=ROOT/'work/kernel-experimental/toolchain-review/bin'
  report['toolchain']={str(p.relative_to(ROOT)):sha(p.resolve()) for p in [toolchain/'aarch64-linux-gnu-gcc',toolchain/'aarch64-linux-gnu-ld',toolchain/'aarch64-linux-gnu-objdump']}
  argv=['make','-C',str(out),'-I'+str(ALIAS),'-f',str(ALIAS/'Makefile'),'KBUILD_SRC='+str(ALIAS),'ARCH=arm64','TARGET_BOARD_PLATFORM=kirin980','TARGET_BUILD_VARIANT=user','choose_variant_modem=user','CROSS_COMPILE='+str(toolchain/'aarch64-linux-gnu-'),'PYTHON2='+str(toolchain/'python2'),'M='+str(mod),'-j2','modules']
  report['build_command']=argv;save()
  with (run/'build.log').open('w') as log:done=subprocess.run(argv,stdout=log,stderr=subprocess.STDOUT)
  require(done.returncode==0,'External module build failed; see private build.log')
  log=(run/'build.log').read_text();require('warning:' not in log,'Compiler warning in sampler module')
  require(flags(mod/('.'+NAME+'.o.cmd'))==flags(BUILD/'arch/arm64/kernel/.setup.o.cmd'),'Kernel/module plugin arguments differ')
  report['matching_plugin_flags_digest']=hashlib.sha256(json.dumps(flags(mod/('.'+NAME+'.o.cmd'))).encode()).hexdigest()
  report['plugin_option_values_logged']=False
  unsigned=mod/(NAME+'.ko');data=unsigned.read_bytes()
  require(data[:6]==b'\x7fELF\x02\x01' and struct.unpack_from('<HH',data,16)==(1,183),'Not AArch64 ELF64 ET_REL')
  exports={}
  for line in (BUILD/'Module.symvers').read_text().splitlines():
   crc,name,provider,*_=line.split();exports[name]=int(crc,16)
  versions={}
  for line in output(['modprobe','--show-modversions',str(unsigned)]).splitlines():
   crc,name=line.split();require(name not in versions,'Duplicate CRC');versions[name]=int(crc,16)
  required=set()
  for line in output(['readelf','--wide','--symbols',str(unsigned)]).splitlines():
   f=line.split()
   if len(f)==8 and f[6]=='UND' and f[4]=='GLOBAL':required.add(f[7])
  require('module_layout' in versions and not(required-versions.keys()),'Unversioned module imports')
  require(all(exports.get(n)==v for n,v in versions.items()),'Kernel import CRC mismatch')
  forbidden={'__arm_smccc_smc','__arm_smccc_hvc','hisi_hvc','hhee_fn_smc','kallsyms_lookup_name','register_kprobe','register_kretprobe','apply_to_page_range'}
  require(not(required&forbidden),'Forbidden privileged operation import')
  report['import_crcs']={n:f'0x{v:08x}' for n,v in sorted(versions.items())};report['global_imports']=sorted(required)
  report['vermagic']=output(['modinfo','-F','vermagic',str(unsigned)]).strip()
  release=re.search(r'"([^"]+)"',(BUILD/'include/generated/utsrelease.h').read_text())[1]
  require(report['vermagic'].split()[0]==release and output(['modinfo','-F','license',str(unsigned)]).strip()=='GPL','Release/license mismatch')
  dis=output([str(toolchain/'aarch64-linux-gnu-objdump'),'-dr',str(unsigned)]);(run/'disassembly.txt').write_text(dis)
  require(not re.search(r'^\s*[0-9a-f]+:\s+[0-9a-f]{8}\s+(?:msr|hvc|smc|tlbi|dc|ic|at|dsb|isb)\b',dis,re.M),'Module unexpectedly writes/controls architectural state')
  mrs=set(x.lower() for x in re.findall(r'\bmrs\s+x[0-9]+,\s*([^\s;]+)',dis))
  expected={'currentel','ttbr0_el1','ttbr1_el1','tcr_el1','sctlr_el1','contextidr_el1','midr_el1','id_aa64mmfr0_el1','id_aa64mmfr2_el1'}
  require(expected<=mrs,'Missing expected compiled MRS register read')
  report['compiled_mrs_registers']=sorted(mrs);report['no_msr_hvc_smc_tlbi_cache_or_control_barriers']=True
  key_match=re.search(r'^CONFIG_MODULE_SIG_KEY="([^"]+)"$',config,re.M);require(key_match is not None,'Signing key path absent')
  key=Path(key_match[1]);require(key==ROOT/'work/kernel-experimental/keys/module-signing.pem' and key.is_file(),'Unexpected/unavailable existing signing key')
  cert=ROOT/'artifacts/kernel-diag-20261108/module-signing.crt';require(b'PRIVATE KEY' not in cert.read_bytes(),'Expected public certificate only')
  der=subprocess.check_output(['openssl','x509','-in',str(cert),'-outform','DER']);require(der in (BUILD/'arch/arm64/boot/Image').read_bytes(),'Signer certificate absent from exact reference kernel')
  signed=run/(NAME+'.ko');shutil.copy2(unsigned,signed)
  subprocess.run([str(out/'scripts/sign-file'),'sha512',str(key),str(cert),str(signed)],check=True)
  data=signed.read_bytes();require(data.endswith(MAGIC),'No module signature trailer')
  algo,hashid,ident,signer,keyid,padding,length=struct.unpack('>BBBBB3sI',data[-40:-28])
  require((algo,hashid,ident,signer,keyid,padding)==(0,0,2,0,0,b'\0\0\0') and 0<length<len(data)-40,'Invalid signature header')
  content=run/'signed-content.bin';sig=run/'signature.der';content.write_bytes(data[:-40-length]);sig.write_bytes(data[-40-length:-40]);require(content.read_bytes()==unsigned.read_bytes(),'Signing altered ELF')
  verify=subprocess.run(['openssl','cms','-verify','-binary','-inform','DER','-in',str(sig),'-content',str(content),'-nointern','-certfile',str(cert),'-noverify','-out','/dev/null'],capture_output=True,text=True)
  require(verify.returncode==0,'Module signature verification failed')
  require({str(p.relative_to(ROOT)):sha(p) for p in protected}==before,'Protected old source/output changed')
  require({str(p.relative_to(ROOT)):metadata_tree(p) for p in [SOURCE,BUILD]}==old_inventory,'Old source/output tree metadata changed')
  report.update(status='signed_reference_mm_sampler_checks_passed',signed_module=str(signed.relative_to(ROOT)),signed_module_sha256=sha(signed),signed_module_bytes=signed.stat().st_size,signature_verified=True,signer_certificate_sha256=hashlib.sha256(der).hexdigest(),certificate_in_exact_reference_kernel=True,reference_trees_metadata_unchanged=True,protected_inputs_unchanged=True,private_key_copied_or_printed=False,isolated_output_metadata_used=True,build_log_sha256=sha(run/'build.log'),disassembly_sha256=sha(run/'disassembly.txt'),limits=['Build, CRC, plugin ABI, static-instruction and signature verification only; no module/device execution performed.','preempt_disable pins the reader task/CPU, not interrupts or concurrent shared-mm ASID rollover on another CPU; raw before/after context IDs remain authoritative.','Module loading uses ordinary vendor loader hooks; the sampler itself has no MSR/HVC/SMC or page-table modifications.'])
  save();print(json.dumps({k:report[k] for k in ['status','signed_module','signed_module_sha256','proc_path','reference_trees_metadata_unchanged']},indent=2))
 except Exception as e:
  report.update(status='failed',error=str(e));save();raise
if __name__=='__main__':main()
