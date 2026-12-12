/* SPDX-License-Identifier: GPL-2.0-only
 * Temporary BPF object metadata/lifetime tests for the Huawei 4.9 backport.
 * No maps pinned, no program attachment, no interface/cgroup mutation.
 * Requires CAP_SYS_ADMIN; this device deliberately retains CONFIG_BPF_JIT=n.
 */
#define _start previous_probe_start
#include "bpf_runtime_probe.c"
#undef _start

enum object_command {
    OBJ_PROG_NEXT = 11, OBJ_MAP_NEXT = 12, OBJ_PROG_FD = 13,
    OBJ_MAP_FD = 14, OBJ_INFO = 15,
};
/* Independent syscall wire layouts, including a zero extension as sent by
 * modern Android callers. Do not derive expected offsets from the kernel. */
union object_attr {
    struct { __u32 id, next_id, open_flags; } ids;
    struct { __u32 fd, length; __u64 address; } info;
    __u64 zero_tail[16];
};
struct map_prefix { __u32 type,id,key_size,value_size,max_entries,map_flags; };
struct prog_prefix { __u32 type,id; __u8 tag[8]; __u32 jited_prog_len,xlated_prog_len; };
_Static_assert(sizeof(struct map_prefix)==24, "map info prefix");
_Static_assert(sizeof(struct prog_prefix)==24, "program info prefix");
_Static_assert(__builtin_offsetof(struct prog_prefix,jited_prog_len)==16, "JIT length offset");
_Static_assert(__builtin_offsetof(struct prog_prefix,xlated_prog_len)==20, "translated length offset");
_Static_assert(__builtin_offsetof(union object_attr,ids.next_id)==4, "next ID offset");
_Static_assert(__builtin_offsetof(union object_attr,ids.open_flags)==8, "open flags offset");
_Static_assert(__builtin_offsetof(union object_attr,info.address)==8, "info pointer offset");
_Static_assert(sizeof(union object_attr)==128, "zero extended modern request");

