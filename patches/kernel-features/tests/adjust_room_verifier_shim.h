/* Minimal containers around extracted verifier functions. Unknown map/ctx/
 * stack-boundary branches fail closed; helper50 never needs those branches. */
#define BPF_B 0x10
#define BPF_H 0x08
#define BPF_W 0x00
#define BPF_DW 0x18
#define verbose(...) ((void)0)
struct bpf_map { unsigned map_type,key_size,value_size; };
struct bpf_verifier_ops { const struct bpf_func_proto *(*get_func_proto)(enum bpf_func_id); };
struct bpf_prog_aux { const struct bpf_verifier_ops *ops; };
struct bpf_prog { struct bpf_prog_aux *aux; bool gpl_compatible; unsigned type; };
struct bpf_insn_aux_data { struct bpf_map *map_ptr; };
struct bpf_verifier_env {
 struct bpf_prog *prog; struct bpf_verifier_state cur_state;
 unsigned id_gen; bool allow_ptr_leaks,seen_direct_write,varlen_map_value_access;
 struct bpf_insn_aux_data *insn_aux_data;
};
static unsigned log_level;
static void print_verifier_state(struct bpf_verifier_state *s) { (void)s; CHECK(false); }
static int check_ctx_access(struct bpf_verifier_env *e,int off,int size,enum bpf_access_type t,enum bpf_reg_type *r) { (void)e;(void)off;(void)size;(void)t;(void)r; CHECK(false); return -EACCES; }
static int check_stack_boundary(struct bpf_verifier_env *e,int r,int n,bool z,struct bpf_call_arg_meta *m) { (void)e;(void)r;(void)n;(void)z;(void)m; CHECK(false); return -EACCES; }
