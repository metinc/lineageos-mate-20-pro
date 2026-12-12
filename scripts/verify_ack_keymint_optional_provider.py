#!/usr/bin/env python3
"""Execute the actual optional-provider lookup with bounded host HIDL peers."""
import hashlib,json,os,re,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'work/keymint-software-test/optional-provider'


def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    OUT.mkdir(exist_ok=True)
    source=ROOT/'work/android/system/security/keystore2/src/km_compat/km_compat.cpp';text=source.read_text()
    match=re.search(r'^sp<Keymaster> getDevice\([^;]*?\)\s*\{',text,re.M);assert match
    opening=text.index('{',match.start());end=opening+1;depth=1
    while depth:depth+=(text[end]=='{')-(text[end]=='}');end+=1
    extracted=OUT/'optional-get-device.h';extracted.write_text(text[match.start():end]+'\n')
    fixture=ROOT/'scripts/tests/ack-keymint-optional-provider-test.cpp';binary=OUT/'test'
    subprocess.run(['c++','-std=c++17','-O1','-g','-Wall','-Wextra','-Werror',
                    '-fsanitize=address,undefined','-fno-pie','-no-pie','-pthread','-I'+str(OUT),
                    str(fixture),'-o',str(binary)],check=True)
    results=[]
    for case in range(7):
        r=subprocess.run([str(binary),str(case)],capture_output=True,text=True,env=dict(os.environ,ASAN_OPTIONS='detect_leaks=1'))
        assert r.returncode==0,r.stdout+r.stderr
        assert r.stdout.strip()==f'OPTIONAL_PROVIDER_CASE_PASS {case}' and not r.stderr
        results.append(r.stdout.strip())
    log=OUT/'build.log';assert 'build completed successfully' in log.read_text()
    lib=ROOT/'work/out-gapps/target/product/lya/system/lib64/libkm_compat.so';assert lib.is_file()
    inputs=[Path(__file__),source,extracted,fixture,log,
            ROOT/'patches/ack-keymint-test/001-optional-strongbox-independent-lookup.patch',
            ROOT/'patches/ack-keymint-test/series.json']
    report={'status':'optional_strongbox_lookup_host_cases_and_arm64_library_build_passed',
            'cases':7,'results':results,'sanitizers':['address','undefined','leak'],
            'binary':{'path':str(lib.relative_to(ROOT)),'sha256':sha(lib)},
            'inputs':{str(p.relative_to(ROOT)):sha(p) for p in inputs},'hardware_tested':False,
            'limits':['Actual getDevice body runs with synthetic manifest/HIDL peers; other TEE paths remain unchanged.',
                      'A provider reporting another security level is rejected; no emulated StrongBox is installed.',
                      'The next image and physical boot must still prove Maintenance/Vold progress.']}
    (ROOT/'reports/kernel-ack-keymint-optional-provider-build.json').write_text(json.dumps(report,indent=2)+'\n')
    print('OPTIONAL_STRONGBOX_LOOKUP_PASS cases=7 ARM64_LIBRARY_BUILT')


if __name__=='__main__':main()
