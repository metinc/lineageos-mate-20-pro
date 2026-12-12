/* SPDX-License-Identifier: GPL-2.0-only */
#include "object_host_shim.h"
#include "object_sha.c"
#include "object_functions.c"
#include "object_tag_vectors.h"

static union bpf_attr map_request(unsigned type)
{
 union bpf_attr a={0};a.map_type=type;a.key_size=12;a.value_size=8;a.max_entries=100;return a;
}
static struct bpf_map *map_pointer(int fd)
{
 struct fd f=fdget(fd);CHECK(f.file&&f.file->f_op==&bpf_map_fops);struct bpf_map *m=f.file->private_data;fdput(f);return m;
}
static struct bpf_prog *prog_pointer(int fd)
{
 struct fd f=fdget(fd);CHECK(f.file&&f.file->f_op==&bpf_prog_fops);struct bpf_prog *p=f.file->private_data;fdput(f);return p;
}
static struct bpf_prog *alloc_prog(unsigned count)
{
 struct bpf_prog *p=calloc(1,sizeof(*p)+count*sizeof(struct bpf_insn));CHECK(p);
 p->aux=calloc(1,sizeof(*p->aux));CHECK(p->aux);p->aux->prog=p;atomic_set(&p->aux->refcnt,1);p->aux->charged=p->aux->secured=true;p->type=BPF_PROG_TYPE_SOCKET_FILTER;p->len=count;atomic_fetch_add(&live_progs,1);return p;
}
static int new_prog(void)
{
 struct bpf_prog *p=alloc_prog(2);p->insnsi[0]=(struct bpf_insn){.code=0xb7,.imm=64};p->insnsi[1]=(struct bpf_insn){.code=0x95};
 CHECK(!bpf_object_calc_tag(p));CHECK(!bpf_object_alloc_id(&prog_idr,&prog_idr_lock,p,&p->aux->id));int fd=bpf_prog_new_fd(p);CHECK(fd>=3);return fd;
}
static void no_live_objects(void)
{
 drain_deferred();CHECK(atomic_load(&live_maps)==0);CHECK(atomic_load(&live_progs)==0);CHECK(atomic_load(&live_files)==0);CHECK(atomic_load(&live_vm)==0);
 for(unsigned i=1;i<ID_LIMIT;i++)CHECK(!map_idr.slots[i]&&!prog_idr.slots[i]);
}
static void ids_and_lifetimes(void)
{
 union bpf_attr a=map_request(BPF_MAP_TYPE_LRU_HASH);int first=map_create(&a);CHECK(first>=3);struct bpf_map *m=map_pointer(first);u32 id=m->id;CHECK(id>0);
 union bpf_attr by={.map_id=id};int second=bpf_map_get_fd_by_id(&by);CHECK(second>=3);CHECK(atomic_read(&m->refcnt)==2&&atomic_read(&m->usercnt)==2);
 close_fd(first);CHECK(m->id==id&&atomic_read(&m->refcnt)==1);close_fd(second);CHECK(!m->id&&atomic_read(&m->refcnt)==0);CHECK(bpf_map_get_fd_by_id(&by)==-ENOENT);drain_deferred();
 CHECK(bpf_map_get_fd_by_id(&(union bpf_attr){.map_id=0})==-ENOENT);
 CHECK(bpf_map_get_fd_by_id(&(union bpf_attr){.map_id=0xffffffffU})==-ENOENT);
 int pfd=new_prog();struct bpf_prog *p=prog_pointer(pfd);u32 pid=p->aux->id;
 by=(union bpf_attr){.prog_id=pid};int dup=bpf_prog_get_fd_by_id(&by);CHECK(dup>=3);close_fd(pfd);CHECK(p->aux->id==pid);close_fd(dup);CHECK(!p->aux->id);CHECK(bpf_prog_get_fd_by_id(&by)==-ENOENT);drain_deferred();
 /* The same numeric ID in the two registries denotes distinct objects. */
 map_idr.next=prog_idr.next=123;
 a=map_request(BPF_MAP_TYPE_ARRAY);first=map_create(&a);pfd=new_prog();m=map_pointer(first);p=prog_pointer(pfd);CHECK(m->id==123&&p->aux->id==123);
 union bpf_attr out={0},next={.start_id=122};CHECK(!bpf_obj_get_next_id(&next,&out,&map_idr,&map_idr_lock)&&out.next_id==123);CHECK(!bpf_obj_get_next_id(&next,&out,&prog_idr,&prog_idr_lock)&&out.next_id==123);
 next.start_id=123;CHECK(bpf_obj_get_next_id(&next,&out,&map_idr,&map_idr_lock)==-ENOENT);
 next.start_id=INT_MAX;CHECK(bpf_obj_get_next_id(&next,&out,&map_idr,&map_idr_lock)==-EINVAL);
 next.start_id=0xffffffffU;CHECK(bpf_obj_get_next_id(&next,&out,&map_idr,&map_idr_lock)==-EINVAL);
 next=(union bpf_attr){.start_id=0,.open_flags=1};CHECK(bpf_obj_get_next_id(&next,&out,&map_idr,&map_idr_lock)==-EINVAL);
 next=(union bpf_attr){0};CHECK(bpf_obj_get_next_id(&next,(void *)0x1000,&map_idr,&map_idr_lock)==-EFAULT);
 close_fd(first);close_fd(pfd);drain_deferred();
 /* Used-map references survive final program FD close until its RCU callback. */
 first=map_create(&a);m=map_pointer(first);id=m->id;pfd=new_prog();p=prog_pointer(pfd);p->aux->used_maps=malloc(sizeof(m));CHECK(p->aux->used_maps);p->aux->used_maps[0]=m;p->aux->used_map_cnt=1;atomic_inc(&m->refcnt);
 close_fd(first);CHECK(m->id==id&&atomic_read(&m->usercnt)==0);close_fd(pfd);CHECK(m->id==id);drain_deferred();CHECK(bpf_map_get_fd_by_id(&(union bpf_attr){.map_id=id})==-ENOENT);
 no_live_objects();puts("PASS ID namespaces, FD and program-held map lifetimes, deferred release");
}
static void creation_and_reference_errors(void)
{
 union bpf_attr a=map_request(BPF_MAP_TYPE_ARRAY);
 security_failure=-EPERM;CHECK(map_create(&a)==-EPERM);no_live_objects();
 charge_failure=-EPERM;CHECK(map_create(&a)==-EPERM);no_live_objects();
 idr_failure=-ENOMEM;CHECK(map_create(&a)==-ENOMEM);no_live_objects();
 fd_failure=-EMFILE;CHECK(map_create(&a)==-EMFILE);no_live_objects();
 /* Actual map_create publishes the ID, then fails to create its own FD.
  * The injected second opener owns a live reference already. */
 capture_then_fail=true;CHECK(map_create(&a)==-EMFILE);CHECK(publication_capture_fd>=3);struct bpf_map *m=map_pointer(publication_capture_fd);CHECK(m->id&&atomic_read(&m->refcnt)==1&&atomic_read(&m->usercnt)==1);close_fd(publication_capture_fd);publication_capture_fd=-1;no_live_objects();
 int fd=map_create(&a);m=map_pointer(fd);union bpf_attr by={.map_id=m->id};fd_failure=-EACCES;CHECK(bpf_map_get_fd_by_id(&by)==-EACCES);CHECK(atomic_read(&m->refcnt)==1&&atomic_read(&m->usercnt)==1);
 atomic_set(&m->refcnt,0);CHECK(bpf_map_get_fd_by_id(&by)==-ENOENT);CHECK(atomic_read(&m->refcnt)==0&&atomic_read(&m->usercnt)==1);
 atomic_set(&m->refcnt,BPF_MAX_REFCNT);CHECK(bpf_map_get_fd_by_id(&by)==-EBUSY);CHECK(atomic_read(&m->refcnt)==BPF_MAX_REFCNT&&atomic_read(&m->usercnt)==1);
 atomic_set(&m->refcnt,1);close_fd(fd);no_live_objects();
 fd=new_prog();struct bpf_prog *p=prog_pointer(fd);by=(union bpf_attr){.prog_id=p->aux->id};fd_failure=-EMFILE;CHECK(bpf_prog_get_fd_by_id(&by)==-EMFILE);CHECK(atomic_read(&p->aux->refcnt)==1);
 atomic_set(&p->aux->refcnt,0);CHECK(bpf_prog_get_fd_by_id(&by)==-ENOENT);CHECK(atomic_read(&p->aux->refcnt)==0);
 atomic_set(&p->aux->refcnt,32768);CHECK(bpf_prog_get_fd_by_id(&by)==-EBUSY);CHECK(atomic_read(&p->aux->refcnt)==32768);
 atomic_set(&p->aux->refcnt,1);close_fd(fd);no_live_objects();
 atomic_t ref;atomic_set(&ref,-1);CHECK(bpf_object_inc_not_zero(&ref)==-EBUSY&&atomic_read(&ref)==-1);
 puts("PASS creation failure paths, publication race, no resurrection and reference cap");
}
static void access_checks(void)
{
 union bpf_attr a=map_request(BPF_MAP_TYPE_ARRAY);int fd=map_create(&a);struct bpf_map *m=map_pointer(fd);int pfd=new_prog();struct bpf_prog *p=prog_pointer(pfd);
 union bpf_attr by={.map_id=m->id,.open_flags=BPF_F_RDONLY};int rd=bpf_map_get_fd_by_id(&by);CHECK(rd>=3&&fdtable[rd]->flags==O_RDONLY);close_fd(rd);
 by.open_flags=BPF_F_WRONLY;int wr=bpf_map_get_fd_by_id(&by);CHECK(wr>=3&&fdtable[wr]->flags==O_WRONLY);close_fd(wr);
 by.open_flags=BPF_F_RDONLY|BPF_F_WRONLY;CHECK(bpf_map_get_fd_by_id(&by)==-EINVAL);by.open_flags=0x80000000U;CHECK(bpf_map_get_fd_by_id(&by)==-EINVAL);
 union bpf_attr pb={.prog_id=p->aux->id,.open_flags=BPF_F_RDONLY};CHECK(bpf_prog_get_fd_by_id(&pb)==-EINVAL);
 privileged=false;by.open_flags=0;pb.open_flags=0;CHECK(bpf_map_get_fd_by_id(&by)==-EPERM);CHECK(bpf_prog_get_fd_by_id(&pb)==-EPERM);union bpf_attr next={0};CHECK(bpf_obj_get_next_id(&next,&next,&map_idr,&map_idr_lock)==-EPERM);CHECK(bpf_obj_get_next_id(&next,&next,&prog_idr,&prog_idr_lock)==-EPERM);
 privileged=true;close_fd(fd);close_fd(pfd);no_live_objects();puts("PASS capability and by-ID FD access flag checks");
}
static int info_call(int fd,void *buffer,u32 length,union bpf_attr *reply)
{
 union bpf_attr a={0};a.info.bpf_fd=fd;a.info.info=(uintptr_t)buffer;a.info.info_len=length;*reply=a;return bpf_obj_get_info_by_fd(&a,reply);
}
static void metadata(void)
{
 _Static_assert(sizeof(struct bpf_map_info)==24&&sizeof(struct bpf_prog_info)==24,"wire prefix");
 _Static_assert(offsetof(struct bpf_prog_info,jited_prog_len)==16,"JIT ABI");
 _Static_assert(offsetof(struct bpf_prog_info,xlated_prog_len)==20,"xlated ABI");
 _Static_assert(offsetof(union bpf_attr,info.info)==8,"INFO ABI");
 union bpf_attr a=map_request(BPF_MAP_TYPE_LRU_HASH);int fd=map_create(&a),pfd=new_prog();struct bpf_map *m=map_pointer(fd);struct bpf_prog *p=prog_pointer(pfd);
 unsigned char buf[PAGE_SIZE+64];union bpf_attr reply;
 struct bpf_map_info expected={.type=m->map_type,.id=m->id,.key_size=12,.value_size=8,.max_entries=100};
 for(unsigned len=0;len<=64;len++) {
  memset(buf,0,sizeof(buf));buf[len]=0xa5;CHECK(!info_call(fd,buf,len,&reply));CHECK(reply.info.info_len==(len<24?len:24));CHECK(!memcmp(buf,&expected,len<24?len:24));CHECK(buf[len]==0xa5);
 }
 memset(buf,0,sizeof(buf));CHECK(!info_call(fd,buf,PAGE_SIZE,&reply)&&reply.info.info_len==24);
 memset(buf,0,sizeof(buf));CHECK(info_call(fd,buf,PAGE_SIZE+1,&reply)==-E2BIG);
 memset(buf,0,sizeof(buf));buf[24]=1;CHECK(info_call(fd,buf,64,&reply)==-E2BIG);memset(buf,0,sizeof(buf));buf[63]=1;CHECK(info_call(fd,buf,64,&reply)==-E2BIG);
 CHECK(info_call(fd,(void *)0x1000,24,&reply)==-EFAULT);CHECK(!info_call(fd,NULL,0,&reply)&&reply.info.info_len==0);
 memset(buf,0,sizeof(buf));fault_start=(uintptr_t)(buf+32);fault_end=fault_start+1;fault_read=true;CHECK(info_call(fd,buf,64,&reply)==-EFAULT);fault_read=false;
 fault_start=(uintptr_t)buf;fault_end=fault_start+24;fault_write=true;CHECK(info_call(fd,buf,24,&reply)==-EFAULT);fault_write=false;
 fault_start=(uintptr_t)&reply.info.info_len;fault_end=fault_start+4;fault_write=true;CHECK(info_call(fd,buf,24,&reply)==-EFAULT);fault_write=false;
 memset(buf,0,sizeof(buf));CHECK(info_call(255,buf,24,&reply)==-EBADFD);int other=new_fd(NULL,&other_fops,O_RDWR);CHECK(info_call(other,buf,24,&reply)==-EINVAL);close_fd(other);
 a=(union bpf_attr){0};a.info.bpf_fd=fd;a.info.info=(uintptr_t)buf;a.info.info_len=24;a.flags=1;CHECK(bpf_obj_get_info_by_fd(&a,&reply)==-EINVAL);
 struct bpf_prog_info pe={.type=p->type,.id=p->aux->id,.xlated_prog_len=16};memcpy(pe.tag,p->aux->tag,8);
 for(unsigned len=0;len<=64;len++) {
  memset(buf,0,sizeof(buf));buf[len]=0xa5;CHECK(!info_call(pfd,buf,len,&reply));CHECK(reply.info.info_len==(len<24?len:24));CHECK(!memcmp(buf,&pe,len<24?len:24));CHECK(buf[len]==0xa5);
 }
 p->jited=true;p->aux->jited_len=96;memset(buf,0,sizeof(buf));CHECK(!info_call(pfd,buf,64,&reply));CHECK(((struct bpf_prog_info *)buf)->jited_prog_len==96);p->jited=false;
 privileged=false;memset(buf,0,sizeof(buf));CHECK(!info_call(pfd,buf,64,&reply));struct bpf_prog_info *pi=(void *)buf;CHECK(pi->id==p->aux->id&&!memcmp(pi->tag,p->aux->tag,8)&&pi->jited_prog_len==0&&pi->xlated_prog_len==0);memset(buf,0,sizeof(buf));CHECK(!info_call(fd,buf,64,&reply));CHECK(!memcmp(buf,&expected,24));privileged=true;
 memset(buf,0,sizeof(buf));pi->jited_prog_len=1;CHECK(info_call(pfd,buf,24,&reply)==-EOPNOTSUPP);memset(buf,0,sizeof(buf));pi->xlated_prog_len=1;CHECK(info_call(pfd,buf,24,&reply)==-EOPNOTSUPP);
 memset(buf,0,sizeof(buf));buf[24]=1;CHECK(info_call(pfd,buf,64,&reply)==-E2BIG);CHECK(info_call(pfd,(void *)0x1000,24,&reply)==-EFAULT);CHECK(info_call(pfd,buf,PAGE_SIZE+1,&reply)==-E2BIG);
 fault_start=(uintptr_t)buf;fault_end=fault_start+24;fault_read=true;CHECK(info_call(pfd,buf,24,&reply)==-EFAULT);fault_read=false;
 close_fd(fd);close_fd(pfd);no_live_objects();puts("PASS INFO prefixes, modern zero tails, all short lengths, faults, capabilities and dump rejection");
}
static void tags(void)
{
 for(unsigned n=0;n<TAG_VECTOR_COUNT;n++) {
  const struct tag_vector *v=&tag_vectors[n];struct bpf_prog *p=alloc_prog(v->bytes/8);memcpy(p->insnsi,v->code,v->bytes);
  CHECK(!bpf_object_calc_tag(p));CHECK(!memcmp(p->aux->tag,v->tag,8));CHECK(!memcmp(p->insnsi,v->code,v->bytes));bpf_prog_put(p);drain_deferred();
 }
 struct bpf_prog *p=alloc_prog(2);memset(p->aux->tag,0x42,8);fail_vm=true;CHECK(bpf_object_calc_tag(p)==-ENOMEM);for(unsigned i=0;i<8;i++)CHECK(p->aux->tag[i]==0x42);bpf_prog_put(p);no_live_objects();
 printf("PASS %zu SHA-1 tag vectors against Python hashlib, map-FD normalization and allocation failure\n",TAG_VECTOR_COUNT);
}
struct thread_arg {u32 map_id,prog_id;unsigned n;};
static void *open_close_worker(void *data)
{
 struct thread_arg *t=data;union bpf_attr a={.map_id=t->map_id},p={.prog_id=t->prog_id};
 for(unsigned i=0;i<t->n;i++) {
  if(i%137==0) {fd_failure=-EMFILE;CHECK(bpf_map_get_fd_by_id(&a)==-EMFILE);}
  int fd=bpf_map_get_fd_by_id(&a);CHECK(fd>=3);close_fd(fd);
  fd=bpf_prog_get_fd_by_id(&p);CHECK(fd>=3);close_fd(fd);
 }
 return NULL;
}
static _Atomic u32 racing_id;
static void *create_close_worker(void *unused)
{
 (void)unused;union bpf_attr a=map_request(BPF_MAP_TYPE_ARRAY);
 for(unsigned i=0;i<1000;i++) {int fd=map_create(&a);CHECK(fd>=3);atomic_store(&racing_id,map_pointer(fd)->id);if(i%2)sched_yield();close_fd(fd);}
 return NULL;
}
static void *racing_open_worker(void *unused)
{
 (void)unused;
 for(unsigned i=0;i<4000;i++) {union bpf_attr a={.map_id=atomic_load(&racing_id)};int fd=bpf_map_get_fd_by_id(&a);CHECK(fd>=3||fd==-ENOENT);if(fd>=3)close_fd(fd);}
 return NULL;
}
static void concurrent_ids(void)
{
 union bpf_attr a=map_request(BPF_MAP_TYPE_ARRAY);int fd=map_create(&a),pfd=new_prog();struct bpf_map *m=map_pointer(fd);struct bpf_prog *p=prog_pointer(pfd);
 struct thread_arg arg={m->id,p->aux->id,2000};pthread_t threads[4];
 for(unsigned i=0;i<4;i++)CHECK(!pthread_create(&threads[i],NULL,open_close_worker,&arg));
 for(unsigned i=0;i<4;i++)CHECK(!pthread_join(threads[i],NULL));
 CHECK(atomic_read(&m->refcnt)==1&&atomic_read(&m->usercnt)==1&&atomic_read(&p->aux->refcnt)==1);close_fd(fd);close_fd(pfd);no_live_objects();
 CHECK(!pthread_create(&threads[0],NULL,create_close_worker,NULL));for(unsigned i=1;i<4;i++)CHECK(!pthread_create(&threads[i],NULL,racing_open_worker,NULL));for(unsigned i=0;i<4;i++)CHECK(!pthread_join(threads[i],NULL));no_live_objects();
 puts("PASS 16000 parallel map/program opens, 1000 create/close cycles and 12000 racing ID lookups");
}
int main(void)
{
 ids_and_lifetimes();creation_and_reference_errors();access_checks();metadata();tags();concurrent_ids();
 printf("OBJECT_HOST_PASSED assertions=%lu security_fd_checks=%u\n",atomic_load(&checks),atomic_load(&security_fd_checks));return 0;
}
