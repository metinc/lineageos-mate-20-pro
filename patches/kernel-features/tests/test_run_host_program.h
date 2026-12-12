struct bpf_prog;
struct bpf_verifier_ops {int(*test_run)(struct bpf_prog*,const union bpf_attr*,union bpf_attr*);};
struct bpf_prog_aux {const struct bpf_verifier_ops *ops;};
struct bpf_prog {u32 type;struct bpf_prog_aux *aux;};
static struct bpf_prog fd_prog;
static struct bpf_prog_aux fd_aux;
static int prog_refs=1;
static unsigned run_kind;
static u32 mock_retval=0x12345678;
static u32 seen_length;
static struct bpf_prog *bpf_prog_get(u32 fd){gets++;CHECK(capability_seen&&privileged);if(fd_error)return ERR_PTR(fd_error);if(fd!=7)return ERR_PTR(-EBADF);prog_refs++;return &fd_prog;}
static void bpf_prog_put(struct bpf_prog*p){CHECK(p==&fd_prog&&prog_refs==2);prog_puts++;prog_refs--;}
static u32 mock_run(struct bpf_prog*p,struct sk_buff*s){
 CHECK(rcu_depth==1&&preempt_depth==1);CHECK(p==&fd_prog&&s->dev==&loopback&&s->sk);
 CHECK(s->data+s->len<=s->end&&s->data>=s->head);runs++;seen_length=s->len;
 if(p->type!=BPF_PROG_TYPE_SOCKET_FILTER)CHECK(data_end(s)==s->data+s->len);
 if(run_kind==1&&s->len)s->data[0]++;
 if(run_kind==2){CHECK(skb_headroom(s)>=4);memset(__skb_push(s,4),0x6b,4);bpf_compute_data_end(s);}
 if(run_kind==3)s->data_len=1;
 if(run_kind==4){unsigned h=skb_headroom(s);CHECK(h>=ETH_HLEN);memset(__skb_push(s,h),0x6c,h);}
 return mock_retval;
}
#define BPF_PROG_RUN(prog,ctx) mock_run((prog),(ctx))
static int sysctl_unprivileged_bpf_disabled;
static int security_result;
static int security_bpf(int cmd,const union bpf_attr *attr,unsigned size){(void)cmd;(void)attr;(void)size;return security_result;}
