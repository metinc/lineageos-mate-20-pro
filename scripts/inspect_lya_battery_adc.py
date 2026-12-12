#!/usr/bin/env python3
"""Pin the official ADC protocol and actual reference mailbox/NTC geometry.

Offline source/DT audit only. Does not send IPC or claim live ACK temperature.
"""
import hashlib
import json
from pathlib import Path
import re
import struct

from collect_lya_usb_reference import fdt_nodes

ROOT = Path(__file__).resolve().parents[1]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    base=ROOT/'work/reference/huawei-lya-harmony4'
    selected=base/'selected/Code_Opensource/kernel'
    manifests=[base/name for name in ('adc-mailbox-selected-manifest.json','battery-register-selected-manifest.json','coul-selected-manifest.json')]
    known={}
    for path in manifests:
        known.update(json.loads(path.read_text()))
    paths=[selected/'drivers/hisi/adc/adc.c',selected/'include/linux/hisi/hisi_rproc.h',
           selected/'drivers/hisi/mailbox/ipc_mailbox/ipc_mailbox_dev.c',
           selected/'drivers/power/hisi/coul/coul_temp.c']
    for path in paths:
        assert known[str(path.relative_to(base/'selected'))]['sha256']==sha(path),path
    adc,header,mailbox,temp=(path.read_text() for path in paths)
    assert re.search(r'#define\s+AP_ID\s+0x00\b',adc)
    for name,value in (('ADC_OBJ_ID','0x0b'),('ADC_IPC_CMD_TYPE0','0x02'),('ADC_IPC_CMD_TYPE1','0x0c')):
        assert re.search(r'#define\s+'+name+r'\s+'+value+r'\b',adc)
    assert 'RPROC_ASYNC_SEND(HISI_ACPU_LPM3_MBX_4,' in adc
    assert 'RPROC_MONITOR_REGISTER(HISI_LPM3_ACPU_MBX_1,' in adc
    assert re.search(r'#define\s+HISI_RPROC_LPM3_MBX16\s+HISI_ACPU_LPM3_MBX_4\b',header)
    assert 'hisi_adc_get_adc(di->adc_batt_temp)' in temp
    assert 'of_property_read_string(son, "rproc", &rproc_id_name)' in mailbox
    old=ROOT/'work/kernel-screen-log/kernel/source/drivers/hisi/adc/hisi_adc.c'
    old_text=old.read_text()
    assert re.search(r'#define\s+ADC_RPROC_SEND_ID\s+HISI_RPROC_LPM3_MBX16\b',old_text)
    assert re.search(r'#define\s+ADC_RPROC_RECV_ID\s+HISI_RPROC_LPM3_MBX0\b',old_text)
    dt_path=ROOT/'work/touch-battery-reference/live.dtb'
    nodes=fdt_nodes(dt_path.read_bytes())
    core=nodes['/coul_core'];channel,=struct.unpack('>I',core['adc_batt_temp']);assert channel==10
    ipc=nodes['/ipc@e896b000']
    assert struct.unpack('>4I',ipc['reg'])==(0,0xe896b000,0,0x1000)
    channels={}
    for index,src,dest in ((16,0,3),(0,3,0)):
        props=nodes[f'/ipc@e896b000/mailbox-{index}']
        parsed={key:struct.unpack('>I',props[key])[0] for key in ('index','src_bit','des_bit','used')}
        assert parsed==dict(index=index,src_bit=src,des_bit=dest,used=1)
        if 'interrupts' in props:parsed['interrupts']=list(struct.unpack('>3I',props['interrupts']))
        channels[str(index)]=parsed
    ownership=ROOT/'device/huawei/lya/ack/usb/lya-usb-voltage.c'
    assert 'v->ipc = devm_ioremap_resource(dev, resource)' in ownership.read_text()
    inputs=[Path(__file__).resolve(),*manifests,*paths,old,dt_path,ownership]
    report={'status':'official_adc_protocol_and_actual_reference_dt_audited_not_ack_hardware_tested',
            'hardware_tested':False,'adc_request_sent':False,'battery_temperature_supported':False,
            'battery_adc_channel':channel,'request_header':hex(0x000b020c),'response_header':hex(0x080b020c),
            'modern_tx_symbol_is_legacy_mbx16_alias':True,
            'modern_rx_symbol':'HISI_LPM3_ACPU_MBX_1','legacy_rx_symbol':'HISI_RPROC_LPM3_MBX0',
            'reference_mailboxes':channels,
            'response_fields':{'channel_bits':[0,7],'status_bits':[8,15],'adc_bits':[16,31]},
            'remaining_work':['Implement shared ownership under the existing IPC owner or a proper mailbox provider; do not map the IPC block twice.',
                              'Validate asynchronous reply channel/status, serialization, timeout and stale replies before publishing readings.',
                              'Verify the actual NTC table and compensation and compare ACK readings against reference Android.'],
            'inputs':{str(path.relative_to(ROOT)):sha(path) for path in inputs}}
    (ROOT/'reports/lya-battery-adc-reference.json').write_text(json.dumps(report,indent=2)+'\n')
    print('ADC_CHANNEL10_MBX16_REQUEST_AND_MBX0_REFERENCE_GEOMETRY_VERIFIED_OFFLINE')


if __name__=='__main__':
    main()
