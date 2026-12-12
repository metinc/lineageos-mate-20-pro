#!/usr/bin/env python3
"""Compile raw CFC branches and execute their actual ARM64 instructions at EL1."""
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import time

from elftools.elf.elffile import ELFFile

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'work/kernel-ack-6.18'
OUT = BASE / 'tee-port/marker-tests'


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    tools = BASE / 'prebuilts/clang/host/linux-x86/clang-r584948c/bin'
    source = BASE / 'tee-kernel'
    config = BASE / 'bazel-bin/devices/huawei/lya/tee/lya_tc_cfc_compile_config/out_dir'
    header = ROOT / 'device/huawei/lya/ack/tee/lya-trustedcore-cfc-markers.h'
    fixture = ROOT / 'scripts/tests/ack-trustedcore-marker-fixture.c'
    bootstrap = ROOT / 'scripts/tests/ack-trustedcore-marker-bootstrap.S'
    includes = [config/'include',source/'include',source/'arch/arm64/include',
                config/'arch/arm64/include/generated',source/'include/uapi',
                config/'include/generated/uapi',source/'arch/arm64/include/uapi',
                config/'arch/arm64/include/generated/uapi',header.parent]
    flags = ['--target=aarch64-linux-gnu','-O2','-g','-ffreestanding','-fno-stack-protector',
             '-mgeneral-regs-only','-ffixed-x18','-fsanitize=kcfi','-fsanitize=shadow-call-stack',
             '-mbranch-protection=standard','-D__KERNEL__','-D__LINUX_ARM_ARCH__=8',
             '-include','linux/kconfig.h',*['-I'+str(p) for p in includes]]
    subprocess.run([str(tools/'clang'),*flags,'-c',str(fixture),'-o',str(OUT/'fixture.o')],check=True)
    subprocess.run([str(tools/'clang'),'--target=aarch64-linux-gnu','-c',str(bootstrap),'-o',str(OUT/'bootstrap.o')],check=True)
    linker = OUT / 'fixture.lds'
    linker.write_text('''ENTRY(_start)
SECTIONS {
 . = 0x10000;
 .text : { *(.text.boot) *(.text .text.*) }
 . = ALIGN(4096);
 .cfc.entries.text : { *(.cfc.entries.text) }
 .cfc.text : { *(.cfc.text) }
 .rodata : { *(.rodata .rodata.*) }
 .data : { *(.data .data.*) }
 .bss : { *(.bss .bss.*) }
 /DISCARD/ : { *(.eh_frame) }
}
''')
    elf_path = OUT / 'fixture.elf'
    subprocess.run([str(tools/'ld.lld'),'-T',str(linker),str(OUT/'bootstrap.o'),str(OUT/'fixture.o'),'-o',str(elf_path)],check=True)
    with elf_path.open('rb') as stream:
        elf = ELFFile(stream)
        assert elf['e_machine'] == 'EM_AARCH64'
        entries = elf.get_section_by_name('.cfc.entries.text')
        body = elf.get_section_by_name('.cfc.text')
        assert entries['sh_size'] == 32 and entries['sh_flags'] & 4 and not entries['sh_flags'] & 1
        symbols = {s.name:s['st_value'] for s in elf.get_section_by_name('.symtab').iter_symbols()}
        for name in ('__cfc_enter_lya_fixture','__cfc_send_lya_fixture_value_start',
                     '__cfc_send_lya_fixture_value_stop','__cfc_ret_lya_fixture_succ0'):
            assert entries['sh_addr'] <= symbols[name] < entries['sh_addr']+entries['sh_size']
        assert body['sh_addr'] <= symbols['marker_fixture'] < body['sh_addr']+body['sh_size']
    assembly = subprocess.check_output([str(tools/'llvm-objdump'),'-d','--no-show-raw-insn',str(elf_path)],text=True)
    (OUT/'fixture.asm').write_text(assembly)
    assert assembly.count('msr\tCONTEXTIDR_EL1') == 2
    cases = []
    for cpu in ('cortex-a55','cortex-a76'):
        context_log = OUT/(cpu+'-contexts.json')
        context_log.unlink(missing_ok=True)
        with tempfile.TemporaryDirectory(prefix='lya-cfc-markers-') as tmp:
            sock = Path(tmp)/'gdb.sock'
            command = ['qemu-system-aarch64','-M','none','-cpu',cpu,'-m','64M',
                       '-display','none','-serial','none','-monitor','none','-S',
                       '-gdb',f'unix:{sock},server=on,wait=off',
                       '-semihosting-config','enable=on,target=native',
                       '-device',f'loader,file={elf_path},cpu-num=0']
            process = subprocess.Popen(command,text=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
            try:
                for _ in range(100):
                    if sock.exists():
                        break
                    assert process.poll() is None
                    time.sleep(0.01)
                assert sock.exists()
                gdb_script = OUT/(cpu+'.gdb')
                stop = symbols['__cfc_send_lya_fixture_value_stop']
                gdb_script.write_text(f'''set pagination off
set confirm off
set architecture aarch64
file {elf_path}
target remote {sock}
python
import gdb, json
bp = gdb.Breakpoint("*{stop:#x}", gdb.BP_HARDWARE_BREAKPOINT)
values = []
for expected in [0, 0x89abcdef, 0xffffffff]:
    gdb.execute("continue")
    assert int(gdb.parse_and_eval("$pc")) == {stop}
    value = int(gdb.parse_and_eval("$CONTEXTIDR_EL1")) & 0xffffffff
    assert value == expected, (value, expected)
    values.append(value)
with open({str(context_log)!r}, "w") as stream:
    json.dump(values, stream)
bp.delete()
gdb.execute("detach")
end
quit
''')
                checked = subprocess.run(['gdb','-nx','-batch','-x',str(gdb_script)],text=True,capture_output=True,timeout=10)
                (OUT/(cpu+'-gdb.log')).write_text(checked.stdout+checked.stderr)
                assert checked.returncode == 0, checked.stdout+checked.stderr
                stdout,stderr = process.communicate(timeout=10)
                assert process.returncode == 0 and 'CFC_MARKERS_PASS' in stdout+stderr
                (OUT/(cpu+'.log')).write_text(stdout+stderr)
                assert json.loads(context_log.read_text()) == [0,0x89abcdef,0xffffffff]
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait()
        cases.append(dict(cpu=cpu,returncode=process.returncode,values_checked=3,
                          observed_data_context_ids=json.loads(context_log.read_text())))
        print('PASS',cpu,'raw markers, full return path and context-ID restore',flush=True)
    inputs = [Path(__file__),header,fixture,bootstrap,linker,OUT/'fixture.o',elf_path,config/'.config',tools/'clang',tools/'ld.lld']
    inputs += [OUT/(cpu+suffix) for cpu in ('cortex-a55','cortex-a76')
               for suffix in ('.gdb','-gdb.log','-contexts.json','.log')]
    report = dict(status='actual_arm64_cfc_marker_instructions_executed_el1',cases=cases,
                  inputs={str(p.relative_to(ROOT)):sha(p) for p in inputs},hardware_tested=False,
                  limits=['Emulated ARM64 branching and system-register behavior, not Kirin ETM output or firmware acceptance.',
                          'Fixture marker names are synthetic and are never linked into the phone kernel.',
                          'The emulated fixture does not test the installed rules or live CPU0 trace.'])
    (ROOT/'reports/kernel-ack-trustedcore-marker-tests.json').write_text(json.dumps(report,indent=2)+'\n')


if __name__ == '__main__':
    main()
