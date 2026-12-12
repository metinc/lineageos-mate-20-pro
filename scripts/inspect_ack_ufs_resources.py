#!/usr/bin/env python3
"""Resolve UFS PMIC and clock contracts from the saved reference FDT."""
import hashlib
import json
from pathlib import Path
import struct
from collect_lya_usb_reference import fdt_nodes

ROOT=Path(__file__).resolve().parents[1]


def identity(p):
    return {'path':str(p.relative_to(ROOT)),'sha256':hashlib.sha256(p.read_bytes()).hexdigest()}


def cells(b):
    if len(b)%4:
        raise ValueError('Invalid cell property')
    return list(struct.unpack('>'+str(len(b)//4)+'I',b))


def main():
    fdt=ROOT/'work/kernel-ack-6.18/device-reference/live.dtb'
    nodes=fdt_nodes(fdt.read_bytes())
    handles={cells(n['phandle'])[0]:p for p,n in nodes.items() if 'phandle' in n}
    ufs=nodes['/ufs@FF3c0000']
    supply=handles[cells(ufs['vcc-supply'])[0]]
    parent=supply.rsplit('/',1)[0]
    pmic=nodes[parent];ldo=nodes[supply]
    sid=cells(pmic['slave_id'])[0]
    if sid!=9 or pmic['compatible']!=b'hisilicon-hisi-pmic-spmi\0':
        raise ValueError('Reviewed PMIC identity changed')
    off_time=cells(ldo['hisilicon,hisi-off-on-delay-us'])[0]
    if off_time!=20000:
        raise ValueError('Reviewed LDO15 off/on contract changed')
    ctrl=cells(ldo['hisilicon,hisi-ctrl']);vset=cells(ldo['hisilicon,hisi-vset'])
    if ctrl!=[0x24,1,0x10] or vset!=[0x67,0xf]:
        raise ValueError('Reviewed LDO15 registers changed')
    graph={}
    def visit(path,stack=()):
        if path in stack:
            raise ValueError('Clock cycle')
        if path in graph:
            return
        props=nodes[path];data={}
        for k,v in props.items():
            if k in {'compatible','clock-output-names'}:
                data[k]=v.rstrip(b'\0').decode().split('\0')
            elif k in {'clock-frequency','clock-mult','clock-div','hisilicon,clkmux-reg','hisilicon,clkdiv','hisilicon,hi3xxx-clkgate'}:
                data[k]=cells(v)
            elif k=='hiword':
                data[k]=True
        parents=[];raw=cells(props.get('clocks',b''));i=0
        while i<len(raw):
            target=handles[raw[i]];args=cells(nodes[target].get('#clock-cells',b'\0\0\0\0'))[0]
            if i+1+args>len(raw):
                raise ValueError('Truncated clock specifier')
            parents.append({'path':target,'args':raw[i+1:i+1+args]});i+=1+args
        data['parents']=parents;graph[path]=data
        for p in parents:
            visit(p['path'],(*stack,path))
    ref=handles[cells(ufs['clocks'])[0]]
    subsystem='/clocks@0/sctrl@0xfff0a000/clk_ufs_subsys'
    visit(ref);visit(subsystem)
    vendor=ROOT/'work/kernel-screen-log/kernel/source'
    driver=vendor/'drivers/mfd/hisi_pmic_spmi.c'
    if 'of_property_read_u32(np, "slave_id", (u32 *)&(pdev->sid))' not in driver.read_text():
        raise ValueError('Vendor PMIC SID selection changed')
    usb=ROOT/'device/huawei/lya/ack/usb/hi6421v700-usb-adopt.c'
    report={'status':'saved_reference_ufs_resource_graph_resolved',
            'phone_actions':0,'source_fdt':identity(fdt),
            'pmic':{'node':parent,'sid':sid,'source_driver':identity(driver),
                    'ldo15_node':supply,'ctrl_enable_eco':ctrl,'vset_register_mask':vset,
                    'off_to_on_min_us':off_time,'enable_time_us':cells(ldo['hisilicon,hisi-enable-time-us'])[0],
                    'voltage_table_uv':cells(ldo['hisilicon,hisi-vset-table'])},
            'clock_roots':{'reference':ref,'subsystem':subsystem},'clock_graph':graph,
            'mphy_options_from_saved_dt':{
                'internal_mphy':'ufs-kirin-use-hisi-mphy-tc' not in ufs,
                'rx_cannot_disable':'ufs-kirin-rx-cannot-disable' in ufs,
                'rx_vco_vref':'ufs-kirin-rx-vco-vref' in ufs,
                'rhold':'Must be read from powered SCTRL offset0x8 bit22; not determined by DT.'},
            'existing_usb_regmap':{'source':identity(usb),'max_register':0x6d,
                                  'covers_ufs_frequency_register_0x2e3':False},
            'limitations':['Historical saved FDT and vendor source, not a fresh firmware register measurement.',
                           'The name pmic@0 is not its SID; vendor slave_id selects SID9.',
                           'Clock parent alternatives are topology, not proof of the selected live mux value.',
                           'No clock, regulator, PMIC or UFS hardware is configured by this inspection.']}
    (ROOT/'reports/kernel-ack-ufs-resource-graph.json').write_text(json.dumps(report,indent=2)+'\n')
    print('UFS_RESOURCE_GRAPH_VERIFIED',len(graph),'clock nodes; SID9, LDO15 off/on20000us')


if __name__=='__main__':
    main()
