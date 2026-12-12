/* SPDX-License-Identifier: GPL-2.0-only */
#include <assert.h>
#include <stdint.h>
#include <stdbool.h>
#include <stdlib.h>
#include <stdio.h>
#include <string.h>
#include <sched.h>
#include <pthread.h>
#include <linux/errno.h>
#include "lya-trustedcore-wait.h"
#define tlogw(...) ((void)0)
#define tloge(...) ((void)0)
#define tlogd(...) ((void)0)
#define SHADOW_EXIT_RUN 0x1234dead
struct pending_entry { int pid;atomic_t run;wait_queue_head_t wq; };
static struct pending_entry old[19];
static unsigned int old_count;
static struct pending_entry *find_pending_entry(int id)
{ for(unsigned int i=0;i<old_count;i++)if(old[i].pid==id)return &old[i];return NULL; }
static void put_pending_entry(struct pending_entry *p) { (void)p; }
static void foreach_pending_entry(void (*fn)(struct pending_entry *))
{ for(unsigned int i=0;i<old_count;i++)fn(&old[i]); }
#include "legacy-wait.h"
static void destroy_registry(struct lya_tc_wait_registry *r)
{
    for(unsigned int i=0;i<19;i++) { assert(!r->entry[i].waiting);pthread_cond_destroy(&r->entry[i].queue.condition);pthread_mutex_destroy(&r->entry[i].queue.lock); }
    pthread_mutex_destroy(&r->lock);free(r);
}
static struct lya_tc_wait_registry *new_registry(void)
{ struct lya_tc_wait_registry *r=calloc(1,sizeof(*r));assert(r&&!lya_tc_wait_init(r));return r; }
struct thread_arg { struct lya_tc_wait_handle handle;atomic_t ready;bool poison; };
static void *thread(void *opaque)
{
    struct thread_arg *a=opaque;
    unsigned int count=a->poison?1:64;
    for(unsigned int i=1;i<=count;i++) {
        atomic_set(&a->ready,i);
        assert(lya_tc_wait(&a->handle,a->poison?0:2000)==(a->poison?-EIO:0));
    }
    return NULL;
}
static bool waiting(const struct lya_tc_wait_handle *h)
{
    unsigned long flags;bool ret;
    spin_lock_irqsave(&h->owner->lock,flags);ret=h->owner->entry[h->index].waiting;spin_unlock_irqrestore(&h->owner->lock,flags);
    return ret;
}
int main(void)
{
    struct lya_tc_wait_handle h[19],temp,stale;
    struct lya_tc_wait_registry *r=new_registry();unsigned int original=0;
    old_count=19;
    for(unsigned int i=0;i<19;i++) {
        old[i].pid=100+i;atomic_set(&old[i].run,0);init_waitqueue_head(&old[i].wq);
        assert(!lya_tc_wait_attach(r,100+i,&h[i]));
        assert(!smc_wakeup_ca(100+i));assert(!lya_tc_wait_wake(r,100+i,LYA_TC_WAIT_WAKE));
        assert(atomic_read(&old[i].run)==1);assert(!lya_tc_wait(&h[i],1));original++;
        assert(!smc_shadow_exit(100+i));assert(!lya_tc_wait_wake(r,100+i,LYA_TC_WAIT_SHADOW_EXIT));
        assert(atomic_read(&old[i].run)==SHADOW_EXIT_RUN);assert(lya_tc_wait(&h[i],1)==-ESHUTDOWN);original++;
    }
    assert(!smc_wakeup_broadcast()&&!lya_tc_wait_broadcast(r));
    for(unsigned int i=0;i<19;i++) { assert(atomic_read(&old[i].run)==1);assert(!lya_tc_wait(&h[i],1));original++; }
    assert(!smc_wakeup_ca(0)&&!lya_tc_wait_wake(r,0,LYA_TC_WAIT_WAKE));
    assert(smc_wakeup_ca(999)==-1&&lya_tc_wait_wake(r,999,LYA_TC_WAIT_WAKE)==-ENOENT);original+=2;
    assert(lya_tc_wait_attach(r,999,&temp)==-ENOSPC);
    assert(lya_tc_wait_attach(r,100,&temp)==-EEXIST);
    stale=h[0];assert(!lya_tc_wait_detach(&h[0]));assert(!lya_tc_wait_attach(r,999,&temp));
    assert(temp.index==stale.index&&temp.generation!=stale.generation);
    assert(lya_tc_wait(&stale,1)==-ESTALE&&lya_tc_wait_detach(&stale)==-ESTALE);
    assert(lya_tc_wait(&temp,1)==-ETIMEDOUT);
    assert(!lya_tc_wait_wake(r,999,LYA_TC_WAIT_SHADOW_EXIT));assert(!lya_tc_wait_broadcast(r));
    assert(lya_tc_wait(&temp,1)==-ESHUTDOWN);
    assert(!lya_tc_wait_detach(&temp));for(unsigned int i=1;i<19;i++)assert(!lya_tc_wait_detach(&h[i]));
    r->sequence=~0ULL;assert(lya_tc_wait_attach(r,44,&temp)==-EOVERFLOW);destroy_registry(r);
    for(unsigned int i=0;i<19;i++) { pthread_cond_destroy(&old[i].wq.condition);pthread_mutex_destroy(&old[i].wq.lock); }
    /* Broadcast at arbitrary pre-sleep/sleep boundaries; rounds handshake
     * only after each thread has consumed the previous wake.
     */
    r=new_registry();pthread_t threads[8];struct thread_arg args[8]={0};
    for(unsigned int i=0;i<8;i++) { assert(!lya_tc_wait_attach(r,200+i,&args[i].handle));assert(!pthread_create(&threads[i],NULL,thread,&args[i])); }
    for(unsigned int round=1;round<=64;round++) {
        for(unsigned int i=0;i<8;i++)while((unsigned int)atomic_read(&args[i].ready)<round)sched_yield();
        assert(!lya_tc_wait_broadcast(r));
    }
    for(unsigned int i=0;i<8;i++) { assert(!pthread_join(threads[i],NULL));assert(!lya_tc_wait_detach(&args[i].handle)); }
    destroy_registry(r);
    r=new_registry();memset(args,0,sizeof(args));
    for(unsigned int i=0;i<8;i++) { args[i].poison=true;assert(!lya_tc_wait_attach(r,300+i,&args[i].handle));assert(!pthread_create(&threads[i],NULL,thread,&args[i])); }
    for(unsigned int i=0;i<8;i++)while(!waiting(&args[i].handle))sched_yield();
    assert(lya_tc_wait_detach(&args[0].handle)==-EBUSY);
    assert(lya_tc_wait(&args[0].handle,1)==-EBUSY);
    lya_tc_wait_poison(r);
    for(unsigned int i=0;i<8;i++) { assert(!pthread_join(threads[i],NULL));assert(lya_tc_wait_detach(&args[i].handle)==-EIO); }
    assert(lya_tc_wait_attach(r,44,&temp)==-EIO&&lya_tc_wait_broadcast(r)==-EIO);
    /* Synthetic peers are stopped before destruction; no real poisoned
     * registry or published command is reclaimed by production code.
     */
    destroy_registry(r);
    printf("TRUSTEDCORE_WAIT_PASS original_wake_cases=%u concurrent_roundtrips=512 poison_sleepers=8 indefinite_wait=8\n",original);
    return 0;
}
