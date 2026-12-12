#!/usr/bin/env python3
"""Exercise actual activity helpers and generated OAL APIs across abort/thaw."""
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STAGED = ROOT / 'work/lya-hi1103-kbuild/hi1105'
header = (STAGED / 'platform/inc/oal/oal_schedule.h').read_text(errors='surrogateescape')
api = header.split('OAL_STATIC OAL_INLINE void oal_wake_lock(oal_wakelock_stru *pst_wakelock)', 1)[1]
api = 'OAL_STATIC OAL_INLINE void oal_wake_lock(oal_wakelock_stru *pst_wakelock)' + api
api = api.rsplit('#endif /* end of oal_schedule.h */', 1)[0]
TEST = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>
#define LINUX_VERSION_CODE 1
#define KERNEL_VERSION(a,b,c) 0
#define _PRE_OS_VERSION_LINUX 1
#define _PRE_OS_VERSION 1
#define OAL_STATIC static
#define OAL_INLINE inline
#define READ_ONCE(x) (x)
#define WRITE_ONCE(x,v) ((x)=(v))
#define _RET_IP_ 42
#define oal_unlikely(x) (x)
#define oal_warn_on(x) ((void)(x))
#define KERN_INFO ""
#define printk(...) ((void)0)
#define pr_info(...) ((void)0)
#define EXPORT_SYMBOL_GPL(x)
typedef struct { bool held; } oal_spin_lock_stru;
typedef struct link { struct link *next,*prev; } oal_dlist_head_stru;
static oal_dlist_head_stru g_wakelock_head;
static oal_spin_lock_stru g_wakelock_lock;
static void oal_spin_lock_irq_save(oal_spin_lock_stru *l, unsigned long *f) {
 assert(!l->held); l->held=true; *f=0;
}
static void oal_spin_unlock_irq_restore(oal_spin_lock_stru *l,unsigned long *f) {
 assert(l->held && !*f); l->held=false;
}
#define oal_dlist_search_for_each_safe(p,n,h) \
 for ((p)=(h)->next,(n)=(p)->next;(p)!=(h);(p)=(n),(n)=(p)->next)
