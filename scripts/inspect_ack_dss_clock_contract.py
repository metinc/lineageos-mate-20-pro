#!/usr/bin/env python3
"""Compare installed DSS/DSI clock graph with EMUI9 DT and Harmony4 registers."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile
from collect_lya_usb_reference import fdt_nodes
ROOT = Path(__file__).resolve().parents[1]
DT = ROOT / 'work/root-recovery-20261111/ufs-reference/live.dtb'
OLD = ROOT / 'work/kernel/source/arch/arm64/boot/dts/auto-generate/config/kirin980'
MODERN = ROOT / 'work/reference/huawei-lya-harmony4/display-clock-selected/Code_Opensource/kernel/drivers/hisi/ap/platform/kirin980'
TARGETS = ['aclk_dss', 'pclk_dss', 'clk_edc0', 'clk_ldi0', 'clk_dss_axi_mm',
           'pclk_mmbuf', 'clk_mmbuf', 'clk_txdphy0_ref', 'clk_txdphy0_cfg',
           'pclk_dsi0', 'pclk_pctrl', 'pclk_mmbuf_cfg', 'clk_vivobus']
STRINGS = {'compatible', 'clock-output-names', 'clock-friend-names'}
SEMANTIC = {'compatible', 'clock-friend-names', 'clock-frequency', 'clock-div',
            'clock-mult', 'hiword', 'always_on', 'sensitive_pll', 'clock-sync-time',
            'clock-id', 'low_temperature_property'}


def words(value):
    assert len(value) % 4 == 0
    return [int.from_bytes(value[i:i+4], 'big') for i in range(0, len(value), 4)]


def strings(value):
    return value.rstrip(b'\0').decode().split('\0')


def graph(nodes):
    byname = {strings(p['clock-output-names'])[0]: path for path, p in nodes.items()
              if 'clock-output-names' in p}
    byhandle = {words(p['phandle'])[0]: path for path, p in nodes.items() if 'phandle' in p}
    result = {}
    todo = list(TARGETS)
    while todo:
        name = todo.pop()
        if name in result:
            continue
        path = byname[name]
        p = nodes[path]
        parents = []
        refs = words(p.get('clocks', b''))
        while refs:
            parent = nodes[byhandle[refs.pop(0)]]
            cells = words(parent['#clock-cells'])[0]
            assert cells == 0, (name, cells)
            parents.append(strings(parent['clock-output-names'])[0])
        data = {'parents': parents}
        for key, value in p.items():
            if key in SEMANTIC or key.startswith('hisilicon,'):
                data[key] = strings(value) if key in STRINGS else words(value) if value else True
        ancestor = path.rsplit('/', 1)[0]
        while ancestor:
            if 'reg' in nodes[ancestor]:
                reg = words(nodes[ancestor]['reg'])
                assert len(reg) in (2, 4), (ancestor, reg)
                data['controller_base'] = reg[0] if len(reg) == 2 else (reg[0] << 32) | reg[1]
                break
            ancestor = ancestor.rsplit('/', 1)[0]
        result[name] = data
        todo.extend(parents)
        if 'clock-friend-names' in p:
            todo.extend(strings(p['clock-friend-names']))
    return dict(sorted(result.items()))


def macro(text, name):
    match = re.search(r'^#define ' + re.escape(name) + r' \((0x[0-9a-fA-F]+|[0-9]+)\)', text, re.M)
    assert match, name
    return int(match.group(1), 0)


def address(text, name):
    match = re.search(r'^#define ' + re.escape(name) + r'_ADDR\(base\).*\((0x[0-9a-fA-F]+)\)', text, re.M)
    assert match, name
    return int(match.group(1), 0)


def main():
    sources = [OLD / 'kirin980_clock_cs.dtsi', OLD / 'kirin980_peri_dvfs_cs.dtsi',
               MODERN / 'soc_crgperiph_interface.h', MODERN / 'soc_media1_crg_interface.h', DT]
    with tempfile.TemporaryDirectory() as temporary:
        p = Path(temporary)
        (p / 'clock.dts').write_text('/dts-v1/;\n' + '\n'.join(q.read_text() for q in sources[:2]))
        run = subprocess.run(['dtc', '-I', 'dts', '-O', 'dtb', '-o', str(p / 'clock.dtb'), str(p / 'clock.dts')],
                             capture_output=True, text=True, check=True)
        reference = graph(fdt_nodes((p / 'clock.dtb').read_bytes()))
    installed = graph(fdt_nodes(DT.read_bytes()))
    differences = {n: {'installed': installed.get(n), 'EMUI9': reference.get(n)}
                   for n in sorted(installed.keys() | reference.keys()) if installed.get(n) != reference.get(n)}
    crg, media = sources[2].read_text(), sources[3].read_text()
    # clock-output name, register owner, register bank, field name, bit
    leaves = [
        ('clk_txdphy0_cfg', 'CRGPERIPH', 3, 'clk_txdphy0_cfg', 28),
        ('clk_txdphy0_ref', 'CRGPERIPH', 3, 'clk_txdphy0_ref', 29),
        ('pclk_dsi0', 'CRGPERIPH', 5, 'pclk_dsi0', 28),
        ('pclk_dss', 'MEDIA1_CRG', 0, 'pclk_dss', 14),
        ('aclk_dss', 'MEDIA1_CRG', 0, 'aclk_dss', 19),
        ('clk_edc0', 'MEDIA1_CRG', 0, 'clk_edc0', 15),
        ('clk_ldi0freq', 'MEDIA1_CRG', 0, 'clk_ldi0', 16),
        ('clk_mmbuf', 'MEDIA1_CRG', 2, 'clk_mmbuf', 0),
        ('pclk_mmbuf', 'MEDIA1_CRG', 2, 'pclk_mmbuf', 1),
        ('clk_dss_axi_mm', 'MEDIA1_CRG', 2, 'clk_dss_axi_mm', 4),
        ('pclk_disp_noc_subsys', 'MEDIA1_CRG', 1, 'pclk_disp_noc_subsys', 18),
        ('aclk_disp_noc_subsys', 'MEDIA1_CRG', 1, 'aclk_disp_noc_subsys', 17),
        ('pclk_mmbuf_cfg', 'MEDIA1_CRG', 2, 'pclk_mmbuf_cfg', 5),
    ]
    verified = {}
    for name, owner, bank, field, bit in leaves:
        text = crg if owner == 'CRGPERIPH' else media
        prefix = 'SOC_' + owner + '_'
        expected_base = 0xfff35000 if owner == 'CRGPERIPH' else 0xe87ff000
        regs = {op: address(text, prefix + op + str(bank)) for op in ['PEREN', 'PERDIS', 'PERCLKEN', 'PERSTAT']}
        for op in ['PEREN', 'PERDIS', 'PERCLKEN']:
            assert macro(text, prefix + op + str(bank) + '_gt_' + field + '_START') == bit
        assert macro(text, prefix + 'PERSTAT' + str(bank) + '_st_' + field + '_START') == bit
        assert installed[name]['controller_base'] == expected_base
        assert installed[name]['hisilicon,hi3xxx-clkgate'] == [regs['PEREN'], 1 << bit]
        assert reference[name]['hisilicon,hi3xxx-clkgate'] == [regs['PEREN'], 1 << bit]
        verified[name] = {'base': hex(expected_base), 'mask': hex(1 << bit),
                          'registers': {k:hex(v) for k,v in regs.items()}, 'parents': installed[name]['parents']}
    reset = {op: address(crg, 'SOC_CRGPERIPH_' + op + '3') for op in ['PERRSTEN', 'PERRSTDIS', 'PERRSTSTAT']}
    for op in reset:
        assert macro(crg, 'SOC_CRGPERIPH_' + op + '3_ip_prst_dsi0_START') == 28
    report = {'status':'source_and_installed_dt_contract_checked_not_hardware_ownership',
              'inputs':{str(q.relative_to(ROOT)):hashlib.sha256(q.read_bytes()).hexdigest() for q in sources},
              'runner':{'path':str(Path(__file__).resolve().relative_to(ROOT)), 'sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest()},
              'targets':TARGETS, 'dependency_graph':installed, 'EMUI9_differences':differences,
              'leaf_registers_verified_against_HarmonyOS4':verified,
              'DSI0_external_reset':{'base':'0xfff35000','mask':'0x10000000',
                                     'registers':{k:hex(v) for k,v in reset.items()}},
              'validation':{'clock_nodes':len(installed),'leaf_descriptors':len(verified),
                            'dtc_warning_lines':len(run.stderr.splitlines())},
              'limitations':['DT and register agreement does not establish held clocks, voltage, sole ownership or current hardware state.',
                             'Mux alternatives are dependency candidates, not evidence of the selected running PLL.',
                             'Friend clocks, DVFS voltage policy and interactive LPM3 clock operations must not be replaced by fixed clocks or duplicate gate owners.']}
    (ROOT / 'reports/ack-dss-clock-contract.json').write_text(json.dumps(report,indent=2)+'\n')
    print(f'DSS_CLOCK_CONTRACT nodes={len(installed)} leaves={len(verified)} EMUI9_differences={len(differences)}')


if __name__ == '__main__':
    main()