static long object_call(unsigned command, union object_attr *a)
{
    return syscall3(__NR_bpf,command,(long)a,sizeof(*a));
}
static long info_request(int fd,void *data,unsigned length,unsigned *returned)
{
    union object_attr a={0};a.info.fd=fd;a.info.length=length;a.info.address=(unsigned long)data;
    long ret=object_call(OBJ_INFO,&a);if(returned)*returned=a.info.length;return ret;
}
static void close_fd(int fd) {require("close descriptor",syscall3(__NR_close,fd,0,0),0);}
static long open_id(unsigned command,unsigned id,unsigned flags)
{
    union object_attr a={0};a.ids.id=id;a.ids.open_flags=flags;return object_call(command,&a);
}
static long next_id(unsigned command,unsigned start,unsigned *next)
{
    union object_attr a={0};a.ids.id=start;long ret=object_call(command,&a);*next=a.ids.next_id;return ret;
}
static void require_present(unsigned command,unsigned id)
{
    unsigned next=0;require("enumerate held object's ID",next_id(command,id-1,&next),0);
    require("enumerated exact held ID",next,id);
}
static int create_map(unsigned type,unsigned key,unsigned value,unsigned entries,unsigned flags)
{
    union bpf_attr a={0};a.map_type=type;a.key_size=key;a.value_size=value;
    a.max_entries=entries;a.map_flags=flags;long fd=bpf(BPF_MAP_CREATE,&a);
    if(fd<0)require("create metadata map",fd,0);return fd;
}
static struct map_prefix map_information(int fd)
{
    struct map_prefix p={0};unsigned len=0;require("get map info",info_request(fd,&p,sizeof(p),&len),0);
    require("map info returned prefix",len,sizeof(p));require("positive map ID",p.id>0,1);return p;
}
static struct prog_prefix prog_information(int fd)
{
    struct prog_prefix p={0};unsigned len=0;require("get program info",info_request(fd,&p,sizeof(p),&len),0);
    require("program info returned prefix",len,sizeof(p));require("positive program ID",p.id>0,1);
    require("JIT disabled in retained config",p.jited_prog_len,0);
    require("translated length nonzero and aligned",p.xlated_prog_len>=16 && p.xlated_prog_len%8==0,1);
    return p;
}
static long elem(unsigned cmd,int fd,void *key,void *value)
{
    union bpf_attr a={0};a.map_fd=fd;a.key=(unsigned long)key;a.value=(unsigned long)value;
    return bpf(cmd,&a);
}
static void info_boundaries(int fd)
{
    unsigned char buf[64];unsigned returned;unsigned sizes[]={0,1,4,23,24};
    struct map_prefix reference=map_information(fd);
    for(unsigned n=0;n<sizeof(sizes)/sizeof(sizes[0]);n++) {
        unsigned len=sizes[n];memset(buf,0xa5,sizeof(buf));
        require("short info request",info_request(fd,buf,len,&returned),0);
        require("short returned length",returned,len);
        for(unsigned i=0;i<len;i++)require("short prefix bytes",buf[i],((unsigned char *)&reference)[i]);
        for(unsigned i=len;i<sizeof(buf);i++)require("short request preserves remainder",buf[i],0xa5);
    }
    require("null zero-length output",info_request(fd,0,0,&returned),0);
    require("zero returned length",returned,0);
    memset(buf,0,sizeof(buf));
    require("zero extended info",info_request(fd,buf,sizeof(buf),&returned),0);
    require("extended returned length",returned,24);
    for(unsigned i=24;i<sizeof(buf);i++)require("extended tail unchanged",buf[i],0);
    memset(buf,0,sizeof(buf));buf[24]=1;
    require("unknown nonzero info extension",info_request(fd,buf,sizeof(buf),0),-7);
    require("oversized info",info_request(fd,buf,4097,0),-7);
    require("inaccessible info output",info_request(fd,(void *)1,24,0),-14);
    require("bad descriptor info",info_request(-1,buf,24,0),-77);
    require("ordinary descriptor info",info_request(1,buf,24,0),-22);
    union object_attr a={0};
    require("unimplemented command 10",object_call(10,&a),-22);
    require("unimplemented command 16",object_call(16,&a),-22);
    unsigned next;
    require("next ID signed boundary",next_id(OBJ_MAP_NEXT,0x7fffffffU,&next),-22);
    require("next program ID overflow",next_id(OBJ_PROG_NEXT,0xffffffffU,&next),-22);
    require("zero map ID absent",open_id(OBJ_MAP_FD,0,0),-2);
    require("zero program ID absent",open_id(OBJ_PROG_FD,0,0),-2);
    print("PASS metadata prefix sizes, zero extension, user faults and command boundaries\n");
}
static void map_lifetime(unsigned type,unsigned key_size,unsigned value_size,unsigned flags)
{
    int fd=create_map(type,key_size,value_size,8,flags);
    struct map_prefix p=map_information(fd);
    require("map type",p.type,type);require("map key bytes",p.key_size,key_size);
    require("map value bytes",p.value_size,value_size);require("map capacity",p.max_entries,8);
    require("map flags",p.map_flags,flags);require_present(OBJ_MAP_NEXT,p.id);
    long dup=open_id(OBJ_MAP_FD,p.id,0);if(dup<0)require("open map ID",dup,0);
    close_fd(fd);struct map_prefix q=map_information(dup);require("reopened map same ID",q.id,p.id);
    close_fd(dup);require("map ID removed at final close",open_id(OBJ_MAP_FD,p.id,0),-2);
}
static void map_access_modes(void)
{
    int fd=create_map(BPF_MAP_TYPE_ARRAY,4,8,8,0);
    struct map_prefix p=map_information(fd);info_boundaries(fd);
    require("unknown map open flags",open_id(OBJ_MAP_FD,p.id,0x80000000U),-22);
    require("conflicting map access modes",open_id(OBJ_MAP_FD,p.id,BPF_F_RDONLY|BPF_F_WRONLY),-22);
    int ro=open_id(OBJ_MAP_FD,p.id,BPF_F_RDONLY),wo=open_id(OBJ_MAP_FD,p.id,BPF_F_WRONLY);
    if(ro<0)require("open readonly map",ro,0);if(wo<0)require("open writeonly map",wo,0);
    __u32 key=0;__u64 value=0x123456789abcdef0ULL,got=0;
    require("write through writeonly descriptor",elem(BPF_MAP_UPDATE_ELEM,wo,&key,&value),0);
    require("read through readonly descriptor",elem(BPF_MAP_LOOKUP_ELEM,ro,&key,&got),0);
    require("shared map value",got==value,1);
    require("readonly descriptor denies update",elem(BPF_MAP_UPDATE_ELEM,ro,&key,&value),-1);
    require("writeonly descriptor denies lookup",elem(BPF_MAP_LOOKUP_ELEM,wo,&key,&got),-1);
    close_fd(fd);close_fd(ro);require_present(OBJ_MAP_NEXT,p.id);
    close_fd(wo);require("map removed after all access FDs close",open_id(OBJ_MAP_FD,p.id,0),-2);
    map_lifetime(BPF_MAP_TYPE_ARRAY,4,8,0);map_lifetime(BPF_MAP_TYPE_LRU_HASH,4,4,0);
    map_lifetime(BPF_MAP_TYPE_LPM_TRIE,8,8,BPF_F_NO_PREALLOC);
    print("PASS ARRAY/LRU/LPM metadata, ID enumeration, descriptor ownership and access modes\n");
}
static int load_program(struct bpf_insn *insns,unsigned count)
{
    union bpf_attr a={0};memset(verifier_log,0,sizeof(verifier_log));
    a.prog_type=BPF_PROG_TYPE_SOCKET_FILTER;a.insns=(unsigned long)insns;a.insn_cnt=count;
    a.license=(unsigned long)"GPL";a.log_buf=(unsigned long)verifier_log;
    a.log_size=sizeof(verifier_log);a.log_level=1;long fd=bpf(BPF_PROG_LOAD,&a);
    if(fd<0)require("load metadata program",fd,0);memset(verifier_log,0,sizeof(verifier_log));return fd;
}
static void tag_equal(const unsigned char *got,const unsigned char *expected)
{
    for(unsigned i=0;i<8;i++)require("normalized program SHA1 tag",got[i],expected[i]);
}
static void program_lifetime(void)
{
    /* SHA1 of b70000002a0000009500000000000000, truncated to eight bytes. */
    static const unsigned char expected[]={0xf7,0xb2,0x0f,0x7a,0xf6,0x7e,0x43,0x18};
    struct bpf_insn insns[]={INS(BPF_ALU64|BPF_MOV|BPF_K,0,0,0,42),INS(BPF_JMP|BPF_EXIT,0,0,0,0)};
    int fd=load_program(insns,2);struct prog_prefix p=prog_information(fd);
    require("program type",p.type,BPF_PROG_TYPE_SOCKET_FILTER);tag_equal(p.tag,expected);
    require_present(OBJ_PROG_NEXT,p.id);
    unsigned char extended[64]={0};unsigned returned=0;
    require("extended program metadata",info_request(fd,extended,sizeof(extended),&returned),0);
    require("extended program prefix length",returned,24);
    for(unsigned i=0;i<24;i++)require("extended program prefix bytes",extended[i],((unsigned char *)&p)[i]);
    for(unsigned i=24;i<sizeof(extended);i++)require("extended program tail unchanged",extended[i],0);
    memset(extended,0,sizeof(extended));extended[24]=1;
    require("program unknown nonzero extension",info_request(fd,extended,sizeof(extended),0),-7);
    require("program inaccessible info input",info_request(fd,(void *)1,24,0),-14);
    require("program null zero-length info",info_request(fd,0,0,&returned),0);
    require("program zero returned length",returned,0);
    struct prog_prefix dump={0};dump.jited_prog_len=1;
    require("JIT dump request unsupported",info_request(fd,&dump,sizeof(dump),0),-95);
    memset(&dump,0,sizeof(dump));dump.xlated_prog_len=1;
    require("bytecode dump request unsupported",info_request(fd,&dump,sizeof(dump),0),-95);
    require("program open flags rejected",open_id(OBJ_PROG_FD,p.id,1),-22);
    int second=load_program(insns,2);struct prog_prefix other=prog_information(second);
    require("distinct program IDs",other.id!=p.id,1);tag_equal(other.tag,expected);close_fd(second);
    require("second program ID removed",open_id(OBJ_PROG_FD,other.id,0),-2);
    long dup=open_id(OBJ_PROG_FD,p.id,0);if(dup<0)require("open program ID",dup,0);
    close_fd(fd);other=prog_information(dup);require("program retained by new FD",other.id,p.id);
    close_fd(dup);require("program ID removed at last close",open_id(OBJ_PROG_FD,p.id,0),-2);
    print("PASS program IDs, truthful interpreter lengths, stable SHA1 tag and unsupported dumps\n");
}
static void pause_briefly(void)
{
    struct {long sec,nsec;} ts={0,10000000};long ret=syscall3(__NR_nanosleep,(long)&ts,0,0);
    require("bounded RCU wait",ret==0 || ret==-4,1);
}
static void map_program_ownership(void)
{
    /* Both halves of the pseudo-map immediate are zeroed before SHA1. */
    static const unsigned char expected[]={0xdc,0x48,0x23,0xc6,0x6d,0x3f,0xc5,0x1d};
    int fd=create_map(BPF_MAP_TYPE_ARRAY,4,8,1,0);struct map_prefix m=map_information(fd);
    struct bpf_insn insns[]={INS(BPF_LD|BPF_DW|BPF_IMM,1,BPF_PSEUDO_MAP_FD,0,fd),
        INS(0,0,0,0,0),INS(BPF_ALU64|BPF_MOV|BPF_K,0,0,0,42),INS(BPF_JMP|BPF_EXIT,0,0,0,0)};
    int program=load_program(insns,4);struct prog_prefix p=prog_information(program);tag_equal(p.tag,expected);
    int dup=open_id(OBJ_MAP_FD,m.id,0);if(dup<0)require("reopen referenced map",dup,0);
    insns[0].imm=dup;int second=load_program(insns,4);struct prog_prefix q=prog_information(second);
    tag_equal(q.tag,expected);require("different FD same normalized tag",p.tag[0],q.tag[0]);
    close_fd(second);close_fd(fd);close_fd(dup);
    dup=open_id(OBJ_MAP_FD,m.id,0);if(dup<0)require("program retains its map",dup,0);
    require("program-owned map same ID",map_information(dup).id,m.id);close_fd(dup);
    close_fd(program);require("program ID removed before RCU destruction",open_id(OBJ_PROG_FD,p.id,0),-2);
    long ret=0;unsigned attempts;
    for(attempts=0;attempts<1000;attempts++) {
        ret=open_id(OBJ_MAP_FD,m.id,0);
        if(ret==-2)break;
        if(ret<0)require("map ID while awaiting RCU",ret,-2);
        close_fd(ret);pause_briefly();
    }
    require("program-owned map released after bounded RCU wait",ret,-2);
    print("PASS FD-independent map tags, program-held map lifetime and final RCU release\n");
}
static long call5(long nr,long a,long b,long c,long d,long e)
{
    register long x8 __asm__("x8")=nr;register long x0 __asm__("x0")=a;
    register long x1 __asm__("x1")=b;register long x2 __asm__("x2")=c;
    register long x3 __asm__("x3")=d;register long x4 __asm__("x4")=e;
    __asm__ volatile("svc #0" : "+r"(x0) : "r"(x8),"r"(x1),"r"(x2),"r"(x3),"r"(x4) : "memory","cc");return x0;
}
static void concurrent_id_churn(void)
{
    unsigned long allowed=0;long bytes=syscall3(__NR_sched_getaffinity,0,sizeof(allowed),(long)&allowed);
    require("read CPU mask",bytes>0 && allowed!=0,1);
    unsigned cpus[3],n=0;for(unsigned cpu=0;cpu<64 && n<3;cpu++)if(allowed&(1UL<<cpu))cpus[n++]=cpu;
    require("three CPUs available for ID race",n,3);
    int gate[2];require("create writer start gate",syscall3(__NR_pipe2,(long)gate,0,0),0);
    long pids[2];
    for(unsigned child=0;child<2;child++) {
        long pid=call5(__NR_clone,17,0,0,0,0);if(pid<0)require("fork ID writer",pid,0);
        if(pid==0) {
            close_fd(gate[1]);char ready;
            require("wait ID writer start",syscall3(__NR_read,gate[0],(long)&ready,1),1);close_fd(gate[0]);
            unsigned long mask=1UL<<cpus[child+1];
            require("pin ID writer",syscall3(__NR_sched_setaffinity,0,sizeof(mask),(long)&mask),0);
            for(unsigned i=0;i<1200;i++) {
                int fd=create_map(BPF_MAP_TYPE_ARRAY,4,8,1,0);struct map_prefix p=map_information(fd);
                long dup=open_id(OBJ_MAP_FD,p.id,0);if(dup<0)require("writer reopens owned map",dup,0);
                close_fd(fd);require("writer preserved map",map_information(dup).id,p.id);close_fd(dup);
                /* Another observer may retain the object, so do not assert
                 * ENOENT here. Its own FD is a legitimate live reference. */
            }
            finish(0);
        }
        pids[child]=pid;
    }
    close_fd(gate[0]);
    unsigned long mask=1UL<<cpus[0];require("pin ID observer",syscall3(__NR_sched_setaffinity,0,sizeof(mask),(long)&mask),0);
    const char ready[2]={1,1};require("release ID writers",syscall3(__NR_write,gate[1],(long)ready,2),2);close_fd(gate[1]);
    unsigned cursor=0,opened=0,vanished=0;
    for(unsigned i=0;i<5000;i++) {
        unsigned next=0;long ret=next_id(OBJ_MAP_NEXT,cursor,&next);
        if(ret==-2) {cursor=0;continue;}
        require("concurrent next ID",ret,0);require("monotonic enumeration",next>cursor,1);cursor=next;
        long fd=open_id(OBJ_MAP_FD,next,0);
        if(fd==-2) {vanished++;continue;}
        if(fd<0)require("concurrent get FD",fd,0);
        struct map_prefix p=map_information(fd);require("stable ID after racing open",p.id,next);close_fd(fd);opened++;
    }
    for(unsigned i=0;i<2;i++) {
        int status=0;require("wait ID writer",call5(__NR_wait4,pids[i],(long)&status,0,0,0),pids[i]);
        require("ID writer exit status",status,0);
    }
    require("restore CPU affinity",syscall3(__NR_sched_setaffinity,0,sizeof(allowed),(long)&allowed),0);
    print("PASS 2400 map lifecycles and 5000 concurrent enumeration attempts; opened=");number(opened);
    print(" disappeared-before-open=");number(vanished);print("\n");
}
/* Read before dropping privileges: ordinary adb shell cannot read this
 * Huawei proc entry. Its value is observed, never changed by the probe. */
