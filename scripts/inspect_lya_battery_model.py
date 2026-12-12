#!/usr/bin/env python3
"""Audit actual battery curves, reference FCC observations and fresh NV inputs.

This establishes a matching reference model, not an EEPROM type read, a live
ACK SOC implementation, or Android Health support.
"""
import hashlib
import json
from pathlib import Path
import re
import struct

from lya_battery_profiles import ROOT, profiles, interpolate, cells


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def gauge(path):
    text=path.read_text()
    header=re.search(r'ss_VOL\s+ss_CUR.*?polar_ocv',text).group(0).split()
    lines=[line for line in text.splitlines() if re.match(r'^\d+\s+-?\d+\s+',line)]
    assert len(lines)==1,(path,lines)
    values=list(map(int,lines[0].split()));assert len(values)==len(header)
    return dict(zip(header,values))


def main():
    work=ROOT/'work/touch-battery-port/model'
    modern=ROOT/'work/reference/huawei-lya-harmony4'
    data=modern/'selected/Code_Opensource/kernel/drivers/power/hisi/battery_data.c'
    manifest=modern/'touch-battery-selected-manifest.json'
    known=json.loads(manifest.read_text());key=str(data.relative_to(modern/'selected'))
    assert known[key]['sha256']==sha(data)
    source=data.read_text()
    assert 'i < pdat->pc_temp_ocv_lut0->rows - 1' in source
    assert 'kzalloc(sizeof(*pdat->pc_temp_ocv_lut0), GFP_KERNEL)' in source
    assert re.search(r'g_temp_points\[\]\s*=\s*{\s*-20,\s*-10,\s*0,\s*25,\s*40,\s*60\s*}',source)
    capture=work/'battery-nv-capture.json';nv=json.loads(capture.read_text())
    raw_path=ROOT/nv['raw_path'];raw=raw_path.read_bytes()
    assert len(raw)==384 and sha(raw_path)==nv['raw_sha256'] and not nv['nv_writes_requested']
    for i,item in enumerate((316,317,392)):
        assert struct.unpack_from('<iII',raw,i*128)==(0,1,item)
    fields=dict(zip(('cycles_hundredths','v_gain','v_offset','c_gain','c_offset','limit_fcc_uah'),struct.unpack_from('<6i',raw,24)))
    assert fields==nv['fields']
    assert struct.unpack_from('<4i',raw,128+24)==tuple(fields[k] for k in ('v_gain','v_offset','c_gain','c_offset'))
    assert not any(nv['learned_temperatures_c']) and not any(nv['learned_fcc_mah'])
    old_nv_path=ROOT/'reports/lya-battery-nv-reference.json'
    old_nv=json.loads(old_nv_path.read_text())
    assert old_nv['records'][0]['fields']['charge_cycles_hundredths']==fields['cycles_hundredths']
    observations=[ROOT/'work/touch-battery-reference/coul-calibration.txt',
                  ROOT/'work/kernel-ack-6.18/keymint-test-v37-device/reference-battery-before-charge.txt',
                  work/'reference-model-capture.txt']
    samples=[dict(path=str(p.relative_to(ROOT)),values=gauge(p)) for p in observations]
    matches=[];comparisons=[]
    for model in profiles():
        scale=interpolate(model['age_cycles'],model['age_percent'],fields['cycles_hundredths']//100)
        estimates=[interpolate(model['temperature_c'],model['fcc_mah'],sample['values']['Temp'])*scale//100 for sample in samples]
        actual=[sample['values']['ss_FCC'] for sample in samples]
        matched=estimates==actual
        if matched:matches.append(model)
        comparisons.append(dict(profile=model['type'],predicted_fcc_mah=estimates,
                                observed_fcc_mah=actual,all_match=matched))
    assert len(matches)==1 and matches[0]['type']=='YA',comparisons
    # The DT's default index is YT. Never silently use that as an identity read.
    from collect_lya_usb_reference import fdt_nodes
    dt=ROOT/'work/touch-battery-reference/live.dtb';nodes=fdt_nodes(dt.read_bytes())
    default,=struct.unpack('>I',nodes['/hisi_battery']['default_batt_id_index'])
    assert profiles()[default]['type']=='YT'
    core=nodes['/coul_core']
    options={key:cells(core[key])[0] for key in
             ('soc_at_term','current_full_enable','low_temp_opt_enable','normal_cutoff_vol_mv','sleep_cutoff_vol_mv')}
    assert options==dict(soc_at_term=97,current_full_enable=0,low_temp_opt_enable=0,
                         normal_cutoff_vol_mv=2900,sleep_cutoff_vol_mv=3100)
    assert 'uuc_zero_vol' not in core
    dts_source=data.parent/'coul/coul_dts.c'
    core_header=data.parent/'coul/coul_core.h'
    private=data.parent/'coul/coul_private_interface.c'
    coul_manifest=modern/'coul-selected-manifest.json'
    known_coul=json.loads(coul_manifest.read_text())
    for source_path in (dts_source,core_header,private):
        key=str(source_path.relative_to(modern/'selected'))
        assert known_coul[key]['sha256']==sha(source_path)
    assert re.search(r'#define\s+ZERO_V_MAX\s+3200\b',dts_source.read_text())
    assert 'di->uuc_zero_vol = ZERO_V_MAX;' in dts_source.read_text()
    assert re.search(r'#define\s+ZERO_V_MIN\s+2800\b',core_header.read_text())
    assert 'batt_t = di->batt_temp / TENTH;' in private.read_text()
    options.update(uuc_zero_vol_at_5c_and_above_mv=3200,
                   uuc_zero_vol_at_minus_10c_and_below_mv=2800,
                   uuc_zero_voltage_is_not_the_2900mv_shutdown_threshold=True)
    chosen=nodes[matches[0]['path']]
    rbatt={key:cells(chosen[key]) for key in
           ('default_rbatt_mohm','rbatt_sf_rows','rbatt_sf_cols','rbatt_sf_percent','rbatt_sf_sf')}
    assert rbatt['rbatt_sf_rows']==[28] and rbatt['rbatt_sf_cols']==[6]
    assert len(rbatt['rbatt_sf_percent'])==28 and len(rbatt['rbatt_sf_sf'])==168
    inputs=[Path(__file__).resolve(),ROOT/'scripts/lya_battery_profiles.py',
            ROOT/'scripts/collect_lya_usb_reference.py',dt,data,manifest,capture,raw_path,
            old_nv_path,dts_source,core_header,private,coul_manifest,*observations]
    report={'status':'YA_uniquely_matches_reference_FCC_observations_fresh_NV_audited',
            'hardware_soc_verified':False,'battery_type_eeprom_read':False,
            'selected_model':matches[0],
            'selection_basis':'Unique exact nominal FCC/temperature agreement across three reference captures; not an authentication-IC identity read.',
            'reference_observations':samples,'profile_comparisons':comparisons,
            'actual_core_options':options,'selected_resistance_table':rbatt,
            'dt_default_profile_is_YT_not_matching_live_reference_FCC':True,
            'current_nv':nv,'previous_limit_fcc_uah':old_nv['records'][0]['fields']['limit_fcc_uah'],
            'learned_full_capacity_changed_in_reference':fields['limit_fcc_uah']!=old_nv['records'][0]['fields']['limit_fcc_uah'],
            'zero_learned_fcc_curve_not_used':True,
            'missing_zero_percent_row_in_dt_is_zero_initialized_by_official_parser':True,
            'remaining_work':['Port usable-charge/load compensation and termination/full-capacity treatment.',
                              'Connect saved OCV temperature, current temperature and counters to model evaluation.',
                              'Read actual charger state and publish a real power_supply/Health path.',
                              'Refresh or persist learned full capacity; the first NV capture is not permanent.'],
            'inputs':{str(p.relative_to(ROOT)):sha(p) for p in inputs}}
    (ROOT/'reports/lya-battery-model-reference.json').write_text(json.dumps(report,indent=2)+'\n')
    print('REFERENCE_FCC_MATCHES_ONLY_YA',comparisons)
    print('FRESH_LIMIT_FCC_UAH',fields['limit_fcc_uah'])


if __name__=='__main__':
    main()