#define oal_dlist_get_entry(p,t,m) ((t *)((char *)(p)-offsetof(t,m)))
struct wakeup_source { bool active; unsigned int events,relaxes,timeout; };
typedef struct {
 struct { struct wakeup_source *source; } st_wakelock;
 oal_spin_lock_stru lock;
 oal_dlist_head_stru list;
 unsigned long lock_count;
 uintptr_t locked_addr;
 unsigned int debug;
 bool lya_pm_software,lya_pm_drains,lya_pm_reference_only;
 long lya_pm_timeout;
 unsigned long lya_pm_deadline;
} oal_wakelock_stru;
static void __pm_stay_awake(struct wakeup_source *s) {
 s->active=true; s->events++; s->timeout=0;
}
static void __pm_relax(struct wakeup_source *s) { s->active=false; s->relaxes++; }
static void __pm_wakeup_event(struct wakeup_source *s,unsigned int ms) {
 s->active=ms!=0; s->events++; s->timeout=ms;
}
static unsigned long clock_ticks,clock_step;
static unsigned long read_jiffies(void) {
 unsigned long now=clock_ticks; clock_ticks+=clock_step; return now;
}
#define jiffies read_jiffies()
#define msecs_to_jiffies(x) (x)
#define jiffies_to_msecs(x) (x)
#define time_before(a,b) ((long)((a)-(b)) < 0)
static void oal_wake_lock_init(oal_wakelock_stru *w,char *name) {
 (void)name;
 struct wakeup_source *s=w->st_wakelock.source;
 memset(w,0,sizeof(*w)); w->st_wakelock.source=s;
 w->list.prev=g_wakelock_head.prev; w->list.next=&g_wakelock_head;
 w->list.prev->next=&w->list; g_wakelock_head.prev=&w->list;
}
#include "device/huawei/lya/ack/wifi/lya-wlan-pm-activity.h"
struct device { struct { bool is_prepared:1; } power; };
static bool lya_wifi_host_pm,pm_nosig_freezing,suspending;
static bool pm_suspend_in_progress(void) { return suspending; }
#include "device/huawei/lya/ack/wifi/lya-wlan-pm-activity.inc"
/* GENERATED_API */
static oal_wakelock_stru w,other;
static struct wakeup_source s,t;
static struct device dev;
static void reset(void) {
 memset(&w,0,sizeof(w)); memset(&other,0,sizeof(other));
 memset(&s,0,sizeof(s)); memset(&t,0,sizeof(t));
 w.st_wakelock.source=&s; other.st_wakelock.source=&t;
 g_wakelock_head.next=g_wakelock_head.prev=&g_wakelock_head;
 oal_wake_lock_init_activity(&w,"test",true);
 oal_wake_lock_init(&other,"ordinary");
 dev.power.is_prepared=lya_wifi_host_pm=pm_nosig_freezing=suspending=true;
 lya_wlan_pm_activity=false; clock_ticks=100; clock_step=0;
}
int main(void) {
 reset(); lya_wifi_host_pm=false; lya_wlan_pm_begin(&dev); assert(!lya_wlan_pm_activity);
 reset(); pm_nosig_freezing=false; lya_wlan_pm_begin(&dev); assert(!lya_wlan_pm_activity);
 reset(); suspending=false; lya_wlan_pm_begin(&dev); assert(!lya_wlan_pm_activity);
 reset(); dev.power.is_prepared=false; lya_wlan_pm_begin(&dev); assert(!lya_wlan_pm_activity);
 reset(); oal_wake_lock(&w); assert(s.events==1 && w.lock_count==1);
 oal_wake_unlock(&w); assert(!s.active && !w.lock_count);
 reset(); lya_wlan_pm_begin(&dev); assert(lya_wlan_pm_activity);
 oal_wake_lock(&other); assert(t.events==1 && t.active);
 oal_wake_unlock(&other);
 oal_wake_lock(&w); oal_wake_lock(&w);
 assert(!s.events && w.lock_count==2 && lya_wlan_pm_busy());
 oal_wake_unlock(&w); assert(w.lock_count==1 && lya_wlan_pm_busy());
 lya_wlan_pm_end(); assert(s.active && s.events==1 && !lya_wlan_pm_activity);
 oal_wake_unlock(&w); assert(!s.active && !w.lock_count && !lya_wlan_pm_busy());
 reset(); lya_wlan_pm_begin(&dev); oal_wake_lock(&w);
 /* Model a new runtime get racing the post-suspend registry walk. */
 lya_wlan_pm_activity=false; oal_wake_lock(&w);
 assert(w.lock_count==2 && s.events==1 && s.active);
 lya_wlan_pm_end(); oal_wake_unlock(&w); assert(s.active);
 oal_wake_unlock(&w); assert(!s.active);
 reset(); oal_wake_lock(&w); lya_wlan_pm_begin(&dev); oal_wake_lock(&w);
 assert(s.events==1 && w.lock_count==2); oal_wake_unlock(&w); assert(s.active);
 oal_wake_unlock(&w); assert(!s.active);
 reset(); lya_wlan_pm_begin(&dev); oal_wake_lock_timeout(&w,-1);
 assert(!s.events && lya_wlan_pm_busy());
 oal_wake_lock_timeout_event(&w,-1); assert(s.events==1 && s.active);
 oal_wake_unlock_force(&w); assert(!s.active && !lya_wlan_pm_busy());
 lya_wlan_pm_end(); assert(s.events==1);
 reset(); lya_wlan_pm_begin(&dev); oal_wake_lock_timeout(&w,-1);
 lya_wlan_pm_end(); assert(s.active && s.events==1);
 oal_wake_unlock_force(&w); assert(!s.active);
 reset(); lya_wlan_pm_begin(&dev); w.lya_pm_drains=false;
 oal_wake_lock_timeout(&w,500); assert(!lya_wlan_pm_busy() && !s.events);
 clock_ticks+=600; lya_wlan_pm_end(); assert(!s.active && !s.events);
 reset(); lya_wlan_pm_begin(&dev); oal_wake_lock_timeout(&w,500);
 clock_ticks+=100; lya_wlan_pm_end(); assert(s.active && s.timeout==400);
 reset(); lya_wlan_pm_begin(&dev); oal_wake_lock_timeout(&w,500);
 /* A second clock read would cross expiry and underflow the remaining time. */
 clock_ticks=599; clock_step=2; lya_wlan_pm_end();
 assert(s.active && s.timeout==1 && !w.lya_pm_timeout);
 reset(); lya_wlan_pm_begin(&dev); oal_wake_lock(&w);
 oal_wake_lock_timeout(&w,500); lya_wlan_pm_end();
 assert(s.active && s.events==1 && !s.timeout && !w.lya_pm_timeout);
 oal_wake_unlock(&w); assert(!s.active);
 reset(); lya_wlan_pm_begin(&dev); oal_wake_lock(&w); oal_wake_unlock(&w);
 assert(!s.events && !s.relaxes && !lya_wlan_pm_busy());
 oal_wake_lock_timeout_event(&w,500); assert(oal_wakelock_active(&w) && s.events==1);
 /* Registry lifetime: an unlinked object is never promoted. */
 w.list.prev->next=w.list.next; w.list.next->prev=w.list.prev;
 lya_wlan_pm_end(); assert(s.events==1);
 return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='lya-pm-activity-') as directory:
    directory = Path(directory)
    (directory / 'linux').mkdir()
    (directory / 'linux/jiffies.h').write_text('/* host clock stub */\n')
    source = directory / 'test.c'
    binary = directory / 'test'
    source.write_bytes(TEST.replace('/* GENERATED_API */', api).encode(errors='surrogateescape'))
    subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror',
                    '-I' + str(directory), '-I' + str(ROOT),
                    str(source), '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
print('ACK_WLAN_PM_ACTIVITY_PASS')
