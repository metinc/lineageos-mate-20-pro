#!/usr/bin/env python3
"""Execute extracted helper50 and verifier paths with controlled host SKB stubs."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]


def block(text, pattern, semicolon=False):
    match = re.search(pattern, text, re.M)
    assert match, pattern
    i = text.index('{', match.start()) + 1
    depth = 1
    while depth:
        depth += (text[i] == '{') - (text[i] == '}')
        i += 1
    if semicolon:
        assert text[i] == ';', text[i:i+30]
        i += 1
    return text[match.start():i] + '\n'


def function(text, name):
    return block(text, r'^[A-Za-z_][^;{}]*\b' + re.escape(name) + r'\([^;{}]*\)\s*\{')


def declaration(text, prefix):
    return block(text, '^' + re.escape(prefix) + r'\s*\{', True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=ROOT/'work/kernel-screen-log/kernel/source')
    parser.add_argument('--report', type=Path, default=ROOT/'reports/kernel-bpf-adjust-room-host-tests.json')
    args = parser.parse_args()
    testdir = Path(__file__).resolve().parent/'tests'
    source_names = ['net/core/filter.c', 'kernel/bpf/verifier.c', 'include/linux/filter.h',
                    'include/linux/skbuff.h', 'include/linux/bpf.h', 'include/linux/bpf_verifier.h',
                    'include/uapi/linux/bpf.h', 'arch/arm64/include/asm/cache.h', 'include/linux/cache.h']
    sources = {name: (args.source/name).read_text() for name in source_names}
    hashes = {name: hashlib.sha256((args.source/name).read_bytes()).hexdigest() for name in source_names}
    f, v, fh, sh, bh, vh, uh = [sources[n] for n in source_names[:7]]
    shim = (testdir/'adjust_room_host_shim.h').read_text()
    shim = shim.replace('/* EXTRACTED_GSO_ENUM */', block(sh, r'^enum \{\s*SKB_GSO_TCPV4', True))
    cache = ''
    for name, text in [('L1_CACHE_SHIFT', sources['arch/arm64/include/asm/cache.h']),
                       ('L1_CACHE_BYTES', sources['arch/arm64/include/asm/cache.h']),
                       ('SMP_CACHE_BYTES', sources['include/linux/cache.h']), ('NET_SKB_PAD', sh)]:
        cache += re.search(r'^#define ' + name + r'\b[^\n]*', text, re.M)[0] + '\n'
    shim = shim.replace('/* EXTRACTED_CACHE_GEOMETRY */', cache)
    for name in ['bpf_func_id', 'bpf_prog_type', 'bpf_map_type', 'bpf_adj_room_mode']:
        shim += declaration(uh, 'enum ' + name)
    shim += block(uh, r'^enum \{\s*BPF_REG_0', True)
    shim += '#define MAX_BPF_REG __MAX_BPF_REG\n'
    for name in ['bpf_arg_type', 'bpf_return_type', 'bpf_reg_type', 'bpf_access_type']:
        shim += declaration(bh, 'enum ' + name)
    shim += declaration(bh, 'struct bpf_func_proto')
    shim += fh[fh.index('#define __BPF_MAP_0'):fh.index('\n', fh.index('#define BPF_CALL_5'))+1]
    shim += sh[sh.index('#define SKB_DATA_ALIGN'):sh.index('\n', sh.index('#define SKB_MAX_ALLOC'))+1]
    production = ''
    skb_functions = ['skb_headlen', 'skb_headroom', 'skb_cloned', 'skb_shared',
                     'skb_is_gso', 'skb_is_nonlinear', 'skb_has_frag_list',
                     'skb_network_header', 'skb_network_offset', 'skb_mac_header',
                     'skb_mac_header_was_set', 'skb_transport_header_was_set', 'skb_checksum_start_offset',
                     '__skb_cow', 'skb_cow', 'skb_unclone', 'pskb_may_pull',
                     '__skb_linearize', 'skb_linearize', '__skb_pull', '__skb_postpull_rcsum']
    for name in skb_functions:
        production += function(sh, name)
    production += function(fh, 'bpf_compute_data_end')
    production += re.search(r'^#define BPF_SKB_MAX_LEN[^\n]*', f, re.M)[0] + '\n'
    for name in ['bpf_skb_generic_push', 'bpf_skb_net_hdr_push', 'bpf_skb_adjust_net_pop', '__bpf_skb_adjust_room']:
        production += function(f, name)
    production += block(f, r'^BPF_CALL_4\(bpf_skb_adjust_room,')
    production += declaration(f, 'static const struct bpf_func_proto bpf_skb_adjust_room_proto =')
    classifier = function(f, 'bpf_helper_changes_skb_data')
    dispatch_names = ['sk_filter_func_proto', 'tc_cls_act_func_proto', 'xdp_func_proto', 'cg_skb_func_proto']
    dispatch = ''.join(function(f, n) for n in dispatch_names)
    production += 'static u64 host_unrelated_helper(u64 a,u64 b,u64 c,u64 d,u64 e) { return 0; }\n'
    for name in sorted(set(re.findall(r'func == (\w+)', classifier)) - {'bpf_skb_adjust_room'}):
        production += f'static u64 {name}(u64 a,u64 b,u64 c,u64 d,u64 e) {{ return 0; }}\n'
    for name in sorted(set(re.findall(r'&([a-z0-9_]+_proto)\b', dispatch)) - {'bpf_skb_adjust_room_proto'}):
        production += f'static const struct bpf_func_proto {name} = {{ .func=host_unrelated_helper, .ret_type=RET_INTEGER }};\n'
    production += 'static const struct bpf_func_proto host_unused_proto = { .func=host_unrelated_helper };\n'
    for name in sorted(set(re.findall(r'return (\w+)\(', dispatch)) - set(dispatch_names)):
        if name == 'bpf_get_trace_printk_proto':
            production += f'static const struct bpf_func_proto *{name}(void) {{ CHECK(false); return &host_unused_proto; }}\n'
        else:
            production += f'static const struct bpf_func_proto *{name}(enum bpf_func_id id) {{ CHECK(false); return &host_unused_proto; }}\n'
    production += classifier + dispatch
    # Verify actual program-type registration and dispatcher wiring; unrelated
    # verifier ops are not compiled into this focused harness.
    registrations = {'sk_filter': ('SOCKET_FILTER', 'sk_filter'),
                     'sched_cls': ('SCHED_CLS', 'tc_cls_act'),
                     'sched_act': ('SCHED_ACT', 'tc_cls_act'),
                     'xdp': ('XDP', 'xdp'), 'cg_skb': ('CGROUP_SKB', 'cg_skb')}
    for name, (prog_type, ops) in registrations.items():
        record = block(f, rf'^static struct bpf_prog_type_list {name}_type\b[^{{]*', True)
        assert re.search(rf'\.ops\s*=\s*&{ops}_ops', record), record
        assert re.search(rf'\.type\s*=\s*BPF_PROG_TYPE_{prog_type}', record), record
        record = declaration(f, f'static const struct bpf_verifier_ops {ops}_ops =')
        assert re.search(rf'\.get_func_proto\s*=\s*{ops}_func_proto', record), record
    for text, macro in [(fh, 'MAX_BPF_STACK'), (vh, 'BPF_REG_SIZE'), (vh, 'BPF_REGISTER_MAX_RANGE'), (v, 'CALLER_SAVED_REGS')]:
        production += re.search(r'^#define ' + macro + r'\b[^\n]*', text, re.M)[0] + '\n'
    production += declaration(vh, 'struct bpf_reg_state')
    production += declaration(vh, 'enum bpf_stack_slot_type')
    production += declaration(vh, 'struct bpf_verifier_state')
    production += declaration(v, 'struct bpf_call_arg_meta')
    production += (testdir/'adjust_room_verifier_shim.h').read_text()
    production += block(v, r'^static const int caller_saved\[CALLER_SAVED_REGS\] =', True)
    verifier_functions = ['__mark_reg_unknown_value', 'mark_reg_unknown_value', 'bpf_size_to_bytes',
                          'is_spillable_regtype', 'check_stack_write', 'check_stack_read', 'check_map_access',
                          'may_access_direct_pkt_data', 'check_packet_access', '__is_pointer_value',
                          'is_pointer_value', 'check_ptr_alignment', 'check_mem_access', 'check_func_arg',
                          'check_map_func_compatibility', 'check_raw_mode', 'clear_all_pkt_pointers', 'check_call']
    for name in verifier_functions:
        production += function(v, name)
    cases = (testdir/'adjust_room_cases.c').read_text() + (testdir/'adjust_room_verifier_cases.c').read_text()
    flags = ['-std=gnu11', '-O1', '-g', '-Wall', '-Wextra', '-Werror',
             '-Wno-unused-function', '-Wno-unused-parameter', '-Wno-sign-compare',
             '-Wno-implicit-fallthrough', '-Wno-misleading-indentation', '-fno-strict-aliasing', '-fno-pie', '-no-pie',
             '-fsanitize=address,undefined']
    env = {**os.environ, 'ASAN_OPTIONS': 'detect_leaks=0:abort_on_error=1',
           'UBSAN_OPTIONS': 'halt_on_error=1'}
    mutations = {}
    with tempfile.TemporaryDirectory(prefix='lya-adjust-room-host-') as td:
        temp = Path(td)
        def run(label, body):
            c = temp/(label+'.c'); binary = temp/label
            c.write_text(shim+body+cases)
            build = subprocess.run(['cc', *flags, str(c), '-o', str(binary)], capture_output=True, text=True)
            assert build.returncode == 0, build.stderr
            return subprocess.run([str(binary)], capture_output=True, text=True, env=env, timeout=30)
        result = run('valid', production)
        assert result.returncode == 0, result.stdout+result.stderr
        alternatives = {
            'missing_changes_data_classification': ('\t    func == bpf_skb_adjust_room ||\n', ''),
            'missing_check_call_invalidation': ('\t\tclear_all_pkt_pointers(env);', '\t\t(void)env;'),
            'missing_spill_invalidation': ('\t\treg->type = UNKNOWN_VALUE;\n\t\treg->imm = 0;', '\t\t/* mutation: stale spill preserved */'),
            'missing_delta_range_guard': ('len_diff < -4095 || len_diff > 4095', 'false'),
            'missing_even_delta_guard': ('if (unlikely(len_diff & 1))', 'if (unlikely(false))'),
            'missing_checksum_block_offset': ('old_data + off, len, off);', 'old_data + off, len, 0);'),
            'reset_all_checksum_states': ('if (skb->ip_summed == CHECKSUM_UNNECESSARY)', 'if (skb->ip_summed != CHECKSUM_NONE)'),
            'missing_mss_growth_bound': ('diff >= shinfo->gso_size', 'false'),
            'missing_grow_prefix_pull': ('if (unlikely(!pskb_may_pull(skb, off)))', 'if (unlikely(false))'),
            'missing_data_end_refresh': ('\tbpf_compute_data_end(skb);', '\t/* mutation: data_end stale */'),
            'missing_rounded_cow_offset_guard': ('if (unlikely(nhead &&', 'if (unlikely(false && nhead &&'),
            'allow_transport_sentinel_collision': ('skb->transport_header + nhead >= U16_MAX', 'skb->transport_header + nhead > U16_MAX'),
            'missing_unset_transport_restore': ('\tif (transport_unset)\n\t\tskb->transport_header = U16_MAX;', '\tif (transport_unset)\n\t\t(void)skb;'),
            'checksum_before_pull': ('\t__skb_pull(skb, len);\n\t/* off matters for an odd-length MAC prefix; len itself is even. */\n\t__skb_postpull_rcsum(skb, old_data + off, len, off);', '\t__skb_postpull_rcsum(skb, old_data + off, len, off);\n\t__skb_pull(skb, len);'),
            'missing_gso_frag_list_linearize': ('if (skb_is_gso(skb) && skb_has_frag_list(skb))', 'if (false)'),
        }
        for name, (old, new) in alternatives.items():
            assert production.count(old) == 1, (name, production.count(old))
            p = run(name, production.replace(old, new, 1))
            assert p.returncode != 0, name
            mutations[name] = {'rejected': True, 'returncode': p.returncode,
                               'first_error': (p.stderr or p.stdout).splitlines()[0][:300]}
    assert hashes == {name: hashlib.sha256((args.source/name).read_bytes()).hexdigest() for name in source_names}, 'source changed during tests'
    testfiles = [Path(__file__), testdir/'adjust_room_host_shim.h', testdir/'adjust_room_verifier_shim.h', testdir/'adjust_room_cases.c', testdir/'adjust_room_verifier_cases.c']
    report = {
        'status': 'host_adjust_room_checks_passed', 'output': result.stdout,
        'source_sha256': hashes,
        'test_sha256': {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in testfiles},
        'compiler_flags': flags, 'sanitizers': ['address', 'undefined'],
        'extracted_functions': skb_functions + ['bpf_compute_data_end', 'bpf_skb_generic_push', 'bpf_skb_net_hdr_push', 'bpf_skb_adjust_net_pop', '__bpf_skb_adjust_room', 'bpf_skb_adjust_room', 'bpf_helper_changes_skb_data'] + dispatch_names + verifier_functions,
        'actual_BPF_CALL_macros': True, 'actual_helper_id': 50,
        'actual_program_type_registration_checked': registrations,
        'mutation_tests': mutations,
        'allocation_leak_tracking': 'Explicit backing, clone ownership, and allocation counters. LeakSanitizer disabled because sandbox tracing prevents it from running.',
        'limitations': [
            'Host simulation of pskb_expand_head, __pskb_pull_tail, backing/fragment references, frag_list flattening and allocation failure. Real kernel allocator, fragment lists, segmentation, networking and concurrency are not executed.',
            'Checksum primitives are a portable ones-complement model, checked against an independent complete packet byte-pair sum; architecture assembly checksums are not executed.',
            'SKB_MAX_ALLOC uses its production macro with a deliberately synthetic host skb_shared_info layout; its exact device numeric value is not claimed.',
            'Actual check_call, check_func_arg, packet invalidation, stack spill/fill, and check_mem_access are executed from source. This is not the whole BPF program-load verifier or its instruction/control-flow analysis.',
            'A new data reload/bounds proof is supplied as controlled verifier state; acceptance of a complete BPF instruction program is left to device tests.',
            'Actual dispatch functions execute; unrelated helper implementations/prototypes are placeholders. Unused ctx-access and stack-boundary branches fail closed.',
            'No actual BPF interpreter/JIT execution, BPF_PROG_TEST_RUN usercopy, live TC attachment, or device execution. Existing TEST_RUN harness covers its own output-capacity behavior.'
        ]
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2)+'\n')
    print(result.stdout, end='')
    print('Mutation checks:', ', '.join(mutations))


if __name__ == '__main__':
    main()
