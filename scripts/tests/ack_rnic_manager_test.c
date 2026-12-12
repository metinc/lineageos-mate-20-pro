/* Fault-inject extracted production RNIC initialization; no kernel providers. */
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef unsigned VOS_UINT32;
typedef unsigned char VOS_UINT8;
typedef void VOS_VOID;
typedef int atomic_t;
#define ATOMIC_INIT(x) (x)
static int atomic_cmpxchg(atomic_t *p, int old, int value)
{ int prior = *p; if (prior == old) *p = value; return prior; }
#define VOS_OK 0U
#define VOS_ERR 1U
#define VOS_NULL_PTR NULL
#define VOS_SEMA4_FIFO 0
#define FEATURE_OFF 0
#define RNIC_NET_ID_MAX_NUM 3
#define RNIC_DIAL_MODE_MANUAL 1
#define RNIC_DIAL_DEMA_IDLE_TIME 30
#define RNIC_FORBID_EVENT_REPORT 0
#define NAS_RNIC_FUNC_PROC_NAME "RNIC"
#define ACPU_RESET_PRIORITY_RNIC 4
#define PS_PRINTF_WARNING(...) ((void)0)
#define PS_PRINTF_INFO(...) ((void)0)
#define TAF_MEM_SET_S(p,n,v,len) memset(p,v,len)
enum VOS_INIT_PHASE_DEFINE {
 VOS_IP_LOAD_CONFIG, VOS_IP_FARMALLOC, VOS_IP_INITIAL, VOS_IP_ENROLLMENT,
 VOS_IP_LOAD_DATA, VOS_IP_FETCH_DATA, VOS_IP_STARTUP, VOS_IP_RIVAL,
 VOS_IP_KICKOFF, VOS_IP_STANDBY, VOS_IP_BROADCAST_STATE, VOS_IP_RESTART
};
typedef struct { int init; } TAF_NV_RNIC_NAPI_CFG_STRU;
typedef struct { int init; } TAF_NV_RNIC_NAPI_LB_CFG_STRU;
struct wakeup_source { int valid; };
typedef struct { int init; } Pdn;
typedef struct { VOS_UINT8 enRmNetId; Pdn stPsIfaceInfo; } Iface;
typedef struct {
 Iface astIfaceCtx[RNIC_NET_ID_MAX_NUM];
 void *hResetSem;
 struct wakeup_source *stOnDemandDisconnWakeLock;
 int dial, idle, event;
} RNIC_CTX_STRU;
static RNIC_CTX_STRU g_stRnicCtx;
static atomic_t rnic_init_attempted = ATOMIC_INIT(0);
static int fault, registrations, unregistrations, sem_calls, queues, napi, timers, tether;
static int netdev, proc, ondemand, reset, notify, nv_reads;
static struct wakeup_source wake;
static int semaphore;
#define RNIC_GET_RNIC_CTX_ADR() (&g_stRnicCtx)
#define RNIC_SET_PROC_DIAL_MODE(v) (g_stRnicCtx.dial=(v))
#define RNIC_SET_PROC_IDLE_TIME(v) (g_stRnicCtx.idle=(v))
#define RNIC_SET_PROC_EVENT_REPORT(v) (g_stRnicCtx.event=(v))
static VOS_UINT32 RNIC_InitResetSem(void);
static void RNIC_InitOnDemandDialInfo(void);
static struct wakeup_source *wakeup_source_register(void *dev, const char *name)
{
 assert(!dev && !strcmp(name,"rnic_ondemand_dis_wake"));
 assert(!registrations++); if (fault==1) return NULL;
 wake.valid=1; return &wake;
}
static void wakeup_source_unregister(struct wakeup_source *p)
{ assert(p==&wake && wake.valid); wake.valid=0; unregistrations++; }
static unsigned VOS_SmBCreate(const char *name, int initial, int flags, void **out)
{
 assert(wake.valid && !strcmp(name,"RNIC") && !initial && !flags);
 sem_calls++; if (fault==2) return VOS_ERR;
 *out=&semaphore; return VOS_OK;
}
static void RNIC_ReadNapiCfg(TAF_NV_RNIC_NAPI_CFG_STRU *a, TAF_NV_RNIC_NAPI_LB_CFG_STRU *b)
{ assert(wake.valid && g_stRnicCtx.hResetSem); assert(!a->init && !b->init); nv_reads++; }
static void RNIC_InitPdnInfo(Pdn *p) { assert(!p->init); p->init=1; queues++; }
static void RNIC_InitNapiCfg(VOS_UINT8 id, void *a, void *b)
{ assert(id<RNIC_NET_ID_MAX_NUM && a && b); napi++; }
static void RNIC_InitAllTimers(void) { timers++; }
static void RNIC_InitTetherInfo(void) { tether++; }
static void ready(void)
{
 assert(wake.valid && g_stRnicCtx.stOnDemandDisconnWakeLock==&wake);
 assert(g_stRnicCtx.hResetSem==&semaphore && nv_reads==1);
 assert(queues==RNIC_NET_ID_MAX_NUM && napi==RNIC_NET_ID_MAX_NUM);
 assert(timers==1 && tether==1);
 for (unsigned i=0;i<RNIC_NET_ID_MAX_NUM;i++)
  assert(g_stRnicCtx.astIfaceCtx[i].enRmNetId==i && g_stRnicCtx.astIfaceCtx[i].stPsIfaceInfo.init);
}
#if FEATURE_DELAY_MODEM_INIT == FEATURE_OFF
static int rnic_create_netdev(void) { ready(); netdev++; return fault==3 ? -1:0; }
static int rnic_create_ondemand_procfs(void) { ready(); proc++; return fault==4 ? -1:0; }
static void RNIC_IFACE_RegOnDemandOpsCB(void) { ready(); ondemand++; }
#endif
static int RNIC_CCpuResetCallback(int a,int b) { return a+b; }
static int mdrv_sysboot_register_reset_notify(const char *name, int (*cb)(int,int), int data,int priority)
{ ready(); assert(!strcmp(name,"RNIC") && cb==RNIC_CCpuResetCallback && !data && priority==4); reset++; return fault==5 ? -1:0; }
static void RNIC_IFACE_RegDevNotifyCB(void) { ready(); notify++; }
#include "rnic-functions.inc"
int main(int argc,char **argv)
{
 assert(argc==2); fault=atoi(argv[1]);
 assert(RNIC_PidInit(VOS_IP_STARTUP)==VOS_OK && !registrations);
 unsigned result=RNIC_PidInit(VOS_IP_LOAD_CONFIG);
 int fails=fault==1 || fault==2 || fault==5;
#if FEATURE_DELAY_MODEM_INIT == FEATURE_OFF
 fails |= fault==3 || fault==4;
#endif
 assert(result==(fails ? VOS_ERR:VOS_OK));
 assert(registrations==1 && sem_calls==(fault!=1));
 assert(unregistrations==(fault==2));
 assert((!notify)==fails);
 if (fault<=2 && fault) assert(!netdev && !proc && !ondemand && !reset && !notify && !nv_reads);
 else {
  ready();
#if FEATURE_DELAY_MODEM_INIT == FEATURE_OFF
  assert(netdev==1 && proc==(fault!=3));
  assert(ondemand==(fault!=3 && fault!=4));
  assert(reset==(fault!=3 && fault!=4));
#else
  assert(!netdev && !proc && !ondemand && reset==1);
#endif
  struct wakeup_source *owner=g_stRnicCtx.stOnDemandDisconnWakeLock;
  RNIC_InitOnDemandDialInfo(); RNIC_InitOnDemandDialInfo();
  assert(g_stRnicCtx.stOnDemandDisconnWakeLock==owner && registrations==1);
  assert(g_stRnicCtx.dial==1 && g_stRnicCtx.idle==30 && !g_stRnicCtx.event);
 }
 RNIC_CTX_STRU saved=g_stRnicCtx;
 int publications=netdev+proc+ondemand+reset+notify;
 assert(RNIC_PidInit(VOS_IP_LOAD_CONFIG)==VOS_ERR);
 assert(!memcmp(&saved,&g_stRnicCtx,sizeof(saved)) && registrations==1);
 assert(publications==netdev+proc+ondemand+reset+notify);
 printf("mode %d fault %d: passed\n", FEATURE_DELAY_MODEM_INIT,fault);
 return 0;
}
