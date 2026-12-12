#!/usr/bin/env python3
"""Inventory the captured reference CFC path and clocks; never access hardware."""
import hashlib
import json
from pathlib import Path
import struct

from collect_lya_usb_reference import fdt_nodes

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'work/kernel-ack-6.18/tee-port'


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def cells(raw):
    assert len(raw) % 4 == 0
    return list(struct.unpack('>'+str(len(raw)//4)+'I', raw))


def strings(raw):
    return raw.rstrip(b'\0').decode('ascii').split('\0') if raw else []


def main():
    dtb = OUT / 'reference-live.dtb'
    clocks = OUT / 'reference-clocks.txt'
    nodes = fdt_nodes(dtb.read_bytes())
    handles = {int.from_bytes(v['phandle'], 'big'): p for p,v in nodes.items() if 'phandle' in v}
    types = {'arm,coresight-etm4x', 'arm,coresight-funnel', 'arm,coresight-tmc'}
    selected = {p:v for p,v in nodes.items() if types.intersection(strings(v.get('compatible', b'')))}

    def owner(endpoint):
        matches = [p for p in selected if endpoint.startswith(p+'/')]
        return max(matches, key=len) if matches else None

    def references(raw):
        remaining = cells(raw)
        result = []
        while remaining:
            provider = handles[remaining.pop(0)]
            count = int.from_bytes(nodes[provider]['#clock-cells'], 'big')
            assert len(remaining) >= count
            result.append(dict(provider=provider, arguments=remaining[:count]))
            del remaining[:count]
        return result

    components = {}
    for path,props in selected.items():
        parent = nodes[path.rsplit('/', 1)[0]]
        address_cells = int.from_bytes(parent['#address-cells'], 'big')
        size_cells = int.from_bytes(parent['#size-cells'], 'big')
        raw = cells(props['reg'])
        assert address_cells == size_cells == 2 and len(raw) == 4
        entry = dict(compatible=strings(props['compatible']),
                     address=hex((raw[0]<<32) | raw[1]), bytes=(raw[2]<<32) | raw[3],
                     disable_in_cfc='disable-in-cfc' in props,
                     firmware_owned='cfc-used-in-tee' in props,
                     cpu_node=handles.get(int.from_bytes(props.get('cpu', b''), 'big')),
                     clocks=references(props.get('clocks', b'')),
                     clock_names=strings(props.get('clock-names', b'')), outputs=[])
        assert len(entry['clocks']) == len(entry['clock_names'])
        for endpoint,ep in nodes.items():
            if not endpoint.startswith(path+'/') or 'remote-endpoint' not in ep or 'slave-mode' in ep:
                continue
            remote = handles[int.from_bytes(ep['remote-endpoint'], 'big')]
            assert nodes[remote]['remote-endpoint'] == props_or_handle(nodes, endpoint)
            port = nodes[remote.rsplit('/', 1)[0]]
            entry['outputs'].append(dict(local_endpoint=endpoint, remote_endpoint=remote,
                                         target=owner(remote), remote_port=int.from_bytes(port.get('reg', b'\0'*4), 'big')))
        components[path] = entry

    starts = [p for p,v in components.items() if v['cpu_node'] == '/cpus/cpu@0']
    assert len(starts) == 1
    chain = []
    current = starts[0]
    while current:
        assert current not in chain
        entry = components[current]
        assert not entry['disable_in_cfc']
        chain.append(current)
        if entry['firmware_owned']:
            break
        assert len(entry['outputs']) == 1
        current = entry['outputs'][0]['target']
    assert len(chain) == 5 and components[chain[-1]]['firmware_owned']
    assert [components[p]['address'] for p in chain] == ['0xed840000','0xed001000','0xed002000','0xec031000','0xec036000']

    providers = {}
    pending = [c['provider'] for p in chain for c in components[p]['clocks']]
    while pending:
        path = pending.pop()
        if path in providers:
            continue
        props = nodes[path]
        parents = references(props.get('clocks', b''))
        providers[path] = dict(properties_hex={k:v.hex() for k,v in props.items() if k not in ('phandle','linux,phandle')},
                               parents=parents)
        pending += [x['provider'] for x in parents]
        assert len(providers) < 128
    names = {s for p in providers for s in strings(nodes[p].get('clock-output-names', b''))}
    summary = [line for line in clocks.read_text().splitlines() if line.split() and line.split()[0] in names]
    source = ROOT / 'work/kernel/source-restored/drivers/hisi/tzdriver/cfc_coresight.c'
    source_text = source.read_text()
    assert 'of_property_read_bool(np, "cfc-used-in-tee")' in source_text and 'drvdata->ops = NULL;' in source_text
    report = dict(status='reference_cpu0_cfc_trace_path_and_clock_dependencies_identified',
                  cpu0_path=chain, components=components, clock_providers=providers,
                  clock_summary_lines=summary, source_policy='Firmware-owned sink keeps ops=NULL in the original driver.',
                  inputs={str(p.relative_to(ROOT)):sha(p) for p in (Path(__file__),dtb,clocks,source,
                         ROOT / 'reports/kernel-ack-trustedcore-reference-state.json')},
                  hardware_registers_read=False, ack_cfc_driver_tested=False,
                  limits=['Live reference DT and software clock counts describe the reference configuration; ACK support is not implemented by this inventory.',
                          'Clock parent lists include mux candidates; this does not prove which hardware mux input is selected.',
                          'The sink marked cfc-used-in-tee must retain the original firmware ownership policy.',
                          'CPU0 is the initial maxcpus=1 bring-up path; full multicore trace and CPU power management remain required.'])
    (ROOT / 'reports/kernel-ack-trustedcore-topology.json').write_text(json.dumps(report,indent=2)+'\n')
    print('CPU0_CFC_PATH', ' -> '.join(components[p]['address'] for p in chain))
    print('CLOCK_PROVIDERS', len(providers), 'FIRMWARE_OWNED_SINK', components[chain[-1]]['address'])


def props_or_handle(nodes, path):
    return nodes[path].get('phandle', nodes[path].get('linux,phandle'))


if __name__ == '__main__':
    main()
