#!/usr/bin/env python3
"""Host semantic tests of the actual backported body and dispatch functions.

This does not execute the Huawei kernel, its verifier or its skb implementation.
The separate ARM64 object build checks integration against those real headers.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile


def function(text, marker):
    start = text.index(marker)
    opening = text.index("{", start)
    depth = 1
    end = opening + 1
    while depth:
        depth += (text[end] == "{") - (text[end] == "}")
        end += 1
    return text[start:end]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    source = (args.source / "net/core/filter.c").read_text()
    header = (args.source / "include/uapi/linux/bpf.h").read_text()
    enum = re.search(r"enum bpf_func_id\s*\{.*?\};", header, re.S)[0]
    helper = function(source, "BPF_CALL_5(bpf_skb_load_bytes_relative,")
    helper = "static uint64_t bpf_skb_load_bytes_relative(" \
             "const struct sk_buff *skb, u32 offset, void *to, u32 len, " \
             "u32 start_header)\n" + helper[helper.index("{"):]
    proto = re.search(
        r"static const struct bpf_func_proto bpf_skb_load_bytes_relative_proto = \{.*?\};",
        source, re.S,
    )[0]
    dispatch = "\n".join(
        "static const struct bpf_func_proto *\n" + function(source, name + "(enum bpf_func_id")
        for name in ["sk_filter_func_proto", "tc_cls_act_func_proto",
                     "xdp_func_proto", "cg_skb_func_proto"]
    )
    refs = sorted(set(re.findall(r"&([a-zA-Z0-9_]+_proto)", dispatch))
                  - {"bpf_skb_load_bytes_relative_proto"})
    preamble = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <errno.h>
typedef uint8_t u8;
typedef uint32_t u32;
#define unlikely(x) (x)
#define likely(x) (x)
enum { BPF_HDR_START_MAC, BPF_HDR_START_NET };
struct sk_buff { u8 *head; unsigned tail, mac, network; bool mac_set; };
static u8 *skb_tail_pointer(const struct sk_buff *s) { return s->head + s->tail; }
static u8 *skb_mac_header(const struct sk_buff *s) { return s->head + s->mac; }
static u8 *skb_network_header(const struct sk_buff *s) { return s->head + s->network; }
static bool skb_mac_header_was_set(const struct sk_buff *s) { return s->mac_set; }
enum { RET_INTEGER, ARG_PTR_TO_CTX, ARG_ANYTHING, ARG_PTR_TO_RAW_STACK,
       ARG_CONST_STACK_SIZE };
struct bpf_func_proto {
    uint64_t (*func)(); bool gpl_only;
    int ret_type, arg1_type, arg2_type, arg3_type, arg4_type, arg5_type;
};
#define CAP_SYS_ADMIN 0
static bool capable(int unused) { (void)unused; return true; }
static const struct bpf_func_proto *bpf_get_trace_printk_proto(void) { return NULL; }
'''
    stubs = "\n".join("static const struct bpf_func_proto " + name + " = {0};"
                      for name in refs)
    stubs += "\nstatic const struct bpf_func_proto *bpf_get_skb_set_tunnel_proto(" \
             "enum bpf_func_id id) { (void)id; return NULL; }\n"
    cases = r'''
int main(void) {
    u8 packet[66048], output[514];
    for (unsigned i = 0; i < sizeof(packet); i++) packet[i] = (i * 7 + 3) % 251;
    /* Explicit oracle: tail, MAC, network, MAC-set, selector, offset, size,
       expected source index; -1 means error plus complete zero fill. */
    struct { unsigned tail, mac, net, set, selector, off, len; int index; } cases[] = {
        {80, 0, 14, 1, 0, 0, 14, 0},
        {80, 0, 14, 1, 1, 0, 20, 14},
        {80, 0, 14, 1, 1, 8, 8, 22},
        {80, 0, 14, 1, 1, 65, 1, 79},
        {80, 0, 14, 1, 1, 66, 1, -1},
        {80, 0, 14, 1, 1, 65, 2, -1},
        {80, 0, 14, 1, 1, 67, 1, -1},
        {80, 0, 14, 0, 0, 0, 1, -1},
        {80, 0, 14, 0, 1, 0, 1, 14},
        {80, 0, 14, 1, 2, 0, 1, -1},
        {80, 0, 14, 1, UINT32_MAX, 0, 1, -1},
        {80, 0, 14, 1, 1, UINT32_MAX, 1, -1},
        {66048, 0, 0, 1, 1, 65535, 1, 65535},
        {66048, 0, 0, 1, 1, 65536, 1, -1},
        {66048, 0, 0, 1, 1, 65535, 512, 65535},
        {0, 0, 0, 1, 1, 0, 1, -1},
        {80, 20, 34, 1, 0, 0, 14, 20},
        {80, 20, 34, 1, 1, 0, 20, 34},
        {80, 0, 14, 1, 1, 0, 512, -1},
    };
    for (unsigned i = 0; i < sizeof(cases)/sizeof(cases[0]); i++) {
        struct sk_buff skb = {packet, cases[i].tail, cases[i].mac,
                              cases[i].net, cases[i].set};
        memset(output, 0xa5, sizeof(output));
        int64_t ret = bpf_skb_load_bytes_relative(&skb, cases[i].off,
            output + 1, cases[i].len, cases[i].selector);
        assert(output[0] == 0xa5 && output[cases[i].len + 1] == 0xa5);
        if (cases[i].index < 0) {
            assert(ret == -EFAULT);
            for (unsigned j = 0; j < cases[i].len; j++) assert(output[j+1] == 0);
        } else {
            assert(ret == 0);
            assert(!memcmp(output + 1, packet + cases[i].index, cases[i].len));
        }
    }
    assert(BPF_FUNC_get_socket_uid == 47);
    assert(BPF_FUNC_skb_adjust_room == 50);
    assert(BPF_FUNC_skb_load_bytes_relative == 68);
    assert(cg_skb_func_proto(68) == &bpf_skb_load_bytes_relative_proto);
    assert(tc_cls_act_func_proto(68) == &bpf_skb_load_bytes_relative_proto);
    assert(sk_filter_func_proto(68) == NULL);
    assert(xdp_func_proto(68) == NULL);
    for (int id = 48; id < 68; id++) {
        assert(cg_skb_func_proto(id) == NULL);
        if (id == BPF_FUNC_skb_adjust_room)
            assert(tc_cls_act_func_proto(id) == &bpf_skb_adjust_room_proto);
        else
            assert(tc_cls_act_func_proto(id) == NULL);
        assert(sk_filter_func_proto(id) == NULL);
        assert(xdp_func_proto(id) == NULL);
    }
    assert(bpf_skb_load_bytes_relative_proto.arg3_type == ARG_PTR_TO_RAW_STACK);
    assert(bpf_skb_load_bytes_relative_proto.arg4_type == ARG_CONST_STACK_SIZE);
    puts("19 packet cases; dispatch, helper IDs and prototype checks passed");
}
'''
    with tempfile.TemporaryDirectory(prefix="lya-bpf-relative-") as tmp:
        c = Path(tmp) / "test.c"
        binary = Path(tmp) / "test"
        c.write_text(preamble + enum + helper + proto + stubs + dispatch + cases)
        flags = ["-std=gnu11", "-O1", "-g", "-Wall", "-Wextra", "-Werror",
                 "-Wno-implicit-fallthrough", "-fsanitize=address,undefined",
                 "-fno-omit-frame-pointer"]
        subprocess.run(["cc", *flags, str(c), "-o", str(binary)], check=True)
        result = subprocess.run([str(binary)], text=True, capture_output=True)
        if result.returncode:
            print(result.stdout, end="")
            print(result.stderr, end="")
        result.check_returncode()
    report = {
        "status": "passed", "packet_cases": 19, "dispatch_checks": True,
        "sanitizers": ["address", "undefined"], "compiler_flags": flags,
        "asan_options": os.environ.get("ASAN_OPTIONS", ""),
        "filter_sha256": hashlib.sha256(source.encode()).hexdigest(),
        "header_sha256": hashlib.sha256(header.encode()).hexdigest(),
        "harness_sha256": hashlib.sha256(cases.encode()).hexdigest(),
        "scope": "Extracted real helper body and dispatch; host skb stubs. No kernel verifier or runtime execution.",
        "target_runtime_tested": False, "flash_ready": False,
    }
    args.report.write_text(json.dumps(report, indent=2) + "\n")
    print(result.stdout, end="")


if __name__ == "__main__":
    main()
