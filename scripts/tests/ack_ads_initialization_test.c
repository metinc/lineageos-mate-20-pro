/* Real configuration/activation functions, with deterministic host providers. */
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef void VOS_VOID;
typedef unsigned VOS_UINT32;
typedef int VOS_INT32;
typedef int VOS_INT;
typedef size_t VOS_SIZE_T;
#define VOS_OK 0U
#define VOS_ERR 1U
#define VOS_ERROR (-1)
#define VOS_TRUE 1
#define VOS_FALSE 0
#define IPF_SUCCESS 0
#define IPF_ERROR (-1)
#define MODEM_ID_0 0
#define NV_OK 0
#define en_NV_Item_ADS_DYNAMIC_THRESHOLD_CFG 2696
#define ADS_CURRENT_TICK 12345UL
#define TAF_MEM_SET_S(p,n,v,len) memset(p,v,len)
#define ADS_ERROR_LOG(...) ((void)0)
#define ADS_UL_DATA_THRESHOLD_ONE (g_stAdsCtx.stAdsIpfCtx.stUlAssemParmInfo.stThresholdLevel.ulThreshold1)
#define smp_load_acquire(p) (*(p))
#define smp_store_release(p,v) (*(p)=(v))
#define smp_mb() ((void)0)
#define READ_ONCE(p) (p)
typedef int atomic_t;
#define ATOMIC_INIT(v) (v)
static int atomic_cmpxchg(atomic_t *p,int old,int val)
{int prior=*p;if(prior==old)*p=val;return prior;}
#include "ads-types.inc"
static struct {struct {ADS_UL_DYNAMIC_ASSEM_INFO_STRU stUlAssemParmInfo;unsigned ulThredHoldNum;} stAdsIpfCtx;} g_stAdsCtx;
static int nv_mode;
static ADS_NV_DYNAMIC_THRESHOLD_STRU nv_value;
static unsigned TAF_ACORE_NV_READ(unsigned modem,unsigned item,void *out,size_t len)
{
 assert(!modem && item==2696 && len==sizeof(nv_value));
 if(nv_mode)memcpy(out,&nv_value,len);
 return nv_mode<2?1:NV_OK;
}
enum VOS_INIT_PHASE_DEFINE {
 VOS_IP_LOAD_CONFIG, VOS_IP_FARMALLOC, VOS_IP_INITIAL, VOS_IP_ENROLLMENT,
 VOS_IP_LOAD_DATA, VOS_IP_FETCH_DATA, VOS_IP_STARTUP, VOS_IP_RIVAL,
 VOS_IP_KICKOFF, VOS_IP_STANDBY, VOS_IP_BROADCAST_STATE, VOS_IP_RESTART, VOS_IP_BUTT
};
typedef enum {BEFORE,AFTER} DRV_RESET_CB_MOMENT_E;
typedef enum {EMPTY0,EMPTY1,EMPTY_BOTH} IPF_ADQ_EMPTY_E;
typedef enum {IPF_AD_0,IPF_AD_1} IPF_AD_TYPE_E;
#define ACPU_PID_ADS_DL 65552
#define ACPU_FID_ADS_DL 23
#define ACPU_RESET_PRIORITY_ADS_DL 7
#define NAS_ADS_DL_FUNC_PROC_NAME "ADS_DL"
#define VOS_PRIORITY_P6 6
#define ADS_DL_EVENT_IPF_RD_INT 1U
#define ADS_DL_EVENT_IPF_ADQ_EMPTY_INT 2U
#define ADS_IPF_DLAD_START_TMR_THRESHOLD 506U
#define TI_ADS_DL_ADQ_EMPTY 1
#define TI_ADS_DL_ADQ_EMPTY_LEN 2
#define ADS_DBG_DL_ADQ_GET_FREE_AD_FAIL_NUM(n) ((void)(n))
#define ADS_DBG_DL_ADQ_GET_FREE_AD_SUCC_NUM(n) ((void)(n))
#define ADS_DBG_DL_ADQ_CFG_AD1_NUM(n) ((void)(n))
#define ADS_DBG_DL_ADQ_CFG_AD0_NUM(n) ((void)(n))
static bool ads_ul_ready,ads_dl_ready;
static atomic_t ads_dl_init_attempted=ATOMIC_INIT(0);
static unsigned g_ulAdsDLTaskId,g_ulAdsDLTaskReadyFlag;
static int device;
static int *g_pstDmaDev;
static int fault,task_first;
static bool runtime_refill;
static int reset_calls,queries,configs,ops_calls,timers,events;
static int rx_calls,empty_calls,real_resets,fid_calls;
struct mdrv_ipf_ops {int(*rx_complete_cb)(void);int(*adq_empty_cb)(IPF_ADQ_EMPTY_E);};
static struct mdrv_ipf_ops saved_ops;
static int (*saved_reset)(DRV_RESET_CB_MOMENT_E,int);
static int ADS_DL_RxReady(void);
static int ADS_DL_AdqReady(IPF_ADQ_EMPTY_E);
static int ADS_DL_ResetNotify(DRV_RESET_CB_MOMENT_E,int);
static unsigned ADS_DL_PidInit(enum VOS_INIT_PHASE_DEFINE);
static unsigned ADS_DL_IsReady(void);
static int ADS_DL_IpfIntCB(void){rx_calls++;return 23;}
static int ADS_DL_IpfAdqEmptyCB(IPF_ADQ_EMPTY_E e){empty_calls++;return 24+(int)e;}
static int ADS_DL_CCpuResetCallback(DRV_RESET_CB_MOMENT_E m,int d){real_resets++;return 25+(int)m+d;}
static void closed(void)
{
 int calls=rx_calls+empty_calls+real_resets;
 assert(ADS_DL_RxReady()==IPF_ERROR);
 assert(ADS_DL_AdqReady(EMPTY_BOTH)==IPF_ERROR);
 assert(ADS_DL_ResetNotify(BEFORE,9)==VOS_ERROR);
 assert(calls==rx_calls+empty_calls+real_resets);
}
static int mdrv_sysboot_register_reset_notify(const char *name,int(*cb)(DRV_RESET_CB_MOMENT_E,int),int data,int priority)
{
 assert(ads_ul_ready && g_pstDmaDev && !ads_dl_ready && !queries);
 assert(!strcmp(name,"ADS_DL") && cb==ADS_DL_ResetNotify && !data && priority==7);
 reset_calls++;saved_reset=cb;closed();return fault==1?-1:0;
}
static int mdrv_ipf_get_dlad_num(unsigned *a,unsigned *b)
{
 assert(reset_calls==1 && (!ads_dl_ready || runtime_refill));queries++;
 if(!runtime_refill)closed();
 if(fault==2)return -1;
 *a=fault==8?0:512;*b=fault==8?0:512;return IPF_SUCCESS;
}
static unsigned ADS_DL_ConfigAdq(IPF_AD_TYPE_E type,unsigned requested)
{
 assert(((!ads_dl_ready && !ops_calls) || runtime_refill) && requested==512);configs++;
 if(!runtime_refill)closed();
 if(fault==3 && type==IPF_AD_0)return requested-1;
 if(fault==4 && type==IPF_AD_1)return requested-1;
 if(fault==5 && type==IPF_AD_0)return 0;
 if(fault==6 && type==IPF_AD_1)return 0;
 return requested;
}
static void ADS_StartTimer(unsigned name,unsigned len)
{assert(name==1 && len==2);timers++;}
static int mdrv_ipf_register_ops(struct mdrv_ipf_ops *ops)
{
 assert(queries==1 && (configs==2 || fault==8) && !ads_dl_ready);
 assert(ops->rx_complete_cb==ADS_DL_RxReady && ops->adq_empty_cb==ADS_DL_AdqReady);
 ops_calls++;saved_ops=*ops;closed();return fault==7?-1:IPF_SUCCESS;
}
static unsigned VOS_EventWrite(unsigned task,unsigned mask)
{assert(task==42 && mask==3 && ads_dl_ready && g_ulAdsDLTaskReadyFlag==1);events++;return VOS_OK;}
typedef struct {unsigned value;} MsgBlock;
static void ADS_DL_ProcMsg(MsgBlock *msg){(void)msg;}
static void ADS_DL_FidTask(unsigned a,unsigned b,unsigned c,unsigned d)
{(void)a;(void)b;(void)c;(void)d;}
static unsigned VOS_RegisterPIDInfo(unsigned pid,unsigned(*init)(enum VOS_INIT_PHASE_DEFINE),void(*msg)(MsgBlock *))
{assert(pid==ACPU_PID_ADS_DL && init==ADS_DL_PidInit && msg==ADS_DL_ProcMsg);fid_calls++;return VOS_OK;}
static unsigned VOS_RegisterMsgTaskEntry(unsigned fid,void(*task)(unsigned,unsigned,unsigned,unsigned))
{assert(fid==ACPU_FID_ADS_DL && task==ADS_DL_FidTask);fid_calls++;return VOS_OK;}
static unsigned VOS_RegisterMsgTaskPrio(unsigned fid,unsigned prio)
{assert(fid==ACPU_FID_ADS_DL && prio==VOS_PRIORITY_P6);fid_calls++;return VOS_OK;}
#include "ads-initialization.inc"
static void check_nv(void)
{
 for(nv_mode=0;nv_mode<6;nv_mode++){
  memset(&g_stAdsCtx,0,sizeof(g_stAdsCtx));memset(&nv_value,0,sizeof(nv_value));
  nv_value.ulActiveFlag=(nv_mode==3 || nv_mode==5 || nv_mode==1);
  nv_value.ulProtectTmrExpCnt=(nv_mode==3 || nv_mode==4 || nv_mode==1)?7:0;
  nv_value.stWaterMarkLevel=(ADS_UL_WATER_MARK_LEVEL_STRU){81,151,501,999};
  nv_value.stThresholdLevel=(ADS_UL_THRESHOLD_LEVEL_STRU){2,14,61,65};
  ADS_InitUlAssemCfg();ADS_UL_DYNAMIC_ASSEM_INFO_STRU *cfg=&g_stAdsCtx.stAdsIpfCtx.stUlAssemParmInfo;
  if(nv_mode<2){
   assert(!cfg->ulActiveFlag && !cfg->ulProtectTmrExpCnt);
   assert(cfg->stWaterMarkLevel.ulWaterLevel1==80 && cfg->stWaterMarkLevel.ulWaterLevel2==150 && cfg->stWaterMarkLevel.ulWaterLevel3==500 && cfg->stWaterMarkLevel.ulWaterLevel4==0xffffffffU);
   assert(cfg->stThresholdLevel.ulThreshold1==1 && cfg->stThresholdLevel.ulThreshold2==13 && cfg->stThresholdLevel.ulThreshold3==60 && cfg->stThresholdLevel.ulThreshold4==64);
  }else{
   assert(cfg->ulActiveFlag==nv_value.ulActiveFlag && cfg->ulProtectTmrExpCnt==nv_value.ulProtectTmrExpCnt);
   assert(!memcmp(&cfg->stWaterMarkLevel,&nv_value.stWaterMarkLevel,sizeof(cfg->stWaterMarkLevel)));
   assert(!memcmp(&cfg->stThresholdLevel,&nv_value.stThresholdLevel,sizeof(cfg->stThresholdLevel)));
  }
  assert(cfg->stThresholdStatInfo.ulStatTmrLen==100 && !cfg->stThresholdStatInfo.ulStatPktNum);
  assert(cfg->ulProtectTmrCnt==(cfg->ulProtectTmrExpCnt?ADS_CURRENT_TICK:0));
  assert(g_stAdsCtx.stAdsIpfCtx.ulThredHoldNum==(cfg->ulActiveFlag?cfg->stThresholdLevel.ulThreshold1:32));
 }
}
int main(int argc,char **argv)
{
 assert(argc==3);fault=atoi(argv[1]);task_first=atoi(argv[2]);
 if(!fault && !task_first)check_nv();
 closed();assert(ADS_DL_FidInit(VOS_IP_LOAD_CONFIG)==VOS_OK && fid_calls==3);
 assert(!reset_calls && !queries && !ops_calls && !events);
 assert(ADS_DL_PidInit(VOS_IP_STARTUP)==VOS_OK);
 assert(ADS_DL_PidInit(VOS_IP_LOAD_CONFIG)==VOS_ERR && !ads_dl_init_attempted);
 ads_ul_ready=true;assert(ADS_DL_PidInit(VOS_IP_LOAD_CONFIG)==VOS_ERR && !ads_dl_init_attempted);
 assert(!reset_calls && !queries && !ops_calls);
 g_pstDmaDev=&device;
 if(task_first)ADS_DL_SetTaskReady(42);
 unsigned ret=ADS_DL_PidInit(VOS_IP_LOAD_CONFIG);
 bool success=(!fault || fault==8);
 assert(ret==(success?VOS_OK:VOS_ERR) && ads_dl_ready==success);
 assert(reset_calls==1 && queries==(fault!=1));
 assert(configs==((fault==1 || fault==2 || fault==8)?0:2));
 assert(ops_calls==(success || fault==7));
 assert(!timers);
 assert(events==(success && task_first));
 if(!task_first)ADS_DL_SetTaskReady(42);
 assert(events==success && g_ulAdsDLTaskId==42 && g_ulAdsDLTaskReadyFlag==1);
 if(success){
  assert(saved_ops.rx_complete_cb()==23 && saved_ops.adq_empty_cb(EMPTY1)==25);
  assert(saved_reset(AFTER,9)==35);
  assert(rx_calls==1 && empty_calls==1 && real_resets==1);
 }else{closed();if(saved_ops.rx_complete_cb)assert(saved_ops.rx_complete_cb()==IPF_ERROR);assert(saved_reset(BEFORE,0)==VOS_ERROR);}
 int actions=reset_calls+queries+configs+ops_calls+events+timers;
 assert(ADS_DL_PidInit(VOS_IP_LOAD_CONFIG)==VOS_ERR);
 assert(actions==reset_calls+queries+configs+ops_calls+events+timers && ads_dl_ready==success);
 printf("fault %d task-first %d: passed\n",fault,task_first);
 if(!fault){
  runtime_refill=true;fault=5;
  assert(ADS_DL_AllocMemForAdq()==VOS_ERR && timers==1);
 }
 return 0;
}
