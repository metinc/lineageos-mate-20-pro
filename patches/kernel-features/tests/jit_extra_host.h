/* SPDX-License-Identifier: GPL-2.0-only */
static void reset_limits(void);
#define __user
#define MODULE_NAME_LEN 64
struct ctl_table {
 const char *procname;void *data;int maxlen;unsigned mode;
 int (*proc_handler)(struct ctl_table*,int,void*,size_t*,loff_t*);
 void *extra1,*extra2;
};
struct number_request {bool negative;unsigned long value;};
static unsigned integer_parser_calls,ulong_parser_calls;
/* Text parsing is a controlled shim. The actual kernel int min/max conversion
 * receives these numeric values; no ASCII/user-copy semantics are claimed. */
static int do_proc_dointvec(struct ctl_table *t,int write,void *buffer,size_t *length,loff_t *pos,int (*conv)(bool*,unsigned long*,int*,int,void*),void *data)
{
 (void)length;(void)pos;integer_parser_calls++;CHECK(t->maxlen==sizeof(int));struct number_request *r=buffer;return conv(&r->negative,&r->value,t->data,write,data);
}
/* Delegation/capability check only for ulong. Its unchanged kernel parser's
 * range-skip semantics are source-audited by the Python driver. */
static int proc_doulongvec_minmax(struct ctl_table *t,int write,void *buffer,size_t *length,loff_t *pos)
{
 (void)write;(void)buffer;(void)length;(void)pos;CHECK(t->data==&bpf_jit_limit&&t->maxlen==sizeof(long));ulong_parser_calls++;return -EINTR;
}
static int bpf_jit_enable;
static unsigned long kallsyms_num_syms=2;
static unsigned module_count=3;
static int module_get_kallsym(unsigned int n,unsigned long *value,char *type,char *name,char *module_name,int *exported)
{
 if(n>=module_count)return -ERANGE;*value=0x8000+n*64;*type='t';snprintf(name,KSYM_NAME_LEN,"module_%u",n);strcpy(module_name,"host_module");*exported=1;return 0;
}
static unsigned get_symbol_offset(loff_t n){return n*4;}
static unsigned long kallsyms_sym_address(loff_t n){CHECK(n>=0&&n<(loff_t)kallsyms_num_syms);return 0x1000+n*64;}
static char kallsyms_get_symbol_type(unsigned off){(void)off;return 'T';}
static unsigned kallsyms_expand_symbol(unsigned off,char *name,size_t n){snprintf(name,n,"core_%u",off/4);return off+4;}
#include "jit_extra_functions.c"
static struct ctl_table *table_named(const char *name)
{
 for(unsigned i=0;i<ARRAY_SIZE(jit_tables);i++)if(!strcmp(jit_tables[i].procname,name))return &jit_tables[i];CHECK(false);return NULL;
}
static int invoke_int(struct ctl_table *t,int write,bool negative,unsigned long value)
{
 struct number_request req={negative,value};size_t len=sizeof(req);loff_t pos=0;return t->proc_handler(t,write,&req,&len,&pos);
}
static void sysctls(void)
{
 struct ctl_table *enable=table_named("bpf_jit_enable"),*harden=table_named("bpf_jit_harden"),*symbols=table_named("bpf_jit_kallsyms"),*limit=table_named("bpf_jit_limit");
 CHECK(enable->mode==0644&&harden->mode==0600&&symbols->mode==0600&&limit->mode==0600);
 CHECK(enable->data==&bpf_jit_enable&&harden->data==&bpf_jit_harden&&symbols->data==&bpf_jit_kallsyms);
 CHECK(*(int*)enable->extra1==0&&*(int*)enable->extra2==2&&*(int*)harden->extra1==0&&*(int*)harden->extra2==2&&*(int*)symbols->extra1==0&&*(int*)symbols->extra2==1);
 CHECK(*(unsigned long*)limit->extra1==1&&limit->extra2==&bpf_jit_limit_max);
 for(unsigned i=0;i<3;i++) {struct ctl_table *t=i==0?enable:i==1?harden:symbols;unsigned max=*(int*)t->extra2;
  administrator=true;for(unsigned v=0;v<=max;v++){CHECK(!invoke_int(t,1,false,v));CHECK(*(int*)t->data==(int)v);}
  int old=*(int*)t->data;CHECK(invoke_int(t,1,false,max+1)==-EINVAL&&*(int*)t->data==old);CHECK(invoke_int(t,1,true,1)==-EINVAL&&*(int*)t->data==old);
  administrator=false;unsigned before=integer_parser_calls;CHECK(invoke_int(t,1,false,0)==-EPERM&&integer_parser_calls==before);
  if(t==enable){CHECK(!invoke_int(t,0,false,0)&&integer_parser_calls==before+1);}else CHECK(invoke_int(t,0,false,0)==-EPERM&&integer_parser_calls==before);
 }
 administrator=false;unsigned before=ulong_parser_calls;CHECK(invoke_int(limit,1,false,1)==-EPERM&&ulong_parser_calls==before);CHECK(invoke_int(limit,0,false,0)==-EPERM&&ulong_parser_calls==before);
 administrator=true;CHECK(invoke_int(limit,1,false,1)==-EINTR&&ulong_parser_calls==before+1);CHECK(invoke_int(limit,0,false,0)==-EINTR&&ulong_parser_calls==before+2);
 reset_limits();puts("PASS actual sysctl capability wrappers, table modes/bounds and kernel integer min/max conversion");
}
static void iterator_walk(struct kallsym_iter *iter,struct bpf_prog **p)
{
 unsigned total=kallsyms_num_syms+module_count+2;
 for(unsigned pos=0;pos<total;pos++) {
  CHECK(update_iter(iter,pos));
  if(pos<kallsyms_num_syms){CHECK(iter->value==0x1000+pos*64&&iter->type=='T'&&!iter->module_name[0]);}
  else if(pos<kallsyms_num_syms+module_count){CHECK(iter->value==0x8000+(pos-kallsyms_num_syms)*64&&iter->exported==1&&!strcmp(iter->module_name,"host_module"));}
  else {unsigned index=pos-kallsyms_num_syms-module_count;CHECK(iter->value==(unsigned long)p[index]->bpf_func&&iter->type==BPF_SYM_ELF_TYPE&&iter->exported==0&&!iter->module_name[0]);CHECK(iter->pos_mod_end==(loff_t)(kallsyms_num_syms+module_count));}
 }
 CHECK(!update_iter(iter,total));
}
