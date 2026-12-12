#!/usr/bin/env python3
"""Execute the extracted CLAT ingress checksum loop against independent byte oracles.

Only a host executable is built. Kernel helpers are modeled, not executed; no
Android image, interface, map, device, or production source is modified.
"""
import datetime
import hashlib
import json
import os
from pathlib import Path
import random
import struct
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / 'work/android/packages/modules/Connectivity/bpf/progs/clatd.c'
WORK = ROOT / 'work/clat-checksum-fix/host-tests'
REPORT = ROOT / 'reports/clat-checksum-host-tests.json'
AUDIT = ROOT / 'work/kernel-bpf-adjust-room/clat-checksum-next-step.json'
MASK = (1 << 32) - 1


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def internet_sum(data):
    """Independent byte-pair, network-order one's-complement oracle."""
    total = 0
    for i in range(0, len(data), 2):
        total += data[i] * 256 + (data[i + 1] if i + 1 < len(data) else 0)
    return total % 65535  # Both one's-complement zero representations are equal.


def native_sum(data):
    value = internet_sum(data)
    return ((value & 255) << 8) | (value >> 8)


def csum_add(a, b):
    value = (a + b) & MASK
    return (value + (value < b)) & MASK


def csum_sub(a, b):
    return csum_add(a, (~b) & MASK)


def network_fold(value):
    while value >> 16:
        value = (value & 65535) + (value >> 16)
    return ((value & 255) << 8) | (value >> 8)


