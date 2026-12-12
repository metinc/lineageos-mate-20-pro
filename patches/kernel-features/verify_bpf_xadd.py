#!/usr/bin/env python3
"""Execute real ARM64 legacy-XADD emitters and encoders under userspace QEMU."""
import datetime
import hashlib
import json
from pathlib import Path
import shlex
import struct
import subprocess

ROOT=Path(__file__).resolve().parents[2]
SOURCE=ROOT/'work/kernel-screen-log/kernel/source'
BUILD=ROOT/'work/kernel-screen-log/out'
WORK=ROOT/'work/kernel-bpf-xadd/host-tests'
REPORT=ROOT/'reports/kernel-bpf-xadd-host-tests.json'
PATHS=['arch/arm64/net/bpf_jit_comp.c','arch/arm64/net/bpf_jit.h',
       'arch/arm64/kernel/insn.c','arch/arm64/include/asm/insn.h']
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()

def logged(argv,name,cwd=None):
 r=subprocess.run(argv,cwd=cwd,capture_output=True,timeout=120)
 (WORK/(name+'.log')).write_bytes(r.stdout+r.stderr)
 if r.returncode:raise RuntimeError(f'{name} failed ({r.returncode}); see {WORK/(name+".log")}')
 return r

def main():
 WORK.mkdir(parents=True,exist_ok=True)
 hashes={p:sha(SOURCE/p) for p in PATHS}
 text=(SOURCE/PATHS[0]).read_text()
 excerpt=text[:text.index('\nstatic int build_body(')]
 (WORK/'actual-emitter-prefix.c').write_text(excerpt)
 recipe=ROOT/'work/kernel-bpf-xadd/baseline-insn.o.cmd'
 original=shlex.split(recipe.read_text().splitlines()[0].split(':=',1)[1])
 assert original[-1].endswith('/arch/arm64/kernel/insn.c')
 commands=[]
 def compile_file(source,label):
  cmd=[a for a in original if not a.startswith('-Wp,-MD,')]
  cmd[-1]=str(source);cmd[cmd.index('-o')+1]=str(WORK/(label+'.o'))
  cmd+=['-ffunction-sections','-fdata-sections','-fno-builtin','-I'+str(SOURCE/'arch/arm64/net')]
  commands.append(cmd);logged(cmd,label+'-compile',BUILD)
  return WORK/(label+'.o')
 encoder=compile_file(SOURCE/PATHS[2],'actual-insn-generators')
 asm=ROOT/'tests/xadd_invoke.S';harness=ROOT/'tests/xadd_harness.c'
 cmd=[original[0],'-c',str(asm),'-o',str(WORK/'invoke.o')];commands.append(cmd);logged(cmd,'invoke-compile')
 def build_and_run(body,label):
  p=WORK/(label+'.c');p.write_text(body+'\n'+harness.read_text())
  obj=compile_file(p,label);binary=WORK/(label+'-qemu')
  cmd=[original[0],'-nostdlib','-static','-Wl,--gc-sections','-Wl,-e,_start','-Wl,--build-id=none',str(obj),str(encoder),str(WORK/'invoke.o'),'-o',str(binary)]
  commands.append(cmd);logged(cmd,label+'-link')
  result=subprocess.run(['qemu-aarch64',str(binary)],capture_output=True,timeout=120)
  (WORK/(label+'.stdout.bin')).write_bytes(result.stdout)
  (WORK/(label+'.stderr.log')).write_bytes(result.stderr)
  return result,binary
 result,binary=build_and_run(excerpt,'actual')
 if result.returncode:
  detail=struct.unpack('<4Q',result.stdout[-32:]) if len(result.stdout)>=32 else []
  raise RuntimeError(f'Actual QEMU failed {result.returncode}, tail={detail}, stderr={result.stderr!r}')
 data=result.stdout;at=0;cases=[];images=set();summary=None
 while at<len(data):
  tag,=struct.unpack_from('<Q',data,at)
  if tag==0x5841444450415353:
   vals=struct.unpack_from('<7Q',data,at);at+=56
   summary=dict(zip(['assertions','executions','forced_retry_executions','encoder_words_checked','diagnostics','sizeof_bpf_prog'],vals[1:]));break
  assert tag==0x5841444443415345,hex(tag)
  vals=struct.unpack_from('<10Q',data,at);at+=80
  image=data[at:at+vals[7]*4];at+=vals[7]*4;images.add(image)
  cases.append({'number':vals[1],'width':64 if vals[2] else 32,'dst':vals[3],'src':vals[4],
                'signed_offset':struct.unpack('<q',struct.pack('<Q',vals[5]))[0],
                'forced_retry':bool(vals[6]),'emitted_instructions':vals[7],
                'source_value':hex(vals[8]),'expected_and_observed':hex(vals[9]),
                'emitted_code_sha256':hashlib.sha256(image).hexdigest()})
 assert summary and at==len(data)
 assert summary['executions']==len(cases)==1944
 assert summary['forced_retry_executions']==972
 assert summary['encoder_words_checked']==135168
 # Mutations affect isolated test copies only. Architectural golden checks run
 # before execution, so wrong retry/alias/width instructions are never entered.
 mutations=[]
 substitutions=[
  ('wrong_data_width','const bool isdw = BPF_SIZE(code) == BPF_DW;','const bool isdw = true;'),
  ('wrong_retry_target','jmp_offset = -3;','jmp_offset = -2;'),
  ('aliased_store_status','emit(A64_STXR(isdw, tmp2, reg, tmp3), ctx);','emit(A64_STXR(isdw, tmp2, reg, tmp2), ctx);'),
  ('modern_imm_accepted','if (imm)\n\t\t\treturn -EINVAL;','if (0)\n\t\t\treturn -EINVAL;')]
 for label,old,new in substitutions:
  assert excerpt.count(old)==1,(label,excerpt.count(old))
  m,b=build_and_run(excerpt.replace(old,new),label)
  assert m.returncode==1 and len(m.stdout)>=32,(label,m.returncode,m.stderr)
  fail=struct.unpack('<4Q',m.stdout[-32:]);assert fail[0]==0x584144444641494c
  mutations.append({'name':label,'detected':True,'exit_code':m.returncode,'failure_line':fail[1],
                    'assertion':fail[2],'executions_before_detection':fail[3],'binary_sha256':sha(b)})
 # Assert scope preservation with exact source functions, not just hashes of
 # unrelated test files. No compiler publication or verifier code is stubbed
 # as evidence of kernel execution in this test.
 import importlib.util
 spec=importlib.util.spec_from_file_location('hhee_checks',ROOT/'patches/kernel-features/verify_bpf_jit_hhee.py')
 funcs=importlib.util.module_from_spec(spec);spec.loader.exec_module(funcs)
 before=(ROOT/'work/kernel-bpf-xadd/before'/PATHS[0]).read_text()
 preserved=['emit_bpf_tail_call','build_prologue','build_epilogue','build_body','validate_code','bpf_int_jit_compile']
 assert all(funcs.function(text,n)==funcs.function(before,n) for n in preserved)
 unchanged=all(sha(SOURCE/p)==v for p,v in hashes.items());assert unchanged
 report={'status':'host_xadd_checks_passed','tested_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),
  'source_sha256':hashes,'sources_unchanged':unchanged,'config_sha256':sha(BUILD/'.config'),
  'method':'Actual complete JIT prefix through build_insn and complete insn.c compiled with saved real kernel compiler flags/headers/RANDSTRUCT; generated words executed under qemu-aarch64.',
  **summary,'qemu_returncode':result.returncode,'distinct_generated_fragments':len(images),
  'binary_sha256':sha(binary),'actual_output_sha256':sha(WORK/'actual.stdout.bin'),
  'extracted_emitter_sha256':sha(WORK/'actual-emitter-prefix.c'),
  'test_source_sha256':{str(p.relative_to(ROOT)):sha(p) for p in [Path(__file__).resolve(),harness,asm]},
  'compiler_command_file':str(recipe.relative_to(ROOT)),'compiler_command_file_sha256':sha(recipe),'compiler_argv':commands,
  'qemu_version':subprocess.check_output(['qemu-aarch64','--version'],text=True).splitlines()[0],
  'preserved_actual_functions':preserved,'mutations':mutations,'cases':cases,
  'coverage':['All 12 mapped source/destination registers, including synthetic source==destination, AX and FP; preserved x26 tailcall counter.',
   'Signed16 offset extremes, modulo32/64 arithmetic, upper32 source preservation, 128-byte independent canaries, identical sizing/emission.',
   'All 135168 legal EX encoder bit combinations including byte/half generator encodings, invalid enums/registers, explicit nonzero-imm rejection.',
   '972 normal whole-fragment executions and 972 forced-first-store-failure retries using unchanged generated instruction suffix after CLREX.'],
  'limitations':['Userspace QEMU, not real Kirin/HHEE/cache-maintenance or kernel verifier/map lifecycle testing.',
   'Only naturally aligned target accesses execute. Existing verifier alignment gaps are unchanged.',
   'Synthetic aliasing/AX/FP fixtures exercise emitter robustness; they do not claim verifier acceptance.',
   'Forced retry enters at STXR with poisoned temporary and precomputed address after CLREX; it proves the actual retry edge, not physical multicore contention.',
   'Encoder golden tests include architecturally constrained register aliases only as bit encodings; those combinations are never executed.']}
 REPORT.write_text(json.dumps(report,indent=2)+'\n')
 print(json.dumps({k:report[k] for k in ['status','assertions','executions','forced_retry_executions','encoder_words_checked','distinct_generated_fragments']},indent=2))
if __name__=='__main__':main()
