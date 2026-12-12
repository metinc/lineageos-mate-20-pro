/* SPDX-License-Identifier: GPL-2.0-only
 * Admit the exact built Android CLAT instruction streams. Only normal map-FD
 * relocation is applied. No program attachment or network traffic.
 */
#include "bpf_test_run_library.c"
#include "clat_elf_vectors.c"
static char clat_log[1048576];

__attribute__((noreturn)) void _start(void)
{
    print("BPF_CLAT_ELF_PROBE_BEGIN\n");
    require("root",syscall3(__NR_getuid,0,0,0),0);
    union bpf_attr attr={0};
    attr.map_type=BPF_MAP_TYPE_HASH;attr.key_size=36;attr.value_size=24;
    attr.max_entries=16;
    long map=bpf(BPF_MAP_CREATE,&attr);
    if(map<0)require("owned CLAT map",map,0);
    map_fd=map;
    unsigned accepted=0;
    for(unsigned i=0;i<sizeof(clat_vectors)/sizeof(clat_vectors[0]);i++) {
        struct clat_vector *v=&clat_vectors[i];
        struct bpf_insn *rel=&v->code[v->relocation];
        require("relocation opcode",rel->code,BPF_LD|BPF_DW|BPF_IMM);
        require("relocation source originally zero",rel->src_reg,0);
        require("relocation upper instruction",rel[1].code,0);
        rel->src_reg=BPF_PSEUDO_MAP_FD;rel->imm=map;rel[1].imm=0;
        memset(&attr,0,sizeof(attr));memset(clat_log,0,sizeof(clat_log));
        attr.prog_type=BPF_PROG_TYPE_SCHED_CLS;attr.insn_cnt=v->count;
        attr.insns=(unsigned long)v->code;attr.license=(unsigned long)clat_license;
        attr.log_buf=(unsigned long)clat_log;attr.log_size=sizeof(clat_log);attr.log_level=1;
        long fd=bpf(BPF_PROG_LOAD,&attr);
        print("CLAT_SECTION_BEGIN ");print(v->section);print("\n");
        print("LOAD_RESULT ");number(fd<0?fd:0);print("\n");
        clat_log[sizeof(clat_log)-1]=0;print(clat_log);print("\n");
        if(fd>=0) {
            struct program_prefix info={0};
            struct {__u32 fd,len;__u64 ptr;} q={fd,sizeof(info),(unsigned long)&info};
            require("read actual CLAT program mode",syscall3(__NR_bpf,15,(long)&q,sizeof(q)),0);
            print("ACTUAL_JIT expected=");number(EXPECT_JIT);print(" actual=");number(info.jit_len>0);print(" bytes=");number(info.jit_len);print("\n");
            require("actual CLAT program type",info.type,BPF_PROG_TYPE_SCHED_CLS);
            close_fd(fd);accepted++;
        }
        print("CLAT_SECTION_END\n");
    }
    print("BPF_CLAT_ELF_PROBE_COMPLETE accepted=");number(accepted);
    print(" total=");number(sizeof(clat_vectors)/sizeof(clat_vectors[0]));print("\n");
    close_fd(map);map_fd=-1;finish(0);
}
