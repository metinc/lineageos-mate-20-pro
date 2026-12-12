/* Extracted ADS startup, registration adapter and DMA probe with host providers. */
#include <assert.h>
#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef void VOS_VOID;
typedef unsigned VOS_UINT32;
typedef int VOS_INT32;
typedef int atomic_t;
#define ATOMIC_INIT(x) (x)
static int atomic_cmpxchg(atomic_t *p,int old,int val)
{ int prior=*p; if(prior==old)*p=val; return prior; }
#define ARRAY_SIZE(x) (sizeof(x)/sizeof((x)[0]))
#define VOS_OK 0U
#define VOS_ERR 1U
#define VOS_NULL_PTR NULL
#define VOS_SEMA4_FIFO 0
#define FEATURE_ON 1
#define ADS_INSTANCE_INDEX_0 0
#define ACPU_RESET_PRIORITY_ADS_UL 10
#define NAS_ADS_UL_FUNC_PROC_NAME "ADS_UL"
#define ACPU_PID_ADS_UL 11
#define ACPU_PID_RNIC 12
#define ACPU_FID_ADS_UL 13
#define ADS_UL_TASK_PRIORITY 82
#define TAF_MEM_SET_S(p,n,v,len) memset(p,v,len)
#define ADS_TRACE_HIGH(...) ((void)0)
#define ADS_DBG_UL_RESET_CREATE_SEM_FAIL_NUM(n) (ul_sem_errors+=(n))
#define ADS_DBG_DL_RESET_CREATE_SEM_FAIL_NUM(n) (dl_sem_errors+=(n))
enum VOS_INIT_PHASE_DEFINE {
 VOS_IP_LOAD_CONFIG, VOS_IP_FARMALLOC, VOS_IP_INITIAL, VOS_IP_ENROLLMENT,
 VOS_IP_LOAD_DATA, VOS_IP_FETCH_DATA, VOS_IP_STARTUP, VOS_IP_RIVAL, VOS_IP_KICKOFF,
 VOS_IP_STANDBY, VOS_IP_BROADCAST_STATE, VOS_IP_RESTART, VOS_IP_BUTT
};
struct wakeup_source { unsigned index; };
typedef struct {
 struct wakeup_source *stUlBdWakeLock,*stDlRdWakeLock,*stRxWakeLock,*stTxWakeLock;
} ADS_IPF_CTX_STRU;
static struct {
 ADS_IPF_CTX_STRU stAdsIpfCtx;
 void *hULResetSem,*hDLResetSem;
 unsigned ulAdsCurInstanceIndex;
} g_stAdsCtx;
static struct { unsigned marker; } g_stAdsStats;
#define ADS_GET_IPF_CTX_PTR() (&g_stAdsCtx.stAdsIpfCtx)
static atomic_t ads_init_attempted=ATOMIC_INIT(0);
static bool ads_ul_ready;
#define smp_store_release(p,v) (*(p)=(v))
static int fault, ws_calls, ws_live, ws_freed, sem_calls, sem_live, sem_freed;
static int ul_sem_errors,dl_sem_errors,effects,reset_calls;
static int sem_slots[2];
static int slots_live[2];
static const char *names[]={"ipf_bd_wake","ipf_rd_wake","ads_rx_wake","ads_tx_wake"};
static struct wakeup_source *wakeup_source_register(void *dev,const char *name)
{
 assert(!dev && ws_calls<4 && !strcmp(name,names[ws_calls]));
 ws_calls++; if(fault==ws_calls)return NULL;
 struct wakeup_source *p=malloc(sizeof(*p)); assert(p); p->index=ws_calls;
 ws_live++; return p;
}
static void wakeup_source_unregister(struct wakeup_source *p)
{ if(p){assert(p->index>=1 && p->index<=4 && ws_live>0);ws_live--;ws_freed++;free(p);} }
static unsigned VOS_SmBCreate(const char *name,int initial,int flags,void **out)
{
 assert(ws_live==4 && sem_calls<2 && !initial && !flags);
 assert(!strcmp(name,sem_calls?"DL":"UL"));
 sem_calls++;if(fault==sem_calls+4)return VOS_ERR;
 *out=&sem_slots[sem_calls-1];slots_live[sem_calls-1]=1;sem_live++;return VOS_OK;
}
static unsigned VOS_SmDelete(void *p)
{
 int i=(p==&sem_slots[0])?0:1;assert(p==&sem_slots[i] && slots_live[i]);
 slots_live[i]=0;sem_live--;sem_freed++;return VOS_OK;
}
static void effect(void)
{assert(ws_live==4 && sem_live==2 && !g_stAdsStats.marker);effects++;}
static void ADS_InitSpecCtx(void){effect();}
#if FEATURE_PC5_DATA_CHANNEL == FEATURE_ON
static void ADS_InitPc5Ctx(void){effect();}
#endif
static void ADS_InitStatsInfoCtx(void){effect();}
static void ADS_InitIpfCtx(void){effect();}
static void ADS_InitTiCtx(void){effect();}
static void ADS_FILTER_InitCtx(void){effect();}
static void ADS_ReadPacketErrorFeedbackCongfigNV(void){effect();}
static void ready(void)
{
 assert(ws_live==4 && sem_live==2);
 assert(effects==6+FEATURE_PC5_DATA_CHANNEL);
 assert(g_stAdsCtx.hULResetSem==&sem_slots[0] && g_stAdsCtx.hDLResetSem==&sem_slots[1]);
 assert(g_stAdsCtx.ulAdsCurInstanceIndex==ADS_INSTANCE_INDEX_0);
}
static int ADS_UL_CCpuResetCallback(int a,int b){return a+b;}
static int mdrv_sysboot_register_reset_notify(const char *name,int(*cb)(int,int),int data,int priority)
{
 ready();assert(!strcmp(name,"ADS_UL") && cb==ADS_UL_CCpuResetCallback && !data && priority==10);
 reset_calls++;return fault==7?-1:0;
}
/* Exact callback shapes are checked by the production ARM64 compilation, too. */
typedef struct { unsigned value; } MsgBlock;
typedef unsigned (*Init_Fun_Type)(enum VOS_INIT_PHASE_DEFINE);
typedef void (*Msg_Fun_Type)(MsgBlock *);
typedef void (*VOS_TASK_ENTRY_TYPE)(unsigned,unsigned,unsigned,unsigned);
static MsgBlock *seen;
static unsigned RNIC_ProcMsg(MsgBlock *p){seen=p;return 0xfaceU;}
static unsigned RNIC_PidInit(enum VOS_INIT_PHASE_DEFINE p){(void)p;return VOS_OK;}
static void ADS_UL_ProcMsg(MsgBlock *p){seen=p;}
static void ADS_UL_FidTask(unsigned a,unsigned b,unsigned c,unsigned d)
{assert(a==1 && b==2 && c==3 && d==4);}
static unsigned ADS_UL_PidInit(enum VOS_INIT_PHASE_DEFINE);
static Msg_Fun_Type rnic_dispatch;
static int reg_calls,reg_fault;
static unsigned VOS_RegisterPIDInfo(unsigned pid,Init_Fun_Type init,Msg_Fun_Type msg)
{
 reg_calls++;
 if(pid==ACPU_PID_ADS_UL)assert(init==ADS_UL_PidInit && msg==ADS_UL_ProcMsg);
 else {assert(pid==ACPU_PID_RNIC && init==RNIC_PidInit);rnic_dispatch=msg;}
 return reg_calls==reg_fault?VOS_ERR:VOS_OK;
}
static unsigned VOS_RegisterMsgTaskEntry(unsigned fid,VOS_TASK_ENTRY_TYPE fn)
{reg_calls++;assert(fid==ACPU_FID_ADS_UL && fn==ADS_UL_FidTask);fn(1,2,3,4);return reg_calls==reg_fault?VOS_ERR:VOS_OK;}
static unsigned VOS_RegisterTaskPrio(unsigned fid,unsigned prio)
{reg_calls++;assert(fid==ACPU_FID_ADS_UL && prio==ADS_UL_TASK_PRIORITY);return reg_calls==reg_fault?VOS_ERR:VOS_OK;}
struct device { unsigned long long mask; };
struct platform_device { struct device dev; };
static struct device *g_pstDmaDev;
static int dma_error;
#define DMA_BIT_MASK(n) (~0ULL)
static int dma_set_mask_and_coherent(struct device *dev,unsigned long long mask)
{assert(mask==~0ULL);if(dma_error)return dma_error;dev->mask=mask;return 0;}
#include "ads-functions.inc"
int main(int argc,char **argv)
{
 assert(argc==2);int scenario=atoi(argv[1]);fault=scenario<8?scenario:0;
 reg_fault=scenario>=8?scenario-7:0;
 g_stAdsStats.marker=0x77;g_stAdsCtx.ulAdsCurInstanceIndex=99;
 assert(ADS_UL_PidInit(VOS_IP_STARTUP)==VOS_OK && !ws_calls);
 unsigned result=ADS_UL_PidInit(VOS_IP_LOAD_CONFIG);
 assert(result==(fault?VOS_ERR:VOS_OK));
 assert(ads_ul_ready==!fault);
 if(fault>=1 && fault<=4){assert(ws_calls==fault && ws_live==0 && ws_freed==fault-1 && !sem_calls && !effects && !reset_calls);}
 else if(fault==5 || fault==6){assert(ws_calls==4 && !ws_live && ws_freed==4 && !sem_live && !effects && !reset_calls);assert(sem_freed==(fault==6));}
 else {ready();assert(reset_calls==1 && !ws_freed && !sem_freed);}
 assert(ul_sem_errors==(fault==5) && dl_sem_errors==(fault==6));
 unsigned char saved[sizeof(g_stAdsCtx)];memcpy(saved,&g_stAdsCtx,sizeof(saved));
 int actions=ws_calls+ws_freed+sem_calls+sem_freed+effects+reset_calls;
 assert(ADS_UL_PidInit(VOS_IP_LOAD_CONFIG)==VOS_ERR);
 assert(!memcmp(saved,&g_stAdsCtx,sizeof(saved)));
 assert(actions==ws_calls+ws_freed+sem_calls+sem_freed+effects+reset_calls);
 assert(ADS_UL_FidInit(VOS_IP_LOAD_CONFIG)==(reg_fault?VOS_ERR:VOS_OK));
 assert(reg_calls==(reg_fault?reg_fault:4));
 if(!reg_fault){MsgBlock msg={123};assert(rnic_dispatch);rnic_dispatch(&msg);assert(seen==&msg && msg.value==123);}
 struct platform_device platform={0};struct device previous={0};g_pstDmaDev=&previous;
 dma_error=-12;assert(ADS_PlatDevProbe(&platform)==-12 && g_pstDmaDev==&previous);
 dma_error=0;assert(!ADS_PlatDevProbe(&platform) && g_pstDmaDev==&platform.dev && platform.dev.mask==~0ULL);
 /* Host cleanup after all assertions, without concurrent consumers. */
 ADS_ReleaseWakeLocks();
 for(int i=0;i<2;i++)if(slots_live[i])VOS_SmDelete(&sem_slots[i]);
 assert(!ws_live && !sem_live);
 printf("PC5 %d scenario %d: passed\n",FEATURE_PC5_DATA_CHANNEL,scenario);
 return 0;
}
