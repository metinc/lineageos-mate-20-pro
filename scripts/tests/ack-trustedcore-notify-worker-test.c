/* SPDX-License-Identifier: GPL-2.0-only */
#define main wait_regression_main
#include "ack-trustedcore-wait-test.c"
#undef main
#include <linux/platform_device.h>
#include <linux/of_irq.h>
#include <linux/irq.h>
#include <linux/interrupt.h>
#include <linux/err.h>
#include "lya-trustedcore-notify-worker.h"
void memzero_explicit(void *p,size_t n) { volatile unsigned char *v=p;while(n--)*v++=0; }
static bool hard_irq,cpus_locked,enabled,fail_create;
static unsigned int online=1,requests,enables,disables,frees;
static int request_error,affinity_error,trigger=4;
static struct irq_data irq_data={.hwirq=376};
static irqreturn_t (*installed_irq)(int,void *);
static void *irq_arg;
static struct device_node gic={.compatible="arm,gic-v3"};
static struct device_node node={.compatible="trusted_core",.args_count=3,.args={0,344,4},.parent=&gic};
static struct platform_device pdev={.dev={.of_node=&node}};
void cpus_read_lock(void) { assert(!cpus_locked);cpus_locked=true; }
void cpus_read_unlock(void) { assert(cpus_locked);cpus_locked=false; }
unsigned int num_online_cpus(void) { return online; }
bool cpu_online(unsigned int cpu) { return cpu==0; }
unsigned int get_cpu(void) { return 0; }
void put_cpu(void) { }
const struct cpumask *cpumask_of(unsigned int cpu) { static struct cpumask mask;assert(cpu==0);return &mask; }
struct kthread_worker *kthread_create_worker_on_cpu(int cpu,unsigned int flags,const char *name,...)
{ assert(cpu==0&&!flags&&!strcmp(name,"lya-tc-notify"));return fail_create?ERR_PTR(-ENOMEM):calloc(1,sizeof(struct kthread_worker)); }
bool kthread_queue_work(struct kthread_worker *worker,struct kthread_work *work)
{ bool old=work->pending;work->pending=true;worker->work=work;return !old; }
int of_device_is_compatible(const struct device_node *n,const char *name) { return !strcmp(n->compatible,name); }
int of_irq_parse_one(const struct device_node *n,int index,struct of_phandle_args *out)
{ assert(!index);out->np=n->parent;out->args_count=n->args_count;memcpy(out->args,n->args,sizeof(out->args));return 0; }
void of_node_put(struct device_node *n) { (void)n; }
int platform_get_irq(struct platform_device *p,int index) { assert(p==&pdev&&!index);return 142; }
struct irq_data *irq_get_irq_data(unsigned int irq) { assert(irq==142);return &irq_data; }
unsigned int irq_get_trigger_type(unsigned int irq) { assert(irq==142);return trigger; }
int request_irq(unsigned int irq,irqreturn_t (*fn)(int,void *),unsigned long flags,const char *name,void *arg)
{ assert(irq==142&&flags==IRQF_NO_AUTOEN&&!strcmp(name,"lya-tc-notify")&&!enabled);requests++;if(request_error)return request_error;installed_irq=fn;irq_arg=arg;return 0; }
int irq_set_affinity(unsigned int irq,const struct cpumask *mask) { assert(irq==142&&mask);return affinity_error; }
void free_irq(unsigned int irq,void *arg) { assert(irq==142&&arg==irq_arg&&!enabled);installed_irq=NULL;frees++; }
void enable_irq(unsigned int irq)
{ assert(irq==142&&installed_irq);enabled=true;enables++;hard_irq=true;assert(installed_irq(irq,irq_arg)==IRQ_HANDLED);hard_irq=false; }
void disable_irq_nosync(unsigned int irq) { assert(irq==142&&!hard_irq&&enabled);enabled=false;disables++; }
static struct lya_tc_notify_irq native;
static struct lya_tc_notify state;
static struct lya_tc_wait_registry *registry;
static struct { unsigned int timers,shadows,fiqs,missed,faults,syncs,fill;int fail_sync,fail_shadow,error; } spy;
static int sync_page(void *ctx,bool outgoing)
{ (void)ctx;(void)outgoing;assert(!hard_irq&&!cpus_locked);spy.syncs++;return spy.fail_sync==(int)spy.syncs?spy.error:0; }
static int timer_event(void *ctx,const struct lya_tc_notify_timer *t,bool rtc)
{ (void)ctx;assert(!hard_irq&&t->session_id==(rtc?8U:7U));spy.timers++;return 0; }
static int shadow_event(void *ctx,__u64 target,bool fiq,bool broadcast)
{
    (void)ctx;(void)target;assert(!hard_irq);if(fiq){spy.fiqs++;if(broadcast)spy.missed++;}else { assert(!broadcast);spy.shadows++; }
    if(spy.fill){spy.fill--;state.page->entry[2].control=LYA_TC_NOTIFY_FILLED|LYA_TC_NOTIFY_SHADOW;}
    return spy.fail_shadow?spy.error:0;
}
static void fault(void *ctx,int error) { (void)ctx;assert(!hard_irq&&error);spy.faults++; }
static void setup(void)
{
    memset(&native,0,sizeof(native));memset(&state,0,sizeof(state));memset(&spy,0,sizeof(spy));
    enabled=false;requests=enables=disables=frees=0;installed_irq=NULL;fail_create=false;online=1;request_error=affinity_error=0;trigger=4;irq_data.hwirq=376;node.args[1]=344;
    registry=new_registry();void *page=aligned_alloc(4096,4096),*descriptor=aligned_alloc(4096,4096);assert(page&&descriptor);
    assert(!lya_tc_notify_prepare(&state,page,0x73000000,descriptor,0x74000000));
}
static int init(void)
{
    const struct lya_tc_notify_worker_io io={.sync=sync_page,.timer=timer_event,.queue_shadow=shadow_event,.fault=fault};
    return lya_tc_notify_irq_init(&native,&state,registry,&io);
}
static void arm(void)
{ assert(!lya_tc_notify_publish(&state)&&!lya_tc_notify_activate(&state,0));assert(!lya_tc_notify_irq_arm(&native,&pdev));assert(!spy.syncs&&requests==1&&enables==1); }
static void pump(void)
{ assert(native.worker&&native.work.pending);native.work.pending=false;native.work.func(&native.work); }
static void cleanup(void)
{
    /* Stop synthetic peers before releasing their host fixtures. Production
     * has no reclamation API for a published notification owner.
     */
    free(native.worker);free(state.page);free(state.descriptor);destroy_registry(registry);
}
int main(void)
{
    assert(!wait_regression_main());unsigned int guards=0,fault_cases=0;
    setup();fail_create=true;assert(init()==-ENOMEM&&!native.core.notify&&!native.worker);cleanup();guards++;
    setup();online=2;assert(init()==-EOPNOTSUPP&&!native.worker);cleanup();guards++;
    setup();assert(!init());assert(lya_tc_notify_irq_arm(&native,&pdev)==-EINVAL&&!requests);cleanup();guards++;
    setup();assert(!init());assert(!lya_tc_notify_publish(&state)&&!lya_tc_notify_activate(&state,0));node.args[1]=345;
    assert(lya_tc_notify_irq_arm(&native,&pdev)==-EINVAL&&!requests);cleanup();guards++;
    setup();assert(!init());assert(!lya_tc_notify_publish(&state)&&!lya_tc_notify_activate(&state,0));trigger=1;
    assert(lya_tc_notify_irq_arm(&native,&pdev)==-EINVAL&&!requests);cleanup();guards++;
    setup();assert(!init());assert(!lya_tc_notify_publish(&state)&&!lya_tc_notify_activate(&state,0));irq_data.hwirq=377;
    assert(lya_tc_notify_irq_arm(&native,&pdev)==-EINVAL&&!requests);cleanup();guards++;
    setup();assert(!init());assert(!lya_tc_notify_publish(&state)&&!lya_tc_notify_activate(&state,0));request_error=-EIO;
    assert(lya_tc_notify_irq_arm(&native,&pdev)==-EIO&&!enabled&&!frees);cleanup();guards++;
    setup();assert(!init());assert(!lya_tc_notify_publish(&state)&&!lya_tc_notify_activate(&state,0));affinity_error=-EIO;
    assert(lya_tc_notify_irq_arm(&native,&pdev)==-EIO&&!enabled&&frees==1);cleanup();guards++;
    setup();assert(!init());struct lya_tc_wait_handle wake,exit;
    assert(!lya_tc_wait_attach(registry,42,&wake)&&!lya_tc_wait_attach(registry,43,&exit));
    for(unsigned int i=0;i<7;i++)state.page->entry[i].control=LYA_TC_NOTIFY_FILLED|(i<6?i+1:LYA_TC_NOTIFY_WAKEUP);
    state.page->entry[0].context.timer.session_id=7;state.page->entry[1].context.timer.session_id=8;
    state.page->entry[2].context.wakeup.caller_id=42;state.page->entry[3].context.shadow.target_tcb=0x123;
    state.page->entry[4].context.shadow.target_tcb=0x456;state.page->entry[5].context.wakeup.caller_id=43;
    state.page->entry[6].context.wakeup.caller_id=999;
    state.page->meta.context.stats.missed=(1U<<3)|(1U<<5);arm();pump();
    assert(spy.timers==2&&spy.shadows==1&&spy.fiqs==2&&spy.missed==1&&!spy.faults);
    assert(!lya_tc_wait(&wake,1)&&lya_tc_wait(&exit,1)==-ESHUTDOWN);
    assert(!native.work.pending&&!state.pending_valid&&!state.missed&&enabled);cleanup();
    setup();assert(!init());state.page->entry[2].control=LYA_TC_NOTIFY_FILLED|LYA_TC_NOTIFY_SHADOW;spy.fill=140;arm();pump();
    assert(spy.shadows==128&&native.work.pending&&!spy.faults);pump();assert(spy.shadows==141&&!native.work.pending);cleanup();
    for(unsigned int f=0;f<5;f++) {
        setup();assert(!init());assert(!lya_tc_wait_attach(registry,42,&wake));
        state.page->entry[2].control=LYA_TC_NOTIFY_FILLED|LYA_TC_NOTIFY_SHADOW;
        spy.error=f==2?-EAGAIN:-EIO;
        if(f==0||f==2)spy.fail_sync=1;
        if(f==1)spy.fail_sync=4;
        if(f==3){spy.fail_shadow=1;spy.error=-EAGAIN;}
        if(f==4)state.page->meta.context.stats.missed=0x80000000;
        arm();pump();assert(spy.faults==1&&native.core.faulted&&!enabled&&disables==1&&!native.work.pending);
        assert(state.phase==LYA_TC_NOTIFY_POISONED&&registry->poisoned&&lya_tc_wait(&wake,1)==-EIO);
        if(f==1||f==3)assert(state.pending_valid);
        if(f==4)assert(state.missed==0x80000000);
        cleanup();fault_cases++;
    }
    setup();assert(!init());arm();online=2;pump();assert(spy.faults==1&&!enabled&&native.core.faulted);cleanup();fault_cases++;
    printf("TRUSTEDCORE_NOTIFY_WORKER_PASS arm_guards=%u routing_paths=8 bounded_events=141 fault_paths=%u\n",guards,fault_cases);
    return 0;
}
