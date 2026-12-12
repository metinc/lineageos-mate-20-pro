#!/usr/bin/env python3
"""Check real thermal reader boundaries, failures and stable sensor inventory."""
import hashlib,json,os,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
HAL=ROOT/'device/huawei/lya/ack/thermal/hal'
OUT=ROOT/'work/ack-thermal-hal-v1'
def main():
    OUT.mkdir(parents=True,exist_ok=True)
    source=ROOT/'scripts/tests/ack-thermal-state-test.cpp'
    command=['c++','-std=c++20','-Wall','-Wextra','-Werror','-fsanitize=address,undefined','-I'+str(HAL),str(source),str(HAL/'ThermalState.cpp'),'-o',str(OUT/'state-test')]
    subprocess.run(command,check=True)
    result=subprocess.run([str(OUT/'state-test')],capture_output=True,text=True,check=True,env=os.environ|{'ASAN_OPTIONS':'detect_leaks=0'})
    assert result.stdout.strip()=='THERMAL_STATE_CASES=62'
    kernel=ROOT/'device/huawei/lya/ack/thermal/kirin980-lya-thermal.dtsi'
    data=kernel.read_text()
    for expected in ['temperature = <70000>','hysteresis = <5000>','temperature = <42000>','hysteresis = <2000>','temperature = <105000>','temperature = <85000>']:assert expected in data
    core=ROOT/'work/kernel-ack-6.18/keymint-kernel/drivers/thermal/thermal_core.c'
    assert 'if (td->threshold <= tz->temperature)\n\t\t\tbreak;' in core.read_text()
    paths=[Path(__file__).resolve(),source,kernel,core,*HAL.glob('*')]
    report={'status':'thermal_state_inventory_units_hysteresis_and_read_failures_host_verified','hardware_tested':False,'framework_hal_ready_verified':False,'cases':62,'command':command,'stdout':result.stdout,'inputs':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest()for p in paths if p.is_file()}}
    (ROOT/'reports/ack-thermal-hal-host.json').write_text(json.dumps(report,indent=2)+'\n');print(result.stdout.strip())
if __name__=='__main__':main()
