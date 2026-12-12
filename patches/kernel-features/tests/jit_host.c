/* SPDX-License-Identifier: GPL-2.0-only */
#include "jit_host_shim.h"
#include "jit_functions.c"
#include "jit_extra_host.h"

static void reset_limits(void)
{
 administrator=true;current_user=&user_a;memlock_bytes=64*PAGE_SIZE;bpf_jit_harden=0;bpf_jit_kallsyms=1;bpf_jit_limit=64*PAGE_SIZE;
}
static void clean(void)
{
 drain_deferred();for(unsigned i=0;i<3;i++)CHECK(atomic_load(&live_memory[i])==0);
 CHECK(atomic_long_read(&user_a.locked_vm)==0&&atomic_long_read(&user_b.locked_vm)==0);
 CHECK(atomic_load(&user_a.refs)==1&&atomic_load(&user_b.refs)==1);
 CHECK(atomic_long_read(&bpf_jit_current)==0&&list_empty(&bpf_kallsyms)&&!bpf_kallsyms_tree.count);
 CHECK(!rcu_readers);reset_limits();
}
static struct bpf_prog *new_program(unsigned pages,bool charge)
{
 struct bpf_prog *p=bpf_prog_alloc(pages*PAGE_SIZE,GFP_USER);CHECK(p&&p->pages==pages&&p->aux->prog==p);CHECK(list_empty(&p->aux->ksym.lnode));
 atomic_set(&p->aux->refcnt,1);p->len=2;p->insnsi[0].code=0xb7;p->insnsi[0].imm=64;p->insnsi[1].code=0x95;
 if(charge)CHECK(!bpf_prog_charge_memlock(p));
 return p;
}
static void put_program(struct bpf_prog *p)
{
 if(p->aux->user)bpf_prog_put(p);else bpf_prog_free(p);
 drain_deferred();
}
static void memory_accounting(void)
{
 reset_limits();vm_failure_after=1;CHECK(!bpf_prog_alloc(PAGE_SIZE,GFP_USER));clean();
 km_failure_after=1;CHECK(!bpf_prog_alloc(PAGE_SIZE,GFP_USER));clean();
 CHECK(!__bpf_prog_charge(NULL,10000));__bpf_prog_uncharge(NULL,10000);CHECK(!atomic_long_read(&user_a.locked_vm));
 memlock_bytes=2*PAGE_SIZE;struct bpf_prog *p=new_program(2,false);CHECK(!bpf_prog_charge_memlock(p));CHECK(atomic_load(&user_a.refs)==2&&atomic_long_read(&user_a.locked_vm)==2);
 CHECK(!bpf_prog_realloc(p,3*PAGE_SIZE,GFP_USER));CHECK(p->pages==2&&atomic_long_read(&user_a.locked_vm)==2&&p->aux->prog==p);
 CHECK(bpf_prog_realloc(p,PAGE_SIZE,GFP_USER)==p&&p->pages==2);put_program(p);clean();
 memlock_bytes=PAGE_SIZE;p=new_program(2,false);CHECK(bpf_prog_charge_memlock(p)==-EPERM);CHECK(!p->aux->user&&atomic_load(&user_a.refs)==1&&!atomic_long_read(&user_a.locked_vm));put_program(p);clean();
 p=new_program(2,true);struct bpf_prog_aux *aux=p->aux;((u8 *)p)[2*PAGE_SIZE-1]=0x5a;
 vm_failure_after=1;CHECK(!bpf_prog_realloc(p,3*PAGE_SIZE,GFP_USER));CHECK(atomic_long_read(&user_a.locked_vm)==2&&p->aux==aux&&aux->prog==p&&((u8 *)p)[2*PAGE_SIZE-1]==0x5a);
 struct bpf_prog *grown=bpf_prog_realloc(p,3*PAGE_SIZE-1,GFP_USER);CHECK(grown&&grown!=p&&grown->pages==3&&grown->aux==aux&&aux->prog==grown);CHECK(((u8 *)grown)[2*PAGE_SIZE-1]==0x5a&&atomic_long_read(&user_a.locked_vm)==3);CHECK(atomic_load(&live_memory[VM_MEMORY])==1&&atomic_load(&live_memory[KM_MEMORY])==1);put_program(grown);clean();
 /* Nullable-user classic filters can grow without touching user accounting. */
 p=new_program(1,false);p->orig_prog=(void *)1;grown=bpf_prog_realloc(p,4*PAGE_SIZE,GFP_USER);CHECK(grown&&grown->pages==4&&!grown->aux->user&&!atomic_long_read(&user_a.locked_vm));put_program(grown);clean();
 current_user=&user_b;p=new_program(2,true);CHECK(atomic_long_read(&user_b.locked_vm)==2&&!atomic_long_read(&user_a.locked_vm));current_user=&user_a;grown=bpf_prog_realloc(p,3*PAGE_SIZE,GFP_USER);CHECK(grown&&atomic_long_read(&user_b.locked_vm)==3&&!atomic_long_read(&user_a.locked_vm));put_program(grown);clean();
 puts("PASS program allocation, memlock growth/limit/rollback, original user and nullable classic paths");
}
static void clone_accounting(void)
{
 for(unsigned charge=0;charge<=1;charge++) {
  for(unsigned keep_clone=0;keep_clone<=1;keep_clone++) {
   struct bpf_prog *original=new_program(1,charge);struct bpf_prog_aux *aux=original->aux;
   vm_failure_after=1;CHECK(!bpf_prog_clone_create(original,GFP_USER));CHECK(aux->prog==original&&atomic_long_read(&user_a.locked_vm)==(long)charge);
   struct bpf_prog *clone=bpf_prog_clone_create(original,GFP_USER);CHECK(clone&&clone!=original&&clone->aux==aux&&aux->prog==original);CHECK(atomic_long_read(&user_a.locked_vm)==(long)charge);
   clone=bpf_prog_realloc(clone,2*PAGE_SIZE,GFP_USER);CHECK(clone&&aux->prog==clone&&atomic_long_read(&user_a.locked_vm)==2*(long)charge);
   clone=bpf_prog_realloc(clone,4*PAGE_SIZE,GFP_USER);CHECK(clone&&aux->prog==clone&&atomic_long_read(&user_a.locked_vm)==4*(long)charge);
   vm_failure_after=1;CHECK(!bpf_prog_realloc(clone,5*PAGE_SIZE,GFP_USER));CHECK(aux->prog==clone&&atomic_long_read(&user_a.locked_vm)==4*(long)charge);
   struct bpf_prog *winner=keep_clone?clone:original,*loser=keep_clone?original:clone;
   bpf_jit_prog_release_other(winner,loser);CHECK(winner->aux==aux&&aux->prog==winner);CHECK(atomic_long_read(&user_a.locked_vm)==(keep_clone?4:1)*(long)charge);CHECK(atomic_load(&live_memory[VM_MEMORY])==1&&atomic_load(&live_memory[KM_MEMORY])==1);put_program(winner);clean();
  }
 }
 puts("PASS shared-aux blinding clone growth, both winner paths, failure rollback and single final free");
}
static void fill_illegal(void *p,unsigned n){memset(p,0xa5,n);}
static void budget(void)
{
 CHECK(!bpf_jit_charge_init());CHECK(bpf_jit_limit_max==64*1024*1024UL&&bpf_jit_limit==16*1024*1024UL);
 administrator=false;bpf_jit_limit=PAGE_SIZE;u8 *image=NULL;
 struct bpf_binary_header *h=bpf_jit_binary_alloc(32,&image,4,fill_illegal);CHECK(h&&h->pages==1&&atomic_long_read(&bpf_jit_current)==1);CHECK((uintptr_t)image%4==0&&image>=h->image&&image+32<=(u8 *)h+PAGE_SIZE);
 u8 *sentinel=(void *)0x1000;CHECK(!bpf_jit_binary_alloc(32,&sentinel,4,fill_illegal));CHECK(sentinel==(void *)0x1000&&atomic_long_read(&bpf_jit_current)==1);
 bpf_jit_binary_free(h);CHECK(!atomic_long_read(&bpf_jit_current));
 module_failure_after=1;CHECK(!bpf_jit_binary_alloc(32,&image,4,fill_illegal));CHECK(!atomic_long_read(&bpf_jit_current));
 bpf_jit_limit=0;CHECK(!bpf_jit_binary_alloc(32,&image,4,fill_illegal));CHECK(!atomic_long_read(&bpf_jit_current));
 administrator=true;h=bpf_jit_binary_alloc(PAGE_SIZE,&image,4,fill_illegal);CHECK(h&&h->pages==2&&atomic_long_read(&bpf_jit_current)==2);bpf_jit_binary_free(h);clean();
 for(unsigned n=1;n<=8193;n+=127) {
  h=bpf_jit_binary_alloc(n,&image,4,fill_illegal);CHECK(h);unsigned size=round_up(n+sizeof(*h)+128,PAGE_SIZE);CHECK(h->pages==size/PAGE_SIZE&&atomic_long_read(&bpf_jit_current)==(long)h->pages);CHECK((uintptr_t)image%4==0&&image>=h->image&&image+n<=(u8 *)h+size);
  for(unsigned i=0;i<n;i++)CHECK(image[i]==0xa5);
  bpf_jit_binary_free(h);CHECK(!atomic_long_read(&bpf_jit_current));
 }
 clean();puts("PASS JIT budget, privilege exception, module allocation rollback, placement and release");
}
static void *budget_thread(void *unused)
{
 (void)unused;administrator=false;
 for(unsigned i=0;i<2000;i++) {u8 *image;struct bpf_binary_header *h=bpf_jit_binary_alloc(64,&image,4,fill_illegal);if(h){CHECK(h->pages==1);CHECK(atomic_load(&live_memory[MODULE_MEMORY])<=4);if(i%2)sched_yield();bpf_jit_binary_free(h);}}
 return NULL;
}
static void concurrent_budget(void)
{
 bpf_jit_limit=4*PAGE_SIZE;pthread_t t[8];for(unsigned i=0;i<8;i++)CHECK(!pthread_create(&t[i],NULL,budget_thread,NULL));for(unsigned i=0;i<8;i++)CHECK(!pthread_join(t[i],NULL));clean();puts("PASS 16000 concurrent bounded JIT allocation attempts and final zero accounting");
}
static struct bpf_prog *jitted_program(bool allowed,unsigned tag)
{
 struct bpf_prog *p=new_program(1,true);u8 *image;struct bpf_binary_header *h=bpf_jit_binary_alloc(128,&image,4,fill_illegal);CHECK(h);p->bpf_func=image;p->jited=true;p->aux->jited_len=128;p->aux->kallsyms_allowed=allowed;memset(p->aux->tag,tag,8);return p;
}
static void symbols(void)
{
 unsigned long value=0,size=0,offset=0;char type=0,sym[KSYM_NAME_LEN];
 CHECK(bpf_get_kallsym(0,&value,&type,sym)==-ERANGE);
 struct bpf_prog *p=jitted_program(false,0x11);bpf_prog_kallsyms_add(p);CHECK(!p->aux->ksym_registered);put_program(p);clean();
 /* An interpreter fallback and a zero-length image cannot publish symbols. */
 p=new_program(1,true);p->aux->kallsyms_allowed=true;bpf_prog_kallsyms_add(p);CHECK(!p->aux->ksym_registered);put_program(p);clean();
 p=jitted_program(true,0x11);p->aux->jited_len=0;bpf_prog_kallsyms_add(p);CHECK(!p->aux->ksym_registered);put_program(p);clean();
 p=jitted_program(true,0x11);administrator=false;bpf_prog_kallsyms_add(p);CHECK(p->aux->ksym_registered);unsigned long begin=(unsigned long)p->bpf_func;
 CHECK(bpf_kallsyms_tree.count==1&&!list_empty(&bpf_kallsyms));CHECK(!strcmp(p->aux->ksym.name,"bpf_prog_1111111111111111"));
 CHECK(!bpf_get_kallsym(0,&value,&type,sym)&&value==begin&&type==BPF_SYM_ELF_TYPE&&!strcmp(sym,p->aux->ksym.name));CHECK(bpf_get_kallsym(1,&value,&type,sym)==-ERANGE);
 CHECK(!__bpf_address_lookup(begin-1,&size,&offset,sym));
 for(unsigned i=0;i<=128;i++){CHECK(__bpf_address_lookup(begin+i,&size,&offset,sym)==sym&&size==128&&offset==i);CHECK(is_bpf_text_address(begin+i));}
 CHECK(!__bpf_address_lookup(begin+129,&size,&offset,sym)&&!is_bpf_text_address(begin+129));
 CHECK(__bpf_address_lookup(begin,NULL,NULL,sym)==sym);
 for(unsigned harden=1;harden<=2;harden++){bpf_jit_harden=harden;CHECK(!bpf_jit_kallsyms_enabled());CHECK(bpf_get_kallsym(0,&value,&type,sym)==-ERANGE);CHECK(is_bpf_text_address(begin));}
 bpf_jit_harden=0;bpf_jit_kallsyms=0;CHECK(bpf_get_kallsym(0,&value,&type,sym)==-ERANGE);bpf_jit_kallsyms=1;
 /* The final putter is unprivileged and knobs change after publication:
  * neither can skip registry removal before the RCU callback is queued. */
 bpf_jit_harden=2;bpf_prog_put(p);CHECK(!p->aux->ksym_registered&&!bpf_kallsyms_tree.count&&list_empty(&bpf_kallsyms));CHECK(!is_bpf_text_address(begin));CHECK(deferred_count==1);drain_deferred();clean();
 /* Address ordering is independent of insertion/list-enumeration order. */
 struct bpf_prog *programs[3];for(unsigned i=0;i<3;i++)programs[i]=jitted_program(true,i+1);
 for(int i=2;i>=0;i--)bpf_prog_kallsyms_add(programs[i]);CHECK(bpf_kallsyms_tree.count==3);
 for(unsigned i=0;i<3;i++){CHECK(!bpf_get_kallsym(i,&value,&type,sym));CHECK(value==(unsigned long)programs[2-i]->bpf_func);CHECK(is_bpf_text_address((unsigned long)programs[i]->bpf_func+64));}
 begin=(unsigned long)programs[1]->bpf_func;bpf_prog_kallsyms_del(programs[1]);bpf_prog_kallsyms_del(programs[1]);CHECK(bpf_kallsyms_tree.count==2&&!is_bpf_text_address(begin));
 for(unsigned i=0;i<3;i++)put_program(programs[i]);clean();
 puts("PASS symbol publication capability, exact image ranges, runtime visibility knobs and removal-before-RCU/free");
}
static void iterator_reset(void)
{
 struct bpf_prog *p[2]={jitted_program(true,0x22),jitted_program(true,0x33)};
 bpf_prog_kallsyms_add(p[0]);bpf_prog_kallsyms_add(p[1]);
 struct kallsym_iter iter={0};module_count=3;reset_iter(&iter,0);iterator_walk(&iter,p);
 /* A fresh traversal must discard the cached module end when modules grew. */
 module_count=5;reset_iter(&iter,0);CHECK(iter.pos_mod_end==0&&iter.pos==0&&!iter.name[0]);iterator_walk(&iter,p);
 reset_iter(&iter,0);CHECK(update_iter(&iter,1)&&iter.value==0x1040);CHECK(update_iter(&iter,0)&&iter.value==0x1000);
 bpf_jit_kallsyms=0;CHECK(!update_iter(&iter,kallsyms_num_syms+module_count));bpf_jit_kallsyms=1;
 put_program(p[0]);put_program(p[1]);module_count=3;clean();puts("PASS actual kallsyms core/module/BPF iteration and seek-to-zero module-boundary reset");
}
int main(void)
{
 memory_accounting();clone_accounting();budget();concurrent_budget();symbols();sysctls();iterator_reset();
 printf("JIT_HOST_PASSED assertions=%lu\n",atomic_load(&checks));return 0;
}