def main():
    assert sys.byteorder == 'little', 'Target and host loop use little-endian native u16'
    WORK.mkdir(parents=True, exist_ok=True)
    text = SOURCE.read_text()
    before = ROOT / 'work/clat-checksum-fix/before/packages/modules/Connectivity/bpf/progs/clatd.c'
    old = before.read_text()
    suffix = 'DEFINE_BPF_MAP_GRW(clat_egress4_map'
    assert text.split(suffix, 1)[1] == old.split(suffix, 1)[1], 'Egress must remain unchanged'
    assert text.split('function int nat64', 1)[0] == old.split('function int nat64', 1)[0]
    start = text.index('    __wsum sum6 = 0;')
    end = text.index('\n    // Note that there is no L4 checksum update', start)
    loop = text[start:end]
    geometry = '(sizeof(*ip6) - sizeof(ip)) / sizeof(__u16)'
    narrow = '(__u16)~((__u16*)ip6)[i]'
    assert loop.count(geometry) == loop.count(narrow) == 1
    variants = {
        'corrected': loop,
        'range_only': loop.replace(narrow, '~((__u16*)ip6)[i]'),
        'cast_only': loop.replace(geometry, '0'),
        'original': loop.replace(geometry, '0').replace(narrow, '~((__u16*)ip6)[i]'),
    }
    c = ['#include <linux/ip.h>\n#include <linux/ipv6.h>\n#include <stdio.h>\n',
         '_Static_assert(sizeof(struct iphdr)==20,"IPv4 base");\n',
         '_Static_assert(sizeof(struct ipv6hdr)==40,"IPv6 base");\n']
    for name, body in variants.items():
        c.append('static __u32 ' + name + '(const struct ipv6hdr *ip6) {\n')
        c.append('struct iphdr ip; (void)sizeof(ip);\n' + body + '\nreturn sum6;\n}\n')
    c.append('int main(void) { struct ipv6hdr in; size_t n;\n')
    c.append('while ((n=fread(&in,1,sizeof(in),stdin))) { if(n!=sizeof(in))return 2;\n')
    c.append('__u32 out[]={' + ','.join(name+'(&in)' for name in variants) + '};\n')
    c.append('if(fwrite(out,1,sizeof(out),stdout)!=sizeof(out))return 3; } return ferror(stdin)?4:0; }\n')
    excerpt = WORK / 'actual-loop-and-mutations.c'; excerpt.write_text(''.join(c))
    binary = WORK / 'checksum-loop-host'
    argv = ['cc', '-std=gnu11', '-O2', '-Wall', '-Wextra', '-Werror',
            '-fno-strict-aliasing', '-fsanitize=address,undefined', '-fno-pie', '-no-pie',
            str(excerpt), '-o', str(binary)]
    subprocess.run(argv, check=True)
    audit = json.loads(AUDIT.read_text())
    fixtures = audit['checksum_derivation']['exact_fixture_models']
    headers = []
    for f in fixtures:
        packet = bytes.fromhex(f['initial_packet_hex'])
        l2 = 14 if f['layout'] == 'Ethernet' else 0
        headers.append(packet[l2:l2+40])
    # Exhaust one tail word without making either header half checksum-neutral.
    base = bytearray(headers[0])
    for word in range(65536):
        base[20:22] = word.to_bytes(2, 'little'); headers.append(bytes(base))
    # Include both zero forms, mixed carry boundaries, and nonneutral random tails.
    for prefix in [bytes(20), bytes([255])*20, bytes(range(20))]:
        for tail in [bytes(20), bytes([255])*20, b'\xff\x00'*10, b'\x00\xff'*10]:
            headers.append(prefix + tail)
    rng = random.Random(0xC1A7)
    headers.extend(rng.randbytes(40) for _ in range(1024))
    env = dict(os.environ, ASAN_OPTIONS='detect_leaks=0')
    run = subprocess.run([str(binary)], input=b''.join(headers), capture_output=True, env=env, check=True)
    assert not run.stderr, run.stderr.decode(errors='replace')
    assert len(run.stdout) == len(headers)*16
    values = list(struct.iter_unpack('<4I', run.stdout))
    assertion_count = 0
    for header, row in zip(headers, values):
        assert row[0] <= 10*65535
        assert (native_sum(header[20:40]) + row[0]) % 65535 == 0
        assertion_count += 2
    hardware = []
    for index, f in enumerate(fixtures):
        packet = bytes.fromhex(f['initial_packet_hex']); l2 = 14 if f['layout']=='Ethernet' else 0
        ip6 = packet[l2:]; final = bytes.fromhex(f['final_l3_hex'])
        assert internet_sum(final) == 0x7b20
        observed = {}
        for name, delta in zip(variants, values[index]):
            after31 = csum_sub(native_sum(ip6), native_sum(ip6[:20]))
            after40 = csum_add(after31, delta)
            after50 = csum_sub(after40, native_sum(ip6[40:48]))
            observed[name] = network_fold(after50)
        assert observed == {'corrected':0x7b20,'range_only':0x7220,'cast_only':0xee05,'original':0xdb05}
        assert all(observed[n] != internet_sum(final) for n in ['range_only','cast_only','original'])
        hardware.append({'layout':f['layout'],'outputs':{k:f'{v:04x}' for k,v in observed.items()},
                         'oracle':'7b20','original_reproduces_device_failure':True})
        assertion_count += 6
    # Full byte sums through modeled H31/H40, with optional independent H50 removal.
    chain_cases = 0
    selected = list(range(2)) + list(range(65538,len(headers)))
    for index in selected:
        header = headers[index]; delta = values[index][0]
        for ethernet in [False,True]:
            for fragment in [False,True]:
                for payload_size in [0,1,2,7,8,193,194]:
                    payload = bytes((i*29+index*7)&255 for i in range(payload_size))
                    extension = bytes.fromhex('0600000012345678') if fragment else b''
                    l3 = header + extension + payload
                    frame = (bytes.fromhex('12121212121234343434343486dd') if ethernet else b'') + l3
                    l2 = 14 if ethernet else 0
                    after = csum_add(csum_sub(native_sum(frame[l2:]), native_sum(header[:20])), delta)
                    if fragment: after = csum_sub(after,native_sum(extension))
                    ipv4 = bytearray.fromhex('450000140000000040060000c0000201c0000202')
                    ipv4[2:4] = (20+len(payload)).to_bytes(2,'big')
                    ipv4[10:12] = ((~internet_sum(ipv4))&65535).to_bytes(2,'big')
                    final = bytes(ipv4)+payload
                    assert internet_sum(ipv4)==0
                    assert network_fold(after)%65535 == internet_sum(final)
                    assertion_count += 2; chain_cases += 1
    # Direct error-fixture guard against silently omitting H40 entirely.
    f=fixtures[0];ip6=bytes.fromhex(f['initial_packet_hex'])
    no_update=network_fold(csum_sub(csum_sub(native_sum(ip6),native_sum(ip6[:20])),native_sum(ip6[40:48])))
    assert no_update%65535 != internet_sum(bytes.fromhex(f['final_l3_hex']))
    assertion_count += 1
    report = {
        'status':'host_clat_checksum_checks_passed',
        'created_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'source':str(SOURCE.relative_to(ROOT)), 'source_sha256':sha(SOURCE),
        'baseline_sha256':sha(before),'audit_sha256':sha(AUDIT),
        'test_sha256':sha(Path(__file__).resolve()),'extracted_c_sha256':sha(excerpt),
        'binary_sha256':sha(binary),'compiler_argv':argv,
        'compiler_version':subprocess.check_output(['cc','--version'],text=True).splitlines()[0],
        'actual_source_loop_executed':True,'egress_and_license_prefix_unchanged':True,
        'headers_tested':len(headers),'modeled_chain_cases':chain_cases,'assertions':assertion_count,
        'mutation_cases':hardware,'skip_all_update_rejected':True,
        'both_ones_complement_zeros_supported':True,
        'limitations':['Host native-u16 loop execution with 20/40-byte layout assertions; actual Android BPF builds are separate.',
                       'H31/H40/H50 checksum arithmetic is modeled; real SKB, verifier, packet mutation and device execution are not tested here.',
                       'Sanitizers are ASan/UBSan; LeakSanitizer disabled for sandbox tracing.'],
        'phone_operations':0,'system_images_built':0,
    }
    REPORT.write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({k:report[k] for k in ['status','headers_tested','modeled_chain_cases','assertions']},indent=2))


if __name__ == '__main__':
    main()
