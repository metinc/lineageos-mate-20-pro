#!/usr/bin/env python3
"""Pin both Huawei taper layers, installed iterm and the selected ACK adaptation."""
import hashlib,json,re,tarfile
from pathlib import Path
from collect_lya_usb_reference import fdt_nodes
from import_lya_battery_lookup import function
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'work/ack-charger-eoc-v1/reference'
def sha(p):
 with p.open('rb')as f:return hashlib.file_digest(f,'sha256').hexdigest()
def main():
 archive=ROOT/'work/reference/huawei-lya-harmony4/source-archive.download'
 download=ROOT/'work/reference/huawei-lya-harmony4/download-manifest.json'
 assert sha(archive)==json.loads(download.read_text())['sha256']
 names=['Code_Opensource/kernel/drivers/huawei_platform/power/charger/charger_ap/huawei_charger.c',
        'Code_Opensource/kernel/include/huawei_platform/power/huawei_charger.h']
 pending=set(names)
 with tarfile.open(archive,mode='r|gz')as tar:
  for member in tar:
   if member.name not in pending:continue
   path=OUT/member.name;data=tar.extractfile(member).read()
   assert path.read_bytes()==data,'Extracted source changed'
   pending.remove(member.name)
   if not pending:break
 assert not pending
 old=ROOT/'work/kernel/source'
 modern=ROOT/'work/reference/huawei-lya-harmony4/selected/Code_Opensource/kernel'
 layers=[('harmony4',OUT/names[0],OUT/names[1]),
         ('emui9',old/'drivers/power/hisi/charger/hisi_charger.c',old/'include/huawei_platform/power/huawei_charger.h')]
 inputs=[Path(__file__).resolve(),archive,download];functions={}
 for label,source,header in layers:
  text=source.read_text();body=function(text,'charge_is_charging_full')
  assert 'ichg_avg' in body and 'iterm' in body and 'check_full_count' in body and 'BATTERY_FULL_CHECK_TIMIES' in body
  assert re.search(r'#define\s+BATTERY_FULL_CHECK_TIMIES\s+\(?2\)?',header.read_text())
  assert re.search(r'#define\s+MIN_CHARGING_CURRENT_OFFSET\s+\(?-10\)?',header.read_text())
  functions[label+'_charge_is_charging_full']=hashlib.sha256(body.encode()).hexdigest()
  inputs.extend([source,header])
  driver=(modern if label=='harmony4'else old)/'drivers/power/hisi/charger/schargerV300/hisi_scharger_v300.c'
  text=driver.read_text();term=function(text,'hi6523_set_terminal_current');enable=function(text,'hi6523_set_term_enable')
  assert 'CHG_TERM_ICHG_400MA' in term and re.search(r'(?:i_term|iterm)\s*=\s*5',term,re.I)
  assert re.search(r'term_mv\s*-\s*100',enable)
  functions[label+'_hi6523_set_terminal_current']=hashlib.sha256(term.encode()).hexdigest()
  functions[label+'_hi6523_set_term_enable']=hashlib.sha256(enable.encode()).hexdigest();inputs.append(driver)
 dt=ROOT/'work/touch-battery-reference/live.dtb';nodes=fdt_nodes(dt.read_bytes())
 iterm=int.from_bytes(nodes['/charging_core']['iterm'],'big');assert iterm==160
 ack=ROOT/'device/huawei/lya/ack/battery/lya-charge-termination.h'
 window=int(re.search(r'^#define LYA_CHARGE_TERM_WINDOW_MV (\d+)$',ack.read_text(),re.M)[1])
 assert window==100
 inputs.extend([dt,ROOT/'scripts/ack_battery_power.py',ack])
 report=dict(status='both_huawei_software_taper_gates_and_installed_iterm_verified',hardware_termination_tested=False,
             installed_battery_iterm_ma=iterm,hi6523_erratum_minimum_iterm_ma=400,
             source_full_checks=2,source_current_noise_offset_ma=-10,
             ack_qualification_seconds=30,ack_max_sample_gap_seconds=10,
             ack_near_cv_arm_mv=window,ack_qualified_done_retention_below_cv_mv=window,
             finding='Voltage-only EOC omitted the software taper gate required because hardware minimum ITERM (400mA) exceeds installed battery ITERM (160mA).',
             function_sha256=functions,inputs={str(p.relative_to(ROOT)):sha(p)for p in inputs})
 (ROOT/'reports/huawei-charge-termination-reference.json').write_text(json.dumps(report,indent=2)+'\n');print('HUAWEI_TAPER_REFERENCE_AND_160MA_INSTALLED_SETTING_VERIFIED')
if __name__=='__main__':main()