static unsigned unprivileged_setting(void)
{
    long fd=syscall3(__NR_openat,-100,(long)"/proc/sys/kernel/unprivileged_bpf_disabled",0);
    if(fd<0)require("read BPF privilege setting",fd,0);
    char text[8]={0};long n=syscall3(__NR_read,fd,(long)text,sizeof(text));close_fd(fd);
    require("BPF privilege setting read",n>0,1);
    require("known BPF privilege setting",text[0]=='0' || text[0]=='1',1);
    for(long i=1;i<n;i++)require("BPF setting trailing whitespace",text[i]=='\n' || text[i]==' ' || text[i]=='\t',1);
    return text[0]-'0';
}
struct capability_header { __u32 version; int pid; };
struct capability_word { __u32 effective,permitted,inheritable; };
static void check_privilege_boundary(void)
{
    unsigned disabled=unprivileged_setting();
    int map=create_map(BPF_MAP_TYPE_ARRAY,4,8,1,0);struct map_prefix m=map_information(map);
    struct bpf_insn insns[]={INS(BPF_ALU64|BPF_MOV|BPF_K,0,0,0,42),INS(BPF_JMP|BPF_EXIT,0,0,0,0)};
    int program=load_program(insns,2);struct prog_prefix p=prog_information(program);
    long parent_uid=syscall3(__NR_getuid,0,0,0),parent_euid=syscall3(__NR_geteuid,0,0,0);
    long pid=call5(__NR_clone,17,0,0,0,0);if(pid<0)require("fork privilege test",pid,0);
    if(pid==0) {
        require("drop child user IDs",syscall3(__NR_setresuid,65534,65534,65534),0);
        require("child real user ID",syscall3(__NR_getuid,0,0,0),65534);
        require("child effective user ID",syscall3(__NR_geteuid,0,0,0),65534);
        struct capability_header header={0x20080522U,0};
        struct capability_word capabilities[2]={{0},{0}};
        /* Also handle inherited securebits that might preserve capabilities
         * over setresuid. Clearing capabilities affects only this child. */
        require("clear child capabilities",syscall3(__NR_capset,(long)&header,(long)capabilities,0),0);
        require("read child capabilities",syscall3(__NR_capget,(long)&header,(long)capabilities,0),0);
        for(unsigned i=0;i<2;i++) {
            require("child effective capabilities cleared",capabilities[i].effective,0);
            require("child permitted capabilities cleared",capabilities[i].permitted,0);
            require("child inherited capabilities cleared",capabilities[i].inheritable,0);
        }
        unsigned next=0;
        require("unprivileged map enumeration denied",next_id(OBJ_MAP_NEXT,0,&next),-1);
        require("unprivileged program enumeration denied",next_id(OBJ_PROG_NEXT,0,&next),-1);
        require("unprivileged map reopening denied",open_id(OBJ_MAP_FD,m.id,0),-1);
        require("unprivileged program reopening denied",open_id(OBJ_PROG_FD,p.id,0),-1);
        struct map_prefix mi={0};struct prog_prefix pi={0};unsigned length=0;
        if(disabled) {
            require("global BPF gate denies held map metadata",info_request(map,&mi,sizeof(mi),&length),-1);
            require("global BPF gate denies held program metadata",info_request(program,&pi,sizeof(pi),&length),-1);
        } else {
            require("held map metadata allowed after privilege drop",info_request(map,&mi,sizeof(mi),&length),0);
            require("unprivileged map prefix length",length,sizeof(mi));
            for(unsigned i=0;i<sizeof(mi);i++)require("unprivileged held map metadata",((unsigned char *)&mi)[i],((unsigned char *)&m)[i]);
            require("held program metadata allowed after privilege drop",info_request(program,&pi,sizeof(pi),&length),0);
            require("unprivileged program prefix length",length,sizeof(pi));
            require("unprivileged program type",pi.type,p.type);require("unprivileged program ID",pi.id,p.id);
            tag_equal(pi.tag,p.tag);
            require("unprivileged JIT length hidden",pi.jited_prog_len,0);
            require("unprivileged translated length hidden",pi.xlated_prog_len,0);
        }
        finish(0);
    }
    int status=0;require("wait privilege child",call5(__NR_wait4,pid,(long)&status,0,0,0),pid);
    require("privilege child exit status",status,0);
    require("parent real user ID preserved",syscall3(__NR_getuid,0,0,0),parent_uid);
    require("parent effective user ID preserved",syscall3(__NR_geteuid,0,0,0),parent_euid);
    require_present(OBJ_MAP_NEXT,m.id);require_present(OBJ_PROG_NEXT,p.id);
    require("parent program metadata remains privileged",prog_information(program).xlated_prog_len,p.xlated_prog_len);
    require("global BPF setting unchanged",unprivileged_setting(),disabled);
    close_fd(program);close_fd(map);
    print("PASS child UID65534/capability isolation, ID access checks and held-FD metadata; unprivileged_bpf_disabled=");
    number(disabled);print("\n");
}
__attribute__((noreturn)) void _start(void)
{
    print("BPF object probe: temporary maps and programs; no attachment or pinning\n");
    map_access_modes();program_lifetime();map_program_ownership();check_privilege_boundary();concurrent_id_churn();
    print("BPF_OBJECT_PROBE_PASSED\n");finish(0);
}
